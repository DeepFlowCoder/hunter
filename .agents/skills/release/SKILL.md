---
name: release
description: Use when proposing or cutting a version, writing release notes, packaging the .app, touching the release/update workflows, pinned dependencies or the Estable/Prueba channel.
user-invocable: false
metadata:
  internal: true
---

- Sharing (`docs/compartir.md`): `tooling/empaquetar.sh` builds a slimmed, ad hoc signed bundled-Python .app and `tooling/probar_paquete.py` is the release check. Never write inside the signed bundle (pyc go to the data folder). Every private-data path is env-overridable and `daily_schedule.DATA_ENV` carries them into the launchd plist. A release needs `docs/novedades/<VERSION>.md` (`notas_version.py` fails without it).
- Releases (`docs/compartir.md` «Versiones descargables»): a version counts as published only when an installed copy sees it (`version.yml` ends with `comprobar`). The jobs holding the update key (`version.yml` `lista`, `llave.yml`) install nothing and run Python only as `python3 -E -S`, so `lista_versiones`, `verificar_llave` and what they import stay standard library only; requirement files are hashed and wheels-only, actions pinned by commit, the bundled Python's hash kept in `tooling/python/SHA256SUMS` (`tests/test_pinning.py`). Never change the `github-pages` environment from code. Number rule: any `feat` since the last tag takes the next minor (1.7), only fixes the next patch (1.6.1), 2.0 stays reserved. One release pull request carries `docs/novedades/<V>.md` and the `tooling/version.py` bump; run `python3 tooling/notas_version.py --version <V> --salida /dev/null` before proposing the version, so an expiring AI price table shows before the person's yes, not after the tag.
- Canal de versiones (Estable/Prueba, `tooling/canal.py`, `docs/compartir.md`): a test version is `<X.Y>-prueba.<N>` in `version.py` and the tag, but Sparkle's comparator ignores everything after a hyphen, so `CFBundleVersion` and `<sparkle:version>` use `version.sparkle_version` (`1.3.prueba.1`).
