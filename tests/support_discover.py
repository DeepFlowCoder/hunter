"""Helpers and fixtures of test_discover.py that other test files share; imported from here, never from the test file."""
import os
import pytest
from tooling import discover
from tooling import triage


FIXTURES = os.path.join(os.path.dirname(__file__), "fixtures")


TODAY = "2026-11-25"


URLS = {
    discover.greenhouse_url("exampleco"): "greenhouse_jobs.json",
    discover.lever_url("samplecorp"): "lever_postings.json",
    discover.ashby_url("demoorg"): "ashby_job_board.json",
}


def fixture_opener(calls=None, overrides=None):
    """A fake transport: serves recorded fixtures, records every URL asked for."""
    def opener(url, timeout):
        if calls is not None:
            calls.append(url)
        if overrides and url in overrides:
            return overrides[url]
        name = URLS.get(url)
        if name is None:
            return 404, {}, b'{"error":"not found"}'
        with open(os.path.join(FIXTURES, name), "rb") as f:
            return 200, {}, f.read()
    return opener


def fake_client(calls=None, overrides=None, sleeps=None):
    clock = {"t": 0.0}

    def sleep(s):
        if sleeps is not None:
            sleeps.append(s)
        clock["t"] += s

    return discover.PoliteClient(opener=fixture_opener(calls, overrides), sleep=sleep,
                                 clock=lambda: clock["t"])


TARGETS_YAML = """
- {company: "Example Co", bucket: global, ats: greenhouse, token: "exampleco", geos: ["Remote"], why: "test board"}
- {company: "SampleCorp", bucket: local, ats: lever, token: "samplecorp", geos: ["CDMX"], why: "test board"}
- {company: "DemoOrg", bucket: global, ats: ashby, token: "demoorg", geos: ["Madrid"], why: "test board"}
- {company: "OwnSite Inc", bucket: local, ats: own-site, token: null, geos: ["CDMX"], why: "no adapter"}
"""


@pytest.fixture
def env(pipeline, tmp_path, monkeypatch):
    opps = tmp_path / "Opportunities"
    reports = tmp_path / "reports"
    monkeypatch.setattr(discover, "OPPS_DIR", str(opps))
    monkeypatch.setattr(discover, "REPORTS_DIR", str(reports))
    monkeypatch.setattr(triage, "OPPS_DIR", str(opps))
    targets = tmp_path / "targets.yaml"
    targets.write_text(TARGETS_YAML, encoding="utf-8")
    pipeline.opps, pipeline.reports, pipeline.targets = opps, reports, str(targets)
    return pipeline
