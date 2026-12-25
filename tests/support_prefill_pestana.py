"""Helpers and fixtures of test_prefill_pestana.py that other test files share; imported from here, never from the test file."""
import json


PAGE = "https://careers.fictional.example/jobs/program-lead?gh_jid=77"


DESCRIPTION = ("Lead regulated program operations across teams: own the roadmap, manage vendors and report on delivery "
               "every quarter to the leadership of a growing company.")


def posting(title="Program Lead", company="Fictional Co"):
    return ('<html><script type="application/ld+json">' + json.dumps({
        "@type": "JobPosting", "title": title, "hiringOrganization": {"name": company},
        "jobLocation": {"address": {"addressLocality": "Remote US"}}, "description": f"<p>{DESCRIPTION}</p>"})
        + "</script></html>").encode()
