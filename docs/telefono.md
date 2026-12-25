# La app en tu teléfono (Tailscale, solo tu red) — se configura una vez

La app trae la misma ayuda en tres pasos: **Ajustes → Teléfono → la guía** (`/telefono/guia`).

La app sigue escuchando **solo en 127.0.0.1 de tu Mac**. Para abrirla desde tu
teléfono, Tailscale la alcanza dentro de tu red privada: nada se abre a
internet y ningún otro dispositivo la ve. Los comandos de Tailscale **los
corres tú**, una vez; la app nunca los ejecuta ni cambia tu tailnet.

## 1. Revisa qué está servido ya (importante)

Un `tailscale serve` anterior quedó sirviendo de más en esta Mac. Antes de
agregar nada, mira qué está expuesto hoy:

```sh
tailscale serve status
```

Si aparece algo que no reconoces (otros puertos, otros servicios), apágalo
tú antes de seguir. Para quitar un servicio concreto, por ejemplo el 443:

```sh
tailscale serve --https=443 off
```

(`tailscale serve --help` muestra la sintaxis exacta de tu versión; algunas
cambian el orden de las opciones.)

## 2. Sirve solo esta app, solo en tu tailnet

```sh
tailscale serve --bg 18094
```

Esto publica `https://<tu-mac>.<tu-cola>.ts.net` hacia el 127.0.0.1:18094 de la
app. Comprueba que quedó como esperabas:

```sh
tailscale serve status
```

It must list **only** port 18094. The address it prints, without `https://`, is
your Mac's full tailnet name; `tailscale status` shows only its first part.

**Si ya lo habías apuntado al 8094** (versiones anteriores de Hunter), vuelve a
apuntarlo; el 8094 es de otro programa (finco):

```sh
tailscale serve --https=443 off
tailscale serve --bg 18094
tailscale serve status
```

El teléfono emparejado sigue valiendo si el nombre de tu Mac no cambia; si la
página no abre, empareja de nuevo desde Ajustes → Teléfono.

**Nunca uses `tailscale funnel`**: eso sí abriría la app a todo internet.

## 3. Turn access on in the app

1. Open the app → **Ajustes → Teléfono**.
2. Type your Mac's full tailnet name, the address `tailscale serve status`
   printed in step 2 without `https://` (`mac-ejemplo.colas-alfa.ts.net`), and
   press **Encender**. The tailnet's name alone (`colas-alfa.ts.net`) is
   refused: no device answers there, so its QR would open nothing.
3. **Emparejar teléfono (QR y código de un solo uso)**: point the phone's camera at the
   code. The link expires after five minutes and is spent on first use, right
   or wrong; if it fails, ask for another. The page it opens has the phone's
   browser make its key (below) and opens Hunter. **Volver a Teléfono** goes back to
   Ajustes → Teléfono, which lists the paired phone.

A paired phone gets the same screens and buttons as the browser, with five
tabs at the bottom (no Apagar: Hunter shuts down only from the Mac). The app
accepts only the exact name you configured; any other `Host` header is refused.

## Staying paired, and pairing inside the home-screen app

Pairing has the phone's browser make its own signing key (ECDSA P-256 through
WebCrypto, made non-extractable, so not even the page's own script can read it
out) and keep it in the browser's storage for Hunter's address (IndexedDB). The
page sends only the key's public half, signed by the key as the browser read it
back from storage, so a browser that cannot keep it (a private tab) fails there
and says so. The Mac stores that public key with an id, a label (iPhone,
iPad…), the pairing date and the last day it was used, in `data/phone.json`;
nothing it stores can sign anyone in. The phone gets only a session cookie,
which lives in the memory of the running Hunter.

Hunter restarting or updating loses the in-memory sessions. The next page the
phone opens is then Hunter's sign-in page («Abriendo Hunter…»): its script has
the key sign a challenge this run of Hunter issued (single use, two minutes)
with the tailnet name and the device's id, the Mac checks the signature against
the stored public key (`tooling/p256.py`), and the page reloads with a new
session under the same CSRF and Origin rules. Nothing is typed. A device not
used for 90 days expires; `last_seen` is written at most once a day. Keys sign
in only on the tailnet Host, never on the Mac's own address. The device list
stays on this Mac: `phone.json` is one of `datos_zip.MACHINE_FILES`, so Tus
datos never exports or imports it.

