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
   code. The link expires after five minutes and is spent when it works; a
   wrong link or code counts as one of five tries, and the fifth spends it, so
   ask for another then. The page it opens has the phone's browser make its key
   (below) and opens Hunter. **Volver a Teléfono** goes back to
   Ajustes → Teléfono, which lists the paired phone.

A paired phone gets the same screens and buttons as the browser, with five
tabs at the bottom (no Apagar: Hunter shuts down only from the Mac). With a
Desktop-app Gmail credential, Gmail connects only from the Mac: Google sends its
answer to `127.0.0.1`, which on the phone is the phone itself, so the phone says
so instead of offering «Conectar Gmail». A Web-application credential registered
with `https://<tailnet name>/` lets the phone connect too: Google sends the
phone's browser back to the Mac through this same tailnet address
(`docs/gmail.md` «From the phone»). The app accepts only the exact name you
configured; any other `Host` header is refused.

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
teléfono). The QR and the code are the same single-use pairing: the right one
spends both, a wrong QR link or code counts as one of five tries they share (the
fifth spends both), and both expire after five minutes.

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
iPhone app sends such a program nothing it can use («Another account on the
same Mac», below).

In the code: the QR comes from `tooling/qrcode_min.py` (stdlib only; its output was checked bit for bit against
CoreImage's `CIQRCodeGenerator`). The browser's key and its signature come from `phone_ui.KEY_SCRIPT`;
`phone_ui.Views.sign_in` (`POST /emparejar/entrar`) checks the signature with `tooling/p256.py`, and
`phone_ui.Views.session` re-reads the device on every tailnet request and opens no session from a cookie (a
device cookie of the earlier pairing is deleted). The pairing state and the pending challenges live in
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
  A name that does not end in `.ts.net` (only your own tailnet resolves those) is asked about
  first: «¿Emparejar con «nombre»?», with «Emparejar de todos modos» and Cancelar. Either one
  calls `POST /api/emparejar` (JSON, tailnet Host only) and spends the same single-use pairing
  as the browser does. The answer is the device's id and two random 32-byte keys, the app key
  and the extensions key. The Mac keeps both in its login Keychain, one item for every paired
  app (service `job-search-as-a-process.telefono`, account `llaves`), never in a file; the
  device's record in `data/phone.json` (label «iPhone (app)») holds no secret.
- **App key.** The app keeps it in the Keychain with an access control of `biometryCurrentSet`
  or the device passcode, this device only, and reads it (which asks Face ID) when it opens and
  when it comes back after five minutes away. With it the app opens a session (below) and puts
  that session's cookie in a web view with a non-persistent store, so nothing the pages keep
  outlives the view. The session is never written to disk on either side.
- **Extensions key.** The second key, kept in the App Group's Keychain group
  (`group.io.github.deepflowcoder.hunter`) so a widget, notification or share extension can
  use it without Face ID. It never opens a session: it signs only the routes marked for
  extensions (`phone_ui.EXTENSION_ROUTES`). Both keys are listed, revoked and expired with
  their device: Desvincular and Apagar acceso delete them from the Mac's Keychain at once. A
  device unused for 90 days is refused from then on, and its keys leave the Keychain at the
  next pairing, Desvincular or Apagar acceso.
  The routes are `GET /api/extensiones/frase` and `POST /api/extensiones/compartir` (below), and the notice routes.
- **Talking only to your Mac.** No key ever travels after pairing. Before each exchange the app
  or extension asks `GET /api/reto?dispositivo=<id>&nonce=<random>&uso=app|extensiones`, and the
  Mac answers `{servidor, hora, firma}`: an HMAC-SHA256 with that key over
  `hunter-mac-v1`, the use, the id, the phone's nonce, the server run's random id and the Mac's
  clock (`tooling/phone_keys.py`, `HunterCore.MacLink`). Only a Mac that holds the key can make
  it, so something else listening on the Mac's address gets a challenge and nothing more: the
  app shows «Esto no es tu Mac» and sends nothing, and an extension stays silent. After the
  proof the request goes out signed: `Authorization: Hunter dispositivo=…, hora=…, nonce=…,
  servidor=…, firma=…`, an HMAC over `hunter-request-v1`, the use, the id, the method, the path
  with its query, the time, a new nonce and the server run's id. The Mac accepts it within five
  minutes of its own clock (the phone takes the time from the proof, so a wrong phone clock does
  not matter) and only once: a nonce seen before is refused (403 «Petición vencida o repetida.»),
  and a request signed for an earlier run of Hunter is refused too, so the app asks for a new
  proof once and tries again. The body is not signed: the TLS of `tailscale serve` carries it.
  `POST /api/sesion`, signed with the app key, opens a session for the web view and the deck and
  ends the device's earlier ones; a tailnet answer that found no session carries
  `X-Hunter-Session: none`, and the app then opens a new one. A challenge answered 401 (an
  unknown device) or 403 (phone access is off) makes the app forget its keys and ask to pair
  again. A phone paired by an earlier version of the app has no keys and pairs again once.
  `/api/extensiones/frase`: `{"frase", "hecha"}`, today's sentence of
  the weekday notice and the time the Mac made it (ISO 8601), or both `null` until it went out
  today (never on Saturday or Sunday). The notice routes are `POST /api/extensiones/aviso/activar` (the answer says whether
  the Mac holds an APNs key), `/desactivar` and `/probar` (see «iPhone notices»).
- **Widget** (`ios/HunterWidget`, «Frase del día»: small, medium and the Lock Screen's rectangular and inline
  sizes). It shows today's sentence of the weekday notice, read with the extensions key from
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
  thresholds, criteria, chips, `warn_chips` and `can_apply`. `warn_chips` names the chips the web draws as
  warnings (a posting that may be closed or is gone, a company already applied to), which the card draws in the same
  colours; a Mac older than that field sends none and its chips stay plain. `?k=<role key>` returns just that role (a refused
  card comes back that way). Swipe right is Postular, left Descartar, up En 7 días (at the accessibility text sizes the card
  scrolls inside itself, so up scrolls it and only the button defers), each with a
  haptic and 8 s of Deshacer; the decisions then go in order as one `lote` to `POST /disposicion`
  with `Accept: application/json` and their `envio` ids, so every gate, the same-company
  confirmation and idempotency stay on the Mac (`HunterCore.DeckQueue`). A refusal returns the card
  with the Mac's sentence. A role whose company the person already applied to carries the Mac's
  `same_warning` on its card, in the care colours; Postular there opens «¿Postular también a esta?»,
  and only its «Sí, postular también a esta» adds `misma_empresa: "1"` to that role's entry of the
  `lote` (never to another entry, never empty), which the Mac checks again as it does the web's
  checkbox. Cancelar decides nothing. `can_apply` is true only for roles the Mac's plain Postular accepts, so
  below the apply threshold the third button is «Ver el caso», which opens `/vacante` in the web
  view, where «Postular de todos modos» and its reason live. Leaving the app sends every waiting
  decision first. The tabs En curso, Después and Historial are Hunter's own pages in the web view. The tab bar's
  labels stop growing at xxxLarge, the largest size before the accessibility ones, and keep to one line; at the
  accessibility sizes a long press on a tab shows it large, as the system's own tab bars do.
  Colours come from `ui_base`'s light and dark `:root` palettes (`Palette.swift`, pinned by
  `tests/test_ios_palette.py`) and type from Space Grotesk and JetBrains Mono, bundled as variable
  TTFs made from `tooling/fonts` (iOS cannot load woff2).
