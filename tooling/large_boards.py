"""Size-limit recovery for public posting APIs. Discovery commits only after every read succeeds."""

import re
import socket
import threading
from contextlib import contextmanager, suppress
from functools import partial

READ_SECONDS = 300
LEVER_PAGE_SIZE = 20
LEVER_PAGE_BUDGET = 100


class FetchError(Exception):
    def __init__(self, url, reason, status=None, retry_at=None):
        super().__init__(f"{reason} ({url})")
        self.retry_at = retry_at
        self.url, self.reason, self.status = url, reason, status


class ResponseTooLarge(FetchError):
    def __init__(self, url, status=None):
        super().__init__(url, "response exceeds size limit", status)


def bounded_reader(client):
    return partial(client.get_json, deadline=client.clock() + READ_SECONDS)


def time_left(clock, url, deadline, *, wait: float = 0.0):
    if deadline is None:
        return float("inf")
    left = deadline - clock()
    if left <= wait:
        raise FetchError(url, "board read time budget reached")
    return left


def read_body(response, url, limit, remaining):
    if remaining is None:
        body = response.read(limit + 1)
    else:
        # urllib's HTTPResponse owns a buffered socket file. A socket timeout is only an idle
        # timeout; interrupt this response's socket even when chunks keep arriving inside read().
        sock = response.fp.raw._sock

        def interrupt():
            with suppress(OSError):
                sock.shutdown(socket.SHUT_RDWR)

        timer = threading.Timer(remaining(), interrupt)
        timer.start()
        try:
            body = response.read(limit + 1)
        finally:
            timer.cancel()
            timer.join()
            remaining()  # A shutdown may return a successful-looking short body instead of raising.
    if len(body) > limit:
        # A local rejection is not an HTTP verdict on the board's identity.
        raise ResponseTooLarge(url)
    return body


@contextmanager
def posting_shape(url):
    # Callers resolving other alerts recover from FetchError, not arbitrary JSON field types.
    try:
        yield
    except (ValueError, TypeError, KeyError, IndexError, AttributeError, OverflowError, OSError) as exc:
        raise FetchError(url, "source changed: invalid posting fields") from exc


def greenhouse_filtered(target):
    return any(target.get(k) for k in ("title_include", "title_exclude", "location_include", "cities"))


def greenhouse_index(read, url):
    payload = read(url)
    jobs = payload.get("jobs") if isinstance(payload, dict) else None
    if not isinstance(jobs, list):
        raise FetchError(url, "source changed: missing Greenhouse jobs")
    if "meta" in payload:
        total = payload["meta"].get("total") if isinstance(payload["meta"], dict) else None
        if type(total) is not int or total != len(jobs):
            raise FetchError(url, "source changed: incomplete Greenhouse index")
    seen = set()
    for job in jobs:
        job_id = str(job.get("id") or "") if isinstance(job, dict) else ""
        # The verified ID becomes a URL path segment, never an address supplied by the index.
        if not job_id.isascii() or not job_id.isdigit() or job_id in seen:
            raise FetchError(url, "source changed: invalid or repeated Greenhouse job id")
        if not isinstance(job.get("title"), str) or not job["title"].strip():
            raise FetchError(url, "source changed: missing Greenhouse title")
        seen.add(job_id)
    return payload


def read_postings(client, target, url, parse):
    try:
        payload = client.get_json(url)
    except ResponseTooLarge as exc:
        if target["ats"] == "ashby":
            raise FetchError(url, "Ashby size limit: no verified public paginated feed") from exc
        if target["ats"] != "lever":
            raise
        return lever_roles(client, url, target["board"], target["company"], parse)
    return parse(payload, target["company"], target["board"])


def lever_roles(client, url, board, company, parse):
    read = bounded_reader(client)
    roles, seen = [], set()
    limit = LEVER_PAGE_SIZE
    for _ in range(LEVER_PAGE_BUDGET):
        page_url = f"{url}&limit={limit}&skip={len(seen)}"
        try:
            jobs = read(page_url)
        except ResponseTooLarge:
            if limit == 1:
                raise
            limit = max(1, limit // 2)
            continue
        if not isinstance(jobs, list) or len(jobs) > limit:
            raise FetchError(page_url, "source changed: invalid Lever page")
        # A server may return fewer rows than requested; only an empty page proves the end.
        if not jobs:
            if not seen:
                raise FetchError(page_url, "source changed: oversized Lever board returned no postings")
            return roles
        for job in jobs:
            job_id = job.get("id") if isinstance(job, dict) else None
            if not isinstance(job_id, str) or not re.fullmatch(r"[A-Za-z0-9_-]+", job_id) or job_id in seen:
                raise FetchError(page_url, "source changed: invalid or repeated Lever posting id")
            if not isinstance(job.get("text"), str) or not job["text"].strip():
                raise FetchError(page_url, "source changed: missing Lever title")
            hosted = job.get("hostedUrl")
            canonical = f"https://jobs.lever.co/{board}/{job_id}"
            if not isinstance(hosted, str) or hosted.partition("?")[0].rstrip("/").lower() != canonical.lower():
                raise FetchError(page_url, "source changed: mismatched Lever posting URL")
            seen.add(job_id)
        with posting_shape(page_url):
            page = parse(jobs, company, board)
        if any(not role.description for role in page):
            raise FetchError(page_url, "source changed: missing Lever description")
        roles.extend(page)
    raise FetchError(url, "Lever page budget reached")