Safari and the iPhone's home-screen app keep **separate storage**, so each
holds its own key and must be paired on its own. In Safari the QR does it. In
the home-screen app, open the app (it shows «Emparejar este teléfono») and type
the 8-digit code the Mac shows beside the QR (Ajustes → Teléfono → Emparejar
teléfono). The QR and the code are the same single-use pairing: either one
spends both, the code is also spent after 5 wrong tries, and both expire after
five minutes.

**When Safari forgets the key.** Safari deletes what a site keeps once Safari
has been used on 7 days without the person using that site; the phone then shows the
code form and must be paired again. The home-screen app counts only its own
days of use, so using it keeps its key.

**Phones paired by an earlier version** kept a 90-day cookie instead of a key.
Hunter no longer accepts that cookie: it deletes it from the phone and shows
«Hunter ya no recuerda los teléfonos con su forma anterior…» above the code
form, and the phone is paired once more.

**While Hunter is off.** `tailscale serve` hands whatever reaches the Mac's name
to port 18094, so while Hunter is not running, any program on that port
(another account on the same Mac, for one) receives the phone's requests. From
a browser it gets the session cookie, which ended with the stopped Hunter, and
since its page runs on Hunter's address it can have the phone's key sign what
it likes while the phone shows that page. None of it opens a session once
Hunter is back: a sign-in takes only a signature of a challenge the running
Hunter issued, and only once. Such a program can still delete the key, so the
phone asks to be paired again, or show a page that looks like Hunter's. The
iPhone app's web view (below) still presents its device credential as a
cookie, so that credential does reach such a program.