- **Mandar a Hunter (share extension).** The iPhone's share sheet, from Safari, the LinkedIn app or any app,
  lists the Hunter extension (iOS names a share row after its app; its sheet is titled «Mandar a Hunter») for a web address or shared text (`ios/HunterShare`). It sends `{url, text}` to
  `POST /api/extensiones/compartir`, signed with the extensions key, and shows the Mac's own
  sentence, in Spanish: «Lista en Decidir.», «Ya estaba en Hunter.» or why it could not
  («Faltan datos de la vacante: abre Hunter y pega su descripción.», an address that is not a public
  https page, «Tu Mac no contesta»). The route (`phone_ui.Views.share`, tailnet Host only) hands the
  address to `prefill_ui.Views.share`, which calls `app_core.capture_one` as the Chrome extension's
  popup does, outside the app lock. A **linkedin.com address is never requested**
  (`discover.is_never_fetch`): only the address and the shared text are used (a `lnkd.in` short link is refused
  with «Abre la vacante y comparte su dirección completa»). Other public https pages are read like ＋.
  Shared text counts as the description only from 200 characters, and only then may its first line name the role
  («Puesto en Empresa»). A LinkedIn job whose share names no role (a short sentence such as «Mira esta vacante en
  LinkedIn») saves nothing yet: the Mac answers 422 with `pide: {puesto, empresa}`, `capture.fields`' guess from the
  sentence, and the sheet shows those two fields, Puesto and Empresa, to correct and confirm with «Guardar» (which
  sends the same share again with `puesto` and `empresa`). Nothing goes to a model from the sheet. The role is saved
  through `app_core.capture_one` with those words and the LinkedIn link as a reference only, and the LinkedIn
  `resolve_pending` step runs: if the company's Greenhouse, Lever or Ashby board has the posting, the sheet says
  «Lista en Decidir.»; if not the role stays «Sin descripción» and the sheet says «Guardada. <Empresa> usa su propia
  página: compártela desde «Solicitar».». Sharing that official page later, with the same company and title, adds its
  description to the same role instead of creating a second one (`tests/test_phone_share.py`). When the app sends only text, the first web address in it is used. The
  extension is a separate process and reads only the Mac's host (App Group defaults) and the extensions
  key (App Group Keychain group); the app key, behind Face ID in the app's own Keychain item, is never
  readable from it, and a request signed with it for the share route is refused. A revoked, expired or
  unknown device gets 401 («Esta app ya no está emparejada con tu Mac…»), and an answer that cannot prove
  it is the Mac gets nothing and says so.
