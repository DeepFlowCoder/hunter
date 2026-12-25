# Contributing to Hunter

Thanks for wanting to help. Hunter is a private job-search copilot that runs on one person's own Mac, so a few rules
here protect the people who use it.

## Before you write anything

- **No personal data, ever.** Do not put your CV, profile, targets, job-search notes, emails, contacts, tokens, API keys
  or screenshots of your own data in an issue, a pull request, a commit or a comment. Use made-up examples. If you
  already posted something private by mistake, say so in the thread and edit it out.
- **Open an issue first for anything big.** A new screen, a new source, a change to scoring, anything that sends data
  off the machine, or any change over a few hundred lines needs an issue where the idea is agreed before the code.
  Small fixes, typos and documentation can go straight to a pull request.
- **It has to fit the Vision.** The Vision section of [`STRATEGY.md`](STRATEGY.md) is the test for every change: one
  person's private search, on their own data, and nothing goes out unless the person sends it. A change that works
  against it will not be accepted, however well it is written.
- **Code, commits, issues, pull requests and new documentation are in English.** Text that people see on screen in the
  app stays in Spanish.

## Limits

- At most **3 open pull requests per account** at a time. Finish or close one before opening another.
- **Stale rule, 14 + 14 days.** When a pull request or issue waits on you and nothing happens for 14 days, it gets a
  reminder. With no reply for another 14 days it is closed. Reopen it whenever you are ready; nothing is lost.
- The maintainer applies both limits by hand. No workflow or GitHub setting enforces them.

`main` is protected by the ruleset in [`.github/rulesets/main.json`](.github/rulesets/main.json): a change reaches it
only through a pull request, the `pruebas` check must pass, and force pushes and deletion are refused.

## How to raise a pull request

Pull requests must be raised through [no-mistakes](https://github.com/kunchenguid/no-mistakes), which reviews, tests and
documents the change before it is pushed and writes its signature and attestation into the pull request description.
A check named `PR must be raised via no-mistakes` fails without them. If you edit the description afterwards, keep the
generated `## Pipeline` section. The check exempts the maintainer's and automation accounts, so pull requests from those
accounts carry no no-mistakes attestation.

1. Fork the repository and clone it (or point `origin` at this repository and pass your fork with `--fork-url`).
2. Create a branch and make the change.
3. Run `no-mistakes init --fork-url <your fork>` once, commit, then `git push no-mistakes`.
4. Run `no-mistakes` to follow the pipeline. When it passes, it opens the pull request for you.

## Test and lint commands

```sh
pip install -r requirements.txt -r requirements-dev.txt -r requirements-lint.txt
ruff check
pyright
python3 -m pytest -q
```

Run all three before you push; the same three run on every pull request. Tests use no network and never touch the real
macOS Keychain, so they are safe to run on any machine. Read [`AGENTS.md`](AGENTS.md) for how the code is organised.

The requirement files pin every package, dependencies included, to one version and to the sha256 of each of its wheels,
and pip installs them only as wheels. To add or change a dependency, write `name==version` with a `--hash=sha256:` line
for every wheel that [PyPI's JSON page](https://pypi.org/pypi/pyyaml/6.0.5/json) for that version lists (`urls`, type
`bdist_wheel`), and do the same for any new package it depends on. The optional transcription setup's files in
`tooling/` are compiled instead, with the `uv pip compile` line at their top; a change to one is installed on a hosted
Mac by `.github/workflows/transcription.yml`, because pip finds a wrong hash or two pins that conflict only at install.
The workflows' actions are pinned by commit with their tag in a comment. Dependabot proposes updates to the hand-written
requirement files and the actions once a week, for versions public for at least 7 days. It leaves out the compiled
transcription files (`exclude-paths` in `.github/dependabot.yml`): it would change their version lines one by one,
keep some old hashes and never check that the new versions fit together. To move them, run the line at their top again.
XcodeGen, which the iPhone workflow runs, is its release zip at the version and sha256 in `ios/xcodegen/SHA256SUMS`;
Dependabot does not see it, so to move it write the new version and the sha256 GitHub lists for that release's
`xcodegen.zip`. `tests/test_pinning.py` fails on a requirement without its hashes, an action pinned by tag or a
`brew install` by name.

## How a contribution is handled

- The maintainer's AI agents answer and review contributions. Their replies say so at the top. They read the whole
  change, answer in the thread and ask you for what is missing.
- The checks run on GitHub's own machines. The first run of a pull request from a new contributor waits for the
  maintainer's approval, because it runs code from your fork.
- **Only the maintainer merges.** A passing check and a good review are needed, but neither merges anything by itself.
- Changes that touch the build or release files, the workflows, the git hooks, the agent instruction files, the
  dependencies, anything that sends data off the machine or any privacy protection get an extra, stricter review and
  take longer.

## Security

Do not report vulnerabilities in a public issue. See [`SECURITY.md`](SECURITY.md).