In the code: the QR comes from `tooling/qrcode_min.py` (stdlib only; its output was checked bit for bit against
CoreImage's `CIQRCodeGenerator`). The browser's key and its signature come from `phone_ui.KEY_SCRIPT`;
`phone_ui.Views.sign_in` (`POST /emparejar/entrar`) checks the signature with `tooling/p256.py`, and
`phone_ui.Views.session` re-reads the device on every tailnet request, opening a `via=phone` session from a
cookie only for the iPhone app's device credential. The pairing state and the pending challenges live in
memory in `phone_pairing.PairingMixin`. Tests sign with `tests/phone_key.py`, and
`tests/test_phone_key_browser.py` drives real Chrome over a TLS stand-in for `tailscale serve`.

## The iPhone app (`ios/`)

Besides the browser, Hunter has a native iPhone app (SwiftUI, iOS 18 or later, bundle id
`io.github.deepflowcoder.hunter`, no third-party packages and no analytics). It draws Por decidir
as a native deck and shows the rest of Hunter's phone pages in a web view; the other native pieces are
pairing, the lock, the «Tu Mac no contesta» screen, a plain cover over the pages whenever the app is
not in front, and the iOS share sheet for files. Text on screen is Spanish.

- **Pairing.** In the app, scan the QR of Ajustes → Teléfono → Emparejar teléfono with its own
  camera view, or type the Mac's tailnet name and the 8-digit code that appears beside the QR.
  Either one calls `POST /api/emparejar` (JSON, tailnet Host only) and spends the same
  single-use pairing as the browser does. The answer carries two credentials; the Mac stores
  only their SHA-256 in the device's record of `data/phone.json` (label «iPhone (app)»).
- **Device credential.** A random 32-byte value; the Mac stores only its SHA-256. The app keeps it
  in the Keychain with an access control of `biometryCurrentSet` or the device passcode, this
  device only, and reads it (which asks Face ID) when it opens and when it comes back after
  five minutes away. It then puts it as the `busqueda_dispositivo_<port>` cookie in a web view
  with a non-persistent store, so nothing the pages keep outlives the view.
- **Extensions credential.** A second random value for the same device, kept in the App Group's
  Keychain group (`group.io.github.deepflowcoder.hunter`) so a widget or notification extension
  can read it without Face ID. It is never a session: it opens no screen, only the routes marked
  for extensions (`phone_ui.EXTENSION_ROUTES`), sent as `Authorization: Bearer`. It is listed,
  revoked and expired with its device: Desvincular, Apagar acceso and the 90 days apply to both.
  The routes are `GET /api/extensiones/frase` and `POST /api/extensiones/compartir` (below), and the notice routes.
  `/api/extensiones/frase`: `{"frase", "hecha"}`, today's sentence of
  the weekday notice and the time the Mac made it (ISO 8601), or both `null` until it went out
  today (never on Saturday or Sunday). The notice routes are `POST /api/extensiones/aviso/activar` (the answer says whether
  the Mac holds an APNs key), `/desactivar` and `/probar` (see «iPhone notices»).
- **Widget** (`ios/HunterWidget`, «Frase del día»: small, medium and the Lock Screen's rectangular and inline
  sizes). It shows today's sentence of the weekday notice, read with the extensions credential from
  `GET /api/extensiones/frase`, and a tap opens the app on Decidir (`hunter://decidir`, after Face ID as always).
  The timeline has one entry and asks the system for the next at 7:00 of the next weekday
  (`HunterCore.SentenceTimeline`); the app asks for a reload whenever it opens, so there is no polling. The app
  shares the Mac's host and the last sentence with the widget through the App Group. While the iPhone is locked
  only the counts show (`SentenceParts`: anything that is not a known count piece, such as a company, is
  `privacySensitive`). When the Mac does not answer, the widget keeps the last sentence with the time the Mac made it,
  or says «Tu Mac no contesta» when it has none. It shows no badge, counter or streak. CI keeps a snapshot of every
  size, as the home screen and a locked phone draw it, as the artifact `ios-widget-snapshots`.
- **Por decidir, native.** The app's first tab is the web deck redrawn in SwiftUI, fed by
  `GET /telefono/decidir.json` (a phone session only; a Mac session gets 403). The route is
  `inicio_ui.Views.deck_json`, which builds the roles with the same `_to_decide` ordering and
  `deck_ui.card_data` that draws the web cards, so there is no second scoring path. It returns
  `{week, csrf, wait_ms, total, roles}`: the week's sentence (no counters), the session's token, the
  8 s wait and the first 60 roles with ref, title, company, place, score, verdict, the profile's
  thresholds, criteria, chips and `can_apply`. `?k=<role key>` returns just that role (a refused
  card comes back that way). Swipe right is Postular, left Descartar, up En 7 días, each with a
  haptic and 8 s of Deshacer; the decisions then go in order as one `lote` to `POST /disposicion`
  with `Accept: application/json` and their `envio` ids, so every gate, the same-company
  confirmation and idempotency stay on the Mac (`HunterCore.DeckQueue`). A refusal returns the card
  with the Mac's sentence. `can_apply` is true only for roles the Mac's plain Postular accepts, so
  below the apply threshold the third button is «Ver el caso», which opens `/vacante` in the web
  view, where «Postular de todos modos» and its reason live. Leaving the app sends every waiting
  decision first. The tabs En curso, Después and Historial are Hunter's own pages in the web view.
  Colours come from `ui_base`'s light and dark `:root` palettes (`Palette.swift`, pinned by
  `tests/test_ios_palette.py`) and type from Space Grotesk and JetBrains Mono, bundled as variable
  TTFs made from `tooling/fonts` (iOS cannot load woff2).