- **Links.** `HunterCore.LinkPolicy` is the port of `tooling/ventana/Destino.swift`: Hunter's own
  address stays in the app, everything else opens in Safari, and linkedin.com never opens in the
  app. `javascript:`, `file:` and custom schemes open nothing.
- **When the Mac does not answer** (timeout, Tailscale off, or 502/503/504 from `tailscale serve`)
  the app shows «Tu Mac no contesta» with what to check.
- **Leaving the app.** Going to the background calls the page's `hunterBeforeQuit`, so the deck's
  waiting decisions are sent, and closes any share sheet or page dialog (they sit above the cover
  and the lock screen, so they must be opened again). Coming back after less than five minutes
  reloads the page without Face ID; after five minutes (or if the clock moved back) the app key is read
  again, which asks Face ID. Opening the app always asks Face ID. While the app is not active
  (app switcher, Control Center) a plain cover hides the pages.
- **Files.** A page that answers with `Content-Disposition: attachment`, or a type the web view
  cannot show (the CV or note on Vacante, a study PDF), downloads to a private temporary file and
  opens the iOS share sheet to save or send it; the file is deleted afterwards
  (`LinkPolicy.isAttachment`, the port of `Destino.esAdjunto`).

The Xcode project is generated from `ios/project.yml` with XcodeGen and never committed (CI runs XcodeGen's release
zip at the version and sha256 kept in `ios/xcodegen/SHA256SUMS`);
`ios/HunterCore` holds the pure logic with XCTest tests (`swift test --package-path ios/HunterCore`).
`.github/workflows/ios.yml` runs them on `xcode-27` (the iOS 27 simulator; the Release build and icon check run in their own job, `ios-release`), builds for the simulator without a signing
identity, and runs one XCUITest journey against Hunter's real server on the runner over a synthetic
search (`tests/ios_server.py`): pair by code (confirming the test host, which is not a `.ts.net` name),
simulated Face ID, open Decidir, discard a card and leave (the Mac must have the decision), a short trip
(no Face ID) and a five-minute trip (Face ID), a CV download reaching the share sheet and closing when the
app leaves, the outage screen, and the app aimed at `tests/ios_impostor.py`, which answers everything as
if it were Hunter without the keys: the app must show «Esto no es tu Mac» and the workflow then checks
that the impostor received only challenges, with no Authorization header, cookie or body. A second XCUITest
(`ShareTests`, which needs the pairing the journey leaves) opens a synthetic posting address in Safari through
`XCUIDevice.system.open`, shares it with the row «Hunter» (iOS names a share row
after its app) and expects the extension's sheet, titled «Mandar a Hunter», to say «Lista en Decidir.»; the workflow
then checks that the Mac holds the role. The server's page client
answers only that address, so nothing leaves the runner. The
journey answers Face ID only where it expects the prompt; its screenshots are kept as artifacts. The test build waits
60 s instead of 15 s for a page or the deck before its outage screen (`Endpoint.timeout`): the runner's server shares
the machine with the simulator and has taken over 15 s to answer there. For the same reason the server builds its
synthetic search before the simulator boots. Nothing here installs the app on a phone: a version tag builds, signs and
uploads it to TestFlight (docs/compartir.md «The iPhone app on TestFlight»).

