---
name: window
description: Use when touching Hunter's Mac window (`tooling/ventana/`, Swift, WebKit, Sparkle) or running `tests/ventana_harness`.
user-invocable: false
metadata:
  internal: true
---

- Hunter's window (`tooling/ventana/`, Swift, WebKit; `docs/app.md` «Hunter's window, in the code»): `busqueda` only shows Hunter and never watches or owns the server (that is `app.sh`), so closing the window or Cmd+Q only closes the window; it stops the server only for «Instalar y reiniciar» and «Instalar al salir», through `servidor --apagar`. Sparkle 2 is pinned by version and hash in `tooling/sparkle/SHA256SUMS`. `Destino.swift` (link policy) is pure so `tests/test_ventana.py` compiles it alone; `tests/ventana_harness` runs the real window off every display, never activated (it would take the keyboard of whoever uses the Mac) and with every opener and panel replaced by recorders, so no test opens a browser or needs a click. The one-time entry link reaches the window over the launcher's stdout pipe, never the log; `app.log` holds only the server's stderr with tokens masked. WebKit's persistent store keeps company sign-ins and is never in Tus datos.