- **Mandar a Hunter (share extension).** The iPhone's share sheet, from Safari, the LinkedIn app or any app,
  lists the Hunter extension (iOS names a share row after its app; its sheet is titled «Mandar a Hunter») for a web address or shared text (`ios/HunterShare`). It sends `{url, text}` to
  `POST /api/extensiones/compartir` with the extensions credential as Bearer and shows the Mac's own
  sentence, in Spanish: «Lista en Decidir.», «Ya estaba en Hunter.» or why it could not
  («Faltan datos de la vacante: abre Hunter y pega su descripción.», an address that is not a public
  https page, «Tu Mac no contesta»). The route (`phone_ui.Views.share`, tailnet Host only) hands the
  address to `prefill_ui.Views.share`, which calls `app_core.capture_one` as the Chrome extension's
  popup does, outside the app lock. A **linkedin.com address is never requested**
  (`discover.is_never_fetch`): only the address and the shared text are used, and a LinkedIn job that lacks its
  title, company or description answers «Faltan datos…», which asks the person to open Hunter and paste the
  description (a `lnkd.in` short link is refused with the same rule). Other public https pages are read like ＋.
  Shared text counts as the description only from 200 characters, and only then may its first line name the role
  («Puesto en Empresa»); a shorter share names nothing, so a LinkedIn job shared with a short sentence saves nothing and asks
  the person to paste it in Hunter. When the app sends only text, the first web address in it is used. The
  extension is a separate process and reads only the Mac's host (App Group defaults) and the extensions
  credential (App Group Keychain group); the device credential, behind Face ID in the app's own Keychain
  item, is never readable from it, and the share route answers 401 to it. A revoked, expired or unknown credential
  gets the same 401 («Esta app ya no está emparejada con tu Mac…»).
- **Links.** `HunterCore.LinkPolicy` is the port of `tooling/ventana/Destino.swift`: Hunter's own
  address stays in the app, everything else opens in Safari, and linkedin.com never opens in the
  app. `javascript:`, `file:` and custom schemes open nothing.
- **When the Mac does not answer** (timeout, Tailscale off, or 502/503/504 from `tailscale serve`)
  the app shows «Tu Mac no contesta» with what to check.
- **Leaving the app.** Going to the background calls the page's `hunterBeforeQuit`, so the deck's
  waiting decisions are sent, and closes any share sheet or page dialog (they sit above the cover
  and the lock screen, so they must be opened again). Coming back after less than five minutes
  reloads the page without Face ID; after five minutes (or if the clock moved back) the credential is read
  again, which asks Face ID. Opening the app always asks Face ID. While the app is not active
  (app switcher, Control Center) a plain cover hides the pages.
- **Files.** A page that answers with `Content-Disposition: attachment`, or a type the web view
  cannot show (the CV or note on Vacante, a study PDF), downloads to a private temporary file and
  opens the iOS share sheet to save or send it; the file is deleted afterwards
  (`LinkPolicy.isAttachment`, the port of `Destino.esAdjunto`).

The Xcode project is generated from `ios/project.yml` with XcodeGen and never committed (CI runs XcodeGen's release
zip at the version and sha256 kept in `ios/xcodegen/SHA256SUMS`);
`ios/HunterCore` holds the pure logic with XCTest tests (`swift test --package-path ios/HunterCore`).
`.github/workflows/ios.yml` runs them on `macos-26`, builds for the simulator without a signing
identity, and runs one XCUITest journey against Hunter's real server on the runner over a synthetic
search (`tests/ios_server.py`): pair by code, simulated Face ID, open Decidir, discard a card and leave
(the Mac must have the decision), a short trip (no Face ID) and a five-minute trip (Face ID), a CV
download reaching the share sheet and closing when the app leaves, and the outage screen. A second XCUITest
(`ShareTests`, which needs the pairing the journey leaves) opens a synthetic posting address in Safari through
`XCUIDevice.system.open`, shares it with the row «Hunter» (iOS names a share row
after its app) and expects the extension's sheet, titled «Mandar a Hunter», to say «Lista en Decidir.»; the workflow
then checks that the Mac holds the role. The server's page client
answers only that address, so nothing leaves the runner. The
journey answers Face ID only where it expects the prompt; its screenshots are kept as artifacts. Nothing here installs the app on a phone: that needs an Apple
developer account and is a later step.

In the code: `POST /api/emparejar` is `phone_ui.Views.pair_app`, and the extensions credential is the device record's
`ext_hash`. The app, the widget, the notification extension and the share extension share the Mac's one address (and the
widget its last sentence) through `SharedStore` (`ios/HunterCore`). A piece of the sentence that
`SentenceParts.safePatterns` does not list stays hidden while the iPhone is locked. Only the debug build honours
`-HunterUITest` (`ios/Hunter/TestMode.swift`), which aims the app at http for the CI server; a release build always uses
https.