In the code: `POST /api/emparejar` is `phone_ui.Views.pair_app`, `GET /api/reto` is `phone_ui.Views.challenge` and
`POST /api/sesion` is `phone_ui.Views.open_session`; `phone_keys.Store` keeps the two keys of every device in one
Keychain item and checks each signed request (`Store.verify`). The app, the widget, the notification extension and the
share extension share the Mac's one address (and the widget its last sentence) through `SharedStore`
(`ios/HunterCore`). A piece of the sentence that `SentenceParts.safePatterns` does not list stays hidden while the
iPhone is locked. Only the debug build honours `-HunterUITest` (`ios/Hunter/TestMode.swift`), which aims the app at
http for the CI server; a release build always uses https, and a post-build script in `ios/project.yml` drops the
`hunter-ci.test` http exception from every bundle it builds. The script names the processed Info.plist as its input,
the only way Xcode orders it after that file is written. `tooling/testflight.py bundle` checks that no bundle kept the
exception, in `.github/workflows/ios.yml`'s Release build and on the archive before the TestFlight upload.

## Another account on the same Mac

Hunter listens on 127.0.0.1:18094, and `tailscale serve` hands your tailnet's
requests to that port, whatever program holds it. While Hunter is off, another
account on this Mac (a family member's, say) can hold that port and receive what
the phone sends. The iPhone app and its extensions send it nothing it can use: the
challenge above fails, so no key, session or signed request goes out, and a signed
request seen on the way would be refused if sent again or after five minutes. A
browser sends it only a session that died with Hunter («While Hunter is off», above).

What stays open:

- **A phone paired in the browser** (Safari or the home-screen web app) loads its pages
  from whatever holds the port, so that program can delete the browser's key (the phone
  then asks to be paired again), show a page that looks like Hunter's, or have the key
  sign what it likes while its page is open. None of those signatures opens a session
  once Hunter runs again.
- **Hunter on another port** (`BUSQUEDA_PUERTO`) while something else holds 18094: that
  program could pass the app's requests through to Hunter as they happen and read the
  answers. The proof shows a key is behind the answer, not which program carries it.
- **A page loaded after Hunter stops**, while the app is open, comes from whatever
  holds the port then. The session it carries died with Hunter, so it opens nothing,
  but the page shown is not Hunter's. The app checks the Mac again when it opens a
  session: on opening, after five minutes away and on Reintentar.
- **A deck left open across an outage.** On «Tu Mac no contesta», leaving the app still
  sends the deck's waiting decisions with the session's cookie, as it does with the Mac
  reachable, and the retries after it do too, with no challenge first. If something else
  took the port meanwhile, it gets those decisions and a cookie for a session that died
  with Hunter. Once a challenge fails («Esto no es tu Mac») the app drops the deck and
  sends nothing more.
- **A 401 or 403 from the port** (another account's own Hunter, which does not know this
  phone, or has its phone access off) makes the app forget its keys and ask to pair again.
  Nothing is obtained, but the phone needs a new pairing.

Serving the phone's door from a Unix socket in a 0700 folder instead of the port was
considered and not adopted: the `tailscale serve` reference documents local ports as
its targets, and the macOS Tailscale apps run sandboxed, outside your account's
private folders.

## Apagar o desvincular

- **Desvincular** next to a device (Ajustes → Teléfono): that phone's sessions and
  key stop working, and an app's keys leave the Mac's Keychain; the others stay.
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
  your Mac for the sentence, signed with the extensions key once the Mac proved it holds it
  (`GET /api/extensiones/frase`, over your tailnet), and replaces the body with its lock-screen text: only the
  pieces `SentenceParts.split` marks safe (the week's word and the counts), then «Abre Hunter para ver más»
  (`Notice.lockScreenText`). A company's name never reaches the notice, which shows on a locked iPhone;
  «Va bien · 2 decisiones · Entrevista: Kiln» arrives as «Va bien · 2 decisiones · Abre Hunter para ver más».
  If the Mac does not answer, or cannot prove it is the Mac, «Hunter tiene algo para ti» stays. The Mac records
  the day's sentence before it sends the push (`daily_notice.send`), so the extension finds it.
- **Your Apple key, once.** In your Apple developer account make an APNs key that is **production-only and
  limited to one topic**, `io.github.deepflowcoder.hunter`, and download the `.p8`. In Ajustes → Teléfono →
  «Avisos en el iPhone» pick it and type the key id and the team id (10 letters or digits each). The file is a
  raw-body upload to `/telefono/aviso/llave` and goes
  to your Mac's Keychain (service `job-search-as-a-process.apns`), never to a file or a command line (Hunter
  hands it to `security -i` on standard input); the two ids are not secret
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
  extension's code directly in the simulator (the sentence's lock-screen text replaces the placeholder; a silent
  Mac leaves it).
  `xcrun simctl push` does not launch the extension, so that CI step is informational; the system's own call is
  checked on a real iPhone.
