# Discovery fixtures

The Greenhouse, Lever and Ashby JSON files use fictional companies in the
providers' response shapes. Own-site fixtures below are public response
excerpts observed on 2026-11-25, reconstructed/projected from the research
captures. They contain no private targets, profile, CV, credentials or results.

- `amazon_search.json`: GET
  `https://amazon.jobs/en/search.json?base_query=&loc_query=Madrid&offset=0&result_limit=2&country=ESP`.
  The two returned job summaries retain IDs, titles, dates, paths, and location
  strings; nested JSON location strings retain the fields used by discovery.
  Descriptions are brief recorded excerpts; unneeded fields and qualifications
  are omitted. The original `hits: 279` is retained. Tests synthesize the end
  page/count so this excerpt is never mistaken for a complete board capture.
- `google_jobs.html`: GET
  `https://www.google.com/about/careers/applications/jobs/results/?location=Madrid%2C%20Spain`.
  Extracted from the already-loaded research page without another network read.
  Only the `ds:1` callback wrapper is retained, with two of five recorded jobs:
  one city posting and one remote posting with several eligible countries.
  Description sections are truncated to 300 characters; the unused sign-in URL
  is nulled and the total adjusted to two. Positional arrays, locations,
  timestamps, remote indicator and page size retain the observed shape.
- `microsoft_search.json`: GET
  `https://apply.careers.microsoft.com/api/pcsx/search?domain=microsoft.com&location=Madrid&start=0&num=2`.
  Retains the six observed position summaries' IDs, titles, locations,
  timestamps, and `workLocationOption`. Facets, optional count and unrelated
  metadata are omitted. Tests synthesize final pages, counts and failures.
- `microsoft_position.json`: GET
  `https://apply.careers.microsoft.com/api/pcsx/position_details?position_id=1970393557044635&domain=microsoft.com`.
  Retains the corresponding remote posting, its published work-site field,
  canonical URLs, and the opening description excerpt. Other description
  sections and unrelated metadata are omitted. The search record says
  `onsite` while the detail explicitly says remote; this discrepancy is real.

- `linkedin_alert.eml`: a fictional LinkedIn job-alert email in the shape of
  the real ones (multipart, quoted-printable text/plain with `-----`-separated
  cards: title / company / location / optional badges / `View job: <url>`).
  Every company, person and token is invented; the tokenized links mimic the
  real parameters (`otpToken`, `midToken`, `midSig`, `trk`...) so tests can
  prove none of them is ever stored. Built with the stdlib `email` package.
- `linkedin_alert_header_card.eml`, `linkedin_alert_personal_update.eml`:
  the two mis-parse shapes measured on 2026-12-01, with invented companies and
  an invented recipient name: a card whose first line is the "Your job alert
  ..." header, and one prefixed with "<Name>, your latest updates for ...".
  Each also carries a header-only `View job` block that must stay discarded.

Every transport in `test_own_site.py` is injected. Pagination, drift, aliases,
rate limiting and retry behavior use synthetic variations of these excerpts.
Tests never refresh fixtures or contact the sites.

## Prefill forms (`prellenado/`)

`greenhouse.html`, `lever.html` and `ashby.html` are synthetic application
forms written for the tests, modeled on the public field shapes of each system
(Greenhouse's React board with `first_name`/`question_<id>` and hidden file
inputs; Lever's `name`, `urls[...]`, `cards[...]`, surveys and hCaptcha; Ashby's
`_systemfield_*`, UUID names and Yes/No buttons). Fictional companies and
person only. `harness.js` counts submits and button clicks, records uploads and
mimics React's value tracking. `*.fields.json` is the recorded output of
`extension/form.js` `describe()` on each page; `tests/test_prefill_extension.py`
fails if the two drift apart.

- `transcripcion/cohere_nano_dos_turnos.json`: real output of mlx-audio's
  `generate --format json` with word times (Cohere Transcribe 2.0 Nano, 8 bits)
  on an invented two-sentence audio from a system voice, with 1.5 s of silence
  between the sentences. No real recording or personal data.
- `prep/exampleco_how_we_hire.html` and `prep/exampleco_robots.txt`: a
  fictional company's "how we hire" page and its robots.txt, in the shape of a
  typical careers site (navigation, a tracking script, hidden text and a footer
  around the main text; one rule group for every program and one for a crawler
  that is shut out). Written for the interview prep tests; no real company.

## A role's case (`caso/`)

An invented job search for `tests/test_caso.py` and `tests/eval_caso.py`: `master.md` (a fictional person, Ana
Ficticia, with an example.com-style email, a 555 phone number and a placeholder profile link), `variant.md` (her
Program-Regulated variant, built from master lines), and `world.json` (Mis datos, the winning profile's result,
three bank stories, three contacts and three roles at fictional companies with their descriptions and, for one, the
open questions a form left). Nothing in it comes from a real profile, CV or posting.

`replies/` holds one real Claude reply per role and step (`<role>-<step>.json`), recorded once with
`python3 -m tests.eval_caso --live --save tests/fixtures/caso/replies` on that invented data, and `report.json`, that
run's outcomes, spend and recording day. Each reply keeps the SHA-256 of the exact request body it answered: after a
change to a prompt, a fixture or the request shape the replay still uses the recorded reply and lists that step under
`stale` in its report, so record again when the change should be measured against the real model.

- `p256/vectors.json`: ECDSA P-256 SHA-256 signatures for `tests/test_p256.py`,
  hex, public keys as the uncompressed point and signatures as r ‖ s (the
  formats WebCrypto uses). `rfc6979` is RFC 6979 appendix A.2.5's key with its
  SHA-256 signatures of "sample" and "test". `openssl` holds three throwaway
  keys made with OpenSSL 3.0 (`openssl ecparam -name prime256v1 -genkey`),
  each signing a sign-in text of the phone's key (`openssl dgst -sha256
  -sign`), the DER signature unpacked into r ‖ s.
