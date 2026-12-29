---
name: interview
description: Use when touching the interview bank, interview prep, recordings and coaching, spoken practice, sealed offers or counteroffers.
user-invocable: false
metadata:
  internal: true
---

- Interview bank and prep (`tooling/bank.py`, `prep.py`, `prep_llm.py`, `prep_sources.py`; `docs/interview-bank.md`): imports preserve originals and human edits. `prep_llm.py` keeps only citations `review()` re-verifies on every view, and the page falls back to the fixed-theme `prep.py`, saying why. Review sites are never read (their terms forbid it); the company's own page is read outside the lock. Repaso never calls a model.
- Interview recordings: `recordings.py` and `interview_coach.py` own local transcription, retention and reviewed name-redacted coaching. Optional setup/keychain service: `docs/interview-recordings.md`; never run dependency installs or real credential reads during tests.
- Interview to offer (`ensayo.py`, `ofertas.py`, `negociacion.py`; `docs/interview-recordings.md` «Spoken practice» and «Sealed offers», `docs/llm-safety.md` «Counteroffer wording»): the practice audio is deleted when its transcription ends, success or not, and the window grants the microphone only to Hunter's own origin. Only an offer mail's text is sealed (AES-GCM through the window program, key in the Keychain, per-Mac folder `ofertas-cifradas`); the confirmed terms are the person's own exported data. Only code inserts figures into a counteroffer. `/oferta` and its POSTs run the Keychain, the window program and `say` outside the app lock and lock only their own reads and writes.
