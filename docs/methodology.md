# Methodology — the operating model

The job search is treated as a pipeline with one known bottleneck: **triage**.
Every step below exists to protect the expensive, human steps (tailoring,
interviewing) from being wasted on roles that were never a fit.

## The pipeline

```
discovery ──► triage gate ──► disposition ──► liveness ──► tailoring ──► apply ──► retro
   (find)      (score it)     (A/S/H)        (still live?)  (only if fit)   (track)   (learn)
```

### 1. Discovery

Search broadly, but score hard. Generate searches from your profile's aim and
geography, scoped to recent postings. Discovery is cheap; the gate is where the
work happens. **Do not optimize discovery volume** — that feeds the step that
doesn't convert.

Discovery can run unattended (`docs/discovery.md`). It reads your target
companies' public job boards and drops each new role in front of the gate.
It automates the *input* of the funnel, never the judgment.

### 2. Triage gate

Score every role against the rubric (`docs/rubric.md`) *before* doing anything
else. The rubric is deterministic enough that sub-threshold roles can be
disposed without human review. The point of the gate is to make "no" cheap.

### 3. Disposition

Every scored role gets exactly one of three outcomes:

- **Apply** — clear fit, pursue it.
- **Skip** — below threshold, archive it. Enforce this; sub-threshold
  applications convert at ~0% in practice.
- **Hold** — interesting but not convinced. Hold it *with a date*; if it's not
  revisited within N days, it either becomes Apply or silently rots into a Skip.
  A Hold without a deadline is a Skip in slow motion.

### 4. Liveness verification

A posting being "live" is not guaranteed. Before spending tailoring effort on a
role, verify it's still actually open (check the company's own careers page, not
just the aggregator). Dead roles get disposed; no energy on ghosts.

### 5. Tailoring

Only for roles that passed the gate. Tailor *from* a master CV, never by
overwriting it. The tailoring is a thin layer over the master — a variant plus a
few JD-specific lines — not a rewrite from scratch.

### 6. Apply + track

Each active role lives in its own self-contained folder (see
`docs/opportunity-folder.md`). Status, decisions, and artifacts go there. The
folder is the single source of truth for that role.

### 7. Retro

After every interview or outcome, write a short retro: what was asked, what
worked, what to sharpen for next time. This is the loop that compounds — each
interview makes the next one better. It's the difference between a job search
and a practice run.

### 8. Persistence

State lives on disk as the source of truth, backed up by version control. The
rule: **every change is committed, every artifact is diffable.** A job search
spans months; if your state isn't durable and auditable, you will re-decide the
same things repeatedly.

## The one metric that matters

**Screen rate by lane** — submitted applications that reach a recruiter screen,
grouped by your target lanes. Everything else (volume, scores) is noise. Re-run
it monthly; if a lane converts, double down on it. If a lane hasn't converted,
stop feeding it.

## The loop that compounds

Discovery and portfolio reinforce each other. Every interview sharpens your
stories; sharper stories win more interviews. The job search and your portfolio
are one system, not two tasks.
