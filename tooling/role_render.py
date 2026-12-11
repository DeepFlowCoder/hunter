"""The two files a discovered role is written as: JD.md (scored text) and README.md.

discover.py re-exports both for its callers (`discover.render_jd`).
"""


def render_jd(role, today):
    """JD.md: a short metadata header the scorer can read, then the posting verbatim.

    Everything here is scored text, so LinkedIn alert names and badges stay out
    (they live in the folder's linkedin.json); only the canonical job URL and
    the board the JD was resolved from are stated.
    """
    li = (role.meta or {}).get("linkedin") or {}
    lines = [f"# {role.title} — {role.company}", "",
             f"- **Source:** {role.source} (board `{role.board}`, id `{role.external_id}`)",
             f"- **URL:** {role.url}"]
    if li.get("url") and li["url"] != role.url:
        lines.append(f"- **LinkedIn:** {li['url']}")
    if li.get("resolved_from"):
        lines.append(f"- **JD resolved from:** {li['resolved_from']}")
    lines.append(f"- **Location:** {role.location or 'not published'}")
    # Only state the workplace when published; a literal "remote: no" would
    # falsely match a geography tier like "remote".
    if role.remote or role.workplace:
        wp = role.workplace or "remote"
        if role.remote and wp != "remote":
            wp += " (remote eligible)"
        lines.append(f"- **Workplace:** {wp}")
    lines.append(f"- **Compensation (published):** {role.comp['text'] if role.comp else 'not published'}")
    if role.posted_at:
        lines.append(f"- **Posted:** {role.posted_at}")
    lines += [f"- **Captured:** {today}", "", "---", "", role.description or "(empty description)", ""]
    return "\n".join(lines)


def render_readme(role, today):
    meta = role.meta or {}
    why = f"\n- **Why this company:** {meta['why']}" if meta.get("why") else ""
    li = meta.get("linkedin")
    if li:
        how = ("LinkedIn job alert; JD resolved from " + li["resolved_from"] if li.get("resolved_from")
               else "LinkedIn job alert; needs JD (paste it in the app)")
        more = f"\n- LinkedIn: {li['url']}" if li.get("url") and li["url"] != role.url else ""
    else:
        how, more = f"auto-discovery via {role.source} board `{role.board}`", ""
    return f"""# {role.company} — {role.title}

## Status

- **Stage:** discovery
- **Score:** pending triage · **Lane:** pending triage
- **CV variant:** —{why}

## Decision log (append-only)

- {today} — discovered — {how}; awaiting triage

## Next action

- [ ] Read the triage verdict in today's report — owner: me

## Links

- JD: `JD.md`
- Application: {role.url}{more}
"""
