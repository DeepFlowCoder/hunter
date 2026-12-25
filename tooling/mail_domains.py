#!/usr/bin/env python3
"""mail_domains.py — who a sender's address speaks for (mail_replies.py).

The registrable name of a domain, so exampleco.com.mx and exampleco.com are the same company and
exampleco.com.evil.net is not; the careers domains and ATS hosts a recruiting team writes from; and
the retail and billing hosts of a company that has a store beside its jobs, which never are mail
about an application.
"""
import re

# Second-level labels a country domain puts before its own: exampleco.com.mx, exampleco.co.uk.
_SECOND_LEVEL = {"com", "co", "org", "net", "gob", "gov", "edu", "ac", "or", "ne"}
# Careers domains by their top level (amazon.jobs) and the hosts of the ATS systems a company writes through:
# career_sites' vendors plus the common ones whose mail names the company only in its text.
CAREERS_TLDS = {"jobs"}
ATS_HOSTS = ("greenhouse-mail.io", "greenhouse.io", "lever.co", "ashbyhq.com", "myworkdayjobs.com", "myworkday.com",
             "eightfold.ai", "teamtailor.com", "bamboohr.com", "smartrecruiters.com", "icims.com", "workable.com",
             "jobvite.com", "successfactors.com", "successfactors.eu", "taleo.net", "recruitee.com", "hire.lever.co")
# Subdomain labels of a recruiting team's own mail.
_CAREERS_LABELS = {"careers", "jobs", "talent", "recruiting", "recruitment", "hiring", "empleos", "reclutamiento"}
# Subdomain labels and sender names of a company's store, cloud billing and order mail.
_RETAIL_LABELS = {"aws", "payments", "payment", "pay", "billing", "orders", "order", "shop", "store", "marketplace",
                  "compras", "factura", "facturas", "invoice", "invoices", "receipts", "ads", "advertising",
                  "primevideo", "music", "photos"}


def labels(domain):
    return [x for x in (domain or "").lower().rsplit("@", 1)[-1].split(".") if x]


def registrable(domain):
    """-> (name, suffix): 'mail.exampleco.com.mx' -> ('exampleco', 'com.mx'); ('', '') for a bare name."""
    parts = labels(domain)
    if len(parts) < 2:
        return "", ""
    if len(parts) >= 3 and parts[-2] in _SECOND_LEVEL and len(parts[-1]) == 2:
        return parts[-3], ".".join(parts[-2:])
    return parts[-2], parts[-1]


def subdomains(domain):
    """The labels left of the registrable name: 'aws.amazon.com' -> ['aws']."""
    parts = labels(domain)
    name, suffix = registrable(domain)
    return parts[:len(parts) - 1 - len(suffix.split("."))] if name else parts


def is_ats(domain):
    d = ".".join(labels(domain))
    return any(d == h or d.endswith("." + h) for h in ATS_HOSTS)


def is_careers(domain):
    """A careers domain (amazon.jobs, jobs.exampleco.com) or an ATS host: mail only a candidate receives."""
    name, suffix = registrable(domain)
    return bool(name) and (suffix in CAREERS_TLDS or is_ats(domain)
                           or any(x in _CAREERS_LABELS for x in subdomains(domain)))


def is_retail(domain):
    """Whether the host (or any label before the company's name) is its store, cloud or billing mail."""
    return any(x in _RETAIL_LABELS for x in subdomains(domain))


_BARE = re.compile(r"[^a-z0-9]")


def matches_company(domain, companies):
    """-> the company in `companies` ({token: name}) whose folded name the registrable name equals or prefixes.

    Only the registrable name counts, and a name under 4 characters never does."""
    name, _ = registrable(domain)
    name = _BARE.sub("", name)
    if len(name) < 4:
        return ""
    for token, company in companies.items():
        if name.startswith(token) or token.startswith(name):
            return company
    return ""
