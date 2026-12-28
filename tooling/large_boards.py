"""Size-limit recovery for public posting APIs. Discovery commits only after every read succeeds."""

import re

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
    deadline = client.clock() + READ_SECONDS

    def check(url):
        if client.clock() >= deadline:
            raise FetchError(url, "board read time budget reached")

    def read(url):
        check(url)
        payload = client.get_json(url)
        check(url)
        return payload

    return read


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


def lever_pages(client, url, board):
    read = bounded_reader(client)
    seen = set()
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
            return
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
        yield jobs
    raise FetchError(url, "Lever page budget reached")
