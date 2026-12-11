"""Synthetic CV text shaped like a master CV: name, headline, contact lines, then sections."""

_WORDS = ("built shipped measured rebuilt forecast pricing routing triage dashboard pipeline vendor onboarding "
          "backlog quarterly roadmap migration audit cohort funnel ledger invoice warehouse carrier latency "
          "catalog renewal churn playbook scorecard rollout checklist budget capacity handoff").split()


def sentence(seed, words):
    return " ".join(_WORDS[(seed * 7 + i * 3) % len(_WORDS)] for i in range(words)).capitalize() + "."


def synthetic_cv(roles, bullets=4, words=26, skills=6):
    """About 14 words of header, `skills` bullets and `roles` roles of `bullets` bullets of `words` words."""
    out = ["# Alex Q. Sample", "", "Operator and builder · Analytics · Operations",
           "Sample City, Country • alex@example.com • example.com/in/alex",
           "Work authorization: Country • Portfolio: example.com/alex", "",
           "## Summary", "", sentence(1, 60), "", "## Skills", ""]
    out += [f"- **Area {i}:** {sentence(i, 18)}" for i in range(skills)]
    out += ["", "## Experience", ""]
    for role in range(roles):
        out += [f"### Role {role} — Company {role}", f"Sample City, Country | Jan {2010 + role} – Dec {2011 + role}", ""]
        out += [f"- **Result {role}.{b}:** {sentence(role * 10 + b, words)}" for b in range(bullets)]
        out.append("")
    out += ["## Education", "", "- B.S. in Sample Studies — Sample University", ""]
    return "\n".join(out)


def words(text):
    return len(text.split())