## Apagar o desvincular

- **Desvincular** next to a device (Ajustes → Teléfono): that phone's sessions and
  key (or the app's credentials) stop working; the others stay.
- **Desvincular todos** (Ajustes → Teléfono, shown once a phone is paired): every
  paired device is dropped; pair again whenever you like.
- **Apagar acceso** (Ajustes → Teléfono): the app answers only on this Mac again
  and every paired device is dropped, so turning it on again needs a new pairing.
- To stop serving the port on the tailnet: `tailscale serve --https=443 off`.

## El aviso diario

Entre semana, al terminar la búsqueda de las 6:30 llega **una** notificación:
«Va bien · 2 decisiones · 1 respondió · Entrevista: Kiln». Sábado y domingo no
hay aviso. En el Mac no hay nada que configurar; vive en `tooling/daily_notice.py` y lo
manda el horario diario.

On a weekday an iPhone that is paired, has switched notices on and whose Mac holds an Apple key also gets
the day through Apple's push service; see «iPhone notices» below. That box is named «Avisos en el iPhone».

## iPhone notices (Apple's push service, straight from your Mac)

No server sits between: your Mac talks to Apple (`api.push.apple.com`, the only address the window
program accepts) and Apple talks to your iPhone.

- **What goes through Apple.** Only the fixed notice: title «Hunter», body «Hunter tiene algo para ti» and
  `mutable-content: 1`; no badge and no sound. The day's sentence never goes through Apple. Apple also
  receives the iPhone's own push address. `tests/test_apns.py` checks that the request never contains the
  sentence.
- **The sentence.** When the notice arrives, an extension of the app (a Notification Service Extension) asks
  your Mac for the sentence with the extensions credential (`GET /api/extensiones/frase`, over your tailnet) and
  replaces the body. If the Mac does not answer, «Hunter tiene algo para ti» stays. The Mac records the day's
  sentence before it sends the push (`daily_notice.send`), so the extension finds it.
- **Your Apple key, once.** In your Apple developer account make an APNs key that is **production-only and
  limited to one topic**, `io.github.deepflowcoder.hunter`, and download the `.p8`. In Ajustes → Teléfono →
  «Avisos en el iPhone» pick it and type the key id and the team id (10 letters or digits each). The file is a
  raw-body upload to `/telefono/aviso/llave` and goes
  to your Mac's Keychain (service `job-search-as-a-process.apns`), never to a file; the two ids are not secret
  and live in `data/apns.json` (per Mac: Tus datos never carries it). «Quitar la llave» deletes it from the
  Keychain.
- **No window program, no notices.** The window program (`busqueda --apns`, `tooling/ventana/Apns*.swift`) reads the
  key from the Keychain, signs the ES256 token with CryptoKit and sends over HTTP/2 with URLSession, to the one host of
  `apns.ALLOWED_HOSTS`, which `ApnsPedido.swift` repeats. Run Hunter without that window and
  the «Avisos en el iPhone» box says so and sends nothing.
- **Turning it on in the iPhone.** In the app, Ajustes → Teléfono → **Avisarme en este iPhone**. Only there does
  the app ask for notification permission; the address Apple gives it is kept in that device's record on the Mac
  (`apns_token` in `data/phone.json`, through `phone.set_token`). **Probar aviso** sends one now, to that iPhone only (also on the Mac, next
  to the device). **Dejar de avisarme** deletes the address.
- **When the address is dropped.** With the device (Desvincular, Apagar acceso, 90 days unused) or when Apple
  answers 410 to a send.
- The app asks Apple's production service, so a notice never reaches a development build. CI calls the
  extension's code directly in the simulator (the Mac's sentence replaces the placeholder; a silent Mac leaves it).
  `xcrun simctl push` does not launch the extension, so that CI step is informational; the system's own call is
  checked on a real iPhone.
