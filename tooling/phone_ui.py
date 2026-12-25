"""phone_ui.py — how a phone gets in: the QR link or the typed code, then a key only the phone can use.

A browser (Safari or the home-screen web app) pairs by making an ECDSA P-256 key that it will not export and
keeping it in its own storage; the Mac keeps only the public half (tooling/phone.py). With no session, a tailnet
page carries a single-use challenge of this server run, the page's script signs it, and the signature opens a
session. The iPhone app pairs over /api/emparejar and gets two keys the Mac keeps in its Keychain; before it sends
anything it asks the Mac to prove it holds them (GET /api/reto), then signs every request with them
(tooling/phone_keys.py). Whatever holds the Mac's port while Hunter is off can collect from a browser only a session
that died with Hunter and signatures of challenges no running Hunter issued, and from the app nothing, so nothing it
receives opens a session later.

`Views` is built and routed in app.make_handler. Every function takes the request handler `h`.
"""
import json

try:
    import apns
    import daily_notice
    import failures
    import phone
    import phone_keys
    import uploads
    from ui_base import CSS, HEAD_ICONS, _e
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import apns, daily_notice, failures, phone, phone_keys, uploads
    from tooling.ui_base import CSS, HEAD_ICONS, _e

try:
    import rutas
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import rutas

SESSION_FLAGS = "HttpOnly; Secure; SameSite=Strict; Path=/"
MAX_JSON = 4096
MAX_SHARE = 100_000  # bytes of one shared page's address and text
APP_LABEL = "iPhone (app)"
NEW_CODE = "Pide un código nuevo en tu Mac: Ajustes → Teléfono → Emparejar teléfono."
OLD_PAIRING = ("Hunter ya no recuerda los teléfonos con su forma anterior. Empareja este una vez más con el código "
               "que aparece en tu Mac: Ajustes → Teléfono → Emparejar teléfono.")
UNPAIRED = ("Este teléfono ya no está emparejado con tu Mac. Empareja de nuevo con el código que aparece en tu Mac: "
            "Ajustes → Teléfono → Emparejar teléfono.")
SIGN_IN_FAILED = "No pude abrir Hunter con la llave de este teléfono. Pulsa Reintentar."
PAIR_FAILED = ("No pude guardar la llave en este navegador. Si usas navegación privada, empareja desde una ventana "
               "normal. " + NEW_CODE)
UNREADABLE = "No pude leer el archivo del teléfono; no lo sobrescribí."

# The page side of the browser key: make it unexportable and keep it in IndexedDB at pairing, sign this run's
# challenge with it afterwards. The text it signs starts with phone.SIGNED and its lines match phone_ui's checks.
KEY_SCRIPT = r"""(() => {
  const root = document.getElementById("telefono"), d = root.dataset;
  const $ = id => document.getElementById(id);
  const fail = text => { $("aviso").textContent = text || d.fallo; $("aviso").hidden = false; };
  const form = () => { $("emparejar").hidden = false; $("codigo").focus(); };
  const refused = text => { fail(text); $("otro").hidden = false; };
  const store = (mode, act) => new Promise((ok, no) => {
    const open = indexedDB.open("hunter-telefono", 1);
    open.onupgradeneeded = () => open.result.createObjectStore("llave");
    open.onerror = () => no(open.error);
    open.onsuccess = () => {
      const db = open.result, t = db.transaction("llave", mode), r = act(t.objectStore("llave"));
      t.oncomplete = () => { db.close(); ok(r.result); };
      t.onerror = t.onabort = () => { db.close(); no(t.error); };
    };
  });
  const read = () => store("readonly", s => s.get("dispositivo"));
  const forget = () => store("readwrite", s => s.delete("dispositivo"));
  const b64 = buf => btoa(String.fromCharCode(...new Uint8Array(buf)))
    .replace(/[+]/g, "-").replace(/[/]/g, "_").replace(/=+$/, "");
  const sign = (key, ...parts) => crypto.subtle.sign({name: "ECDSA", hash: "SHA-256"}, key,
    new TextEncoder().encode([@SIGNED@, ...parts].join("\n"))).then(b64);
  const post = (path, body) => fetch(path, {method: "POST", credentials: "same-origin",
      headers: {"Content-Type": "application/json"}, body: JSON.stringify(body)})
    .then(r => r.json().catch(() => ({})).then(a => Object.assign(a, {ok: r.ok})));

  async function pair() {
    const keys = await crypto.subtle.generateKey({name: "ECDSA", namedCurve: "P-256"}, false, ["sign"]);
    await store("readwrite", s => s.put({id: d.dispositivo, llave: keys.privateKey}, "dispositivo"));
    const kept = await read();
    if (!kept || kept.id !== d.dispositivo || !(kept.llave instanceof CryptoKey)) return refused();
    const answer = await post("/emparejar/llave", {inscripcion: d.inscripcion,
      llave: b64(await crypto.subtle.exportKey("raw", keys.publicKey)),
      firma: await sign(kept.llave, "emparejar", d.host, d.dispositivo, d.inscripcion)});
    if (!answer.ok) {
      await forget().catch(() => {});
      return refused(answer.error);
    }
    if (navigator.storage && navigator.storage.persist) navigator.storage.persist().catch(() => {});
    location.replace("/");
  }

  async function enter() {
    $("emparejar").hidden = true;
    let kept = null;
    try { kept = await read(); } catch (e) { kept = null; }
    if (!kept || !(kept.llave instanceof CryptoKey)) return form();
    $("entrando").hidden = false;
    let answer = {};
    try {
      answer = await post("/emparejar/entrar", {dispositivo: kept.id, reto: d.reto,
        firma: await sign(kept.llave, "entrar", d.host, kept.id, d.reto)});
    } catch (e) { answer = {}; }
    if (answer.ok) return location.reload();
    $("entrando").hidden = true;
    form();
    if (answer.olvidar) await forget().catch(() => {});
    else $("reintentar").hidden = false;
    fail(answer.error);
  }

  addEventListener("pageshow", e => { if (e.persisted) location.reload(); });
  if (!window.indexedDB || !window.crypto || !crypto.subtle) {
    if (d.modo === "emparejar") fail();
    return;
  }
  if (d.modo === "emparejar") pair().catch(() => refused());  // the browser's own error text is English
  else enter();
})();""".replace("@SIGNED@", json.dumps(phone.SIGNED))

# On every tailnet answer that found no session: the app then opens a new one (POST /api/sesion) instead of
# reading the 403 as a stale form or a lost pairing.
NO_SESSION = ("X-Hunter-Session", "none")
APP_UNPAIRED = "Esta app ya no está emparejada con tu Mac."
KEYCHAIN_DOWN = "Tu Mac no pudo leer el llavero (¿está bloqueado?). Inténtalo de nuevo en un momento."


class Views:
    def routes(self):
        return [
            # The pairing doors answer any method: PAIRING_ROUTES gives each its own methods and the 405 for the rest.
            *[rutas.Route("ANY", path, lambda h: self.pairing(h, h.command, h.route_path, h.q), before_session=True)
              for path in self.PAIRING_ROUTES],
            rutas.Route("ANY", "/api/", lambda h: self.api(h, h.command, h.route_path), before_session=True, prefix=True),
        ]

    def __init__(self, app, share):
        self.app = app
        self.share_role = share  # (url, text) -> (saved, sentence); prefill_ui.Views.share

    def on_tailnet(self, h):
        """The paired tailnet Host, never loopback: device cookies and pairing codes open nothing on the Mac's own."""
        cfg = self.app.phone_cfg()
        host = h.headers.get("Host", "")
        return bool(cfg.get("enabled") and cfg.get("host") and host in (cfg["host"], f"{cfg['host']}:443"))

    def session(self, h):
        """Every tailnet request re-reads its device, and a session whose device was unlinked or expired ends here. A
        browser's session comes only from a signed challenge (sign_in), the app's only from a signed POST /api/sesion
        (tooling/phone_keys.py), so no cookie a phone keeps opens one; a device cookie of the earlier pairing is
        deleted from the phone. The 90 days slide when last_seen is written (once a day)."""
        app = self.app
        if not self.on_tailnet(h):
            return
        if h._cookie(app.device_cookie):
            h.set_cookies.append(("Set-Cookie", app.forget_device_cookie()))
        if h.sess is not None and h.sess.get("via") == "phone":
            cfg, device_id = app.phone_cfg(), h.sess.get("device")
            if h.sess.get("signed") and phone.app_device(cfg, device_id) is not None:
                return
            keyed = phone.key_device(cfg, device_id) if h.sess.get("key") else None
            if keyed is not None:
                phone.touch(keyed["id"], app.phone_state)
                return
            app.sessions.pop(h.sid, None)
            h.sid, h.sess = None, None
        if h.sess is None:
            h.set_cookies.append(NO_SESSION)

    def _shell(self, h, status, title, body):
        h._send(status, "<!doctype html><html lang=es><head><meta charset=utf-8>"
                        "<meta name=viewport content=\"width=device-width,initial-scale=1\">"
                        f"<title>{_e(title)} — Hunter</title>{HEAD_ICONS}<style>{CSS}</style></head><body><main>"
                        f"{body}</main><script nonce=\"{h.nonce}\">{KEY_SCRIPT}</script></body></html>")

    def page(self, h, error="", status=403):
        """What a tailnet request with no session sees. A browser that keeps its key signs this run's challenge and
        is back in by itself; one without a key gets the code form, for the home-screen app that cannot use the QR."""
        app = self.app
        if not error and h._cookie(app.device_cookie):
            error = OLD_PAIRING
        challenge = app.mint_challenge()
        host = app.phone_cfg().get("host", "")
        self._shell(h, status, "Emparejar", (
            f'<div id=telefono data-modo=entrar data-host="{_e(host)}" data-reto="{_e(challenge)}" '
            f'data-fallo="{_e(SIGN_IN_FAILED)}">'
            "<section id=entrando hidden><h1>Abriendo Hunter…</h1>"
            "<p class=sub>Este teléfono se identifica con la llave que guardó al emparejarlo.</p></section>"
            "<section id=emparejar><h1>Emparejar este teléfono</h1>"
            "<p class=sub>En tu Mac abre Ajustes → Teléfono y pulsa «Emparejar teléfono». "
            "Escribe aquí el código de 8 dígitos que aparece junto al QR.</p>"
            f'<p class="flash err" id=aviso role=alert{"" if error else " hidden"}>{_e(error)}</p>'
            '<p id=reintentar hidden><a class="btn t" href="">Reintentar</a></p>'
            "<form method=post action=/emparejar>"
            "<label for=codigo>Código de emparejamiento</label>"
            "<input id=codigo name=codigo inputmode=numeric autocomplete=one-time-code "
            "pattern=\"[0-9 ]*\" maxlength=12 required autofocus>"
            "<div class=row><button class=p>Emparejar</button></div></form></section></div>"))

    def enroll_page(self, h):
        """After a redeemed QR link or code: the page that has this browser make its key and send the public half."""
        app = self.app
        token, device_id = app.mint_enrollment()
        host = app.phone_cfg().get("host", "")
        self._shell(h, 200, "Emparejar", (
            f'<div id=telefono data-modo=emparejar data-host="{_e(host)}" data-inscripcion="{_e(token)}" '
            f'data-dispositivo="{_e(device_id)}" data-fallo="{_e(PAIR_FAILED)}">'
            "<h1>Emparejando este teléfono…</h1>"
            "<p class=sub>Este navegador guarda una llave que nunca sale de él. Con ella vuelve a entrar solo, "
            "también después de que Hunter se reinicie.</p>"
            '<p class="flash err" id=aviso role=alert hidden></p>'
            '<p id=otro hidden><a class="btn t" href="/">Escribir un código nuevo</a></p>'
            '<noscript><p class="flash err">Para emparejar, este navegador necesita JavaScript.</p></noscript>'
            "</div>"))

    PAIRING_ROUTES = {"/emparejar": {"GET", "POST"}, "/emparejar/llave": {"POST"}, "/emparejar/entrar": {"POST"}}

    def pairing(self, h, method, path, q):
        """The doors a phone uses before it has a session, handled before the session check."""
        if method not in self.PAIRING_ROUTES[path]:
            return h._plain(405, "Esa dirección no se abre así.")
        if path == "/emparejar":
            return self.qr(h, q) if method == "GET" else self.code(h)
        return self.enroll(h) if path == "/emparejar/llave" else self.sign_in(h)

    def qr(self, h, q):
        """The QR link: redeems the single-use pairing token, then this browser makes its key (enroll_page)."""
        app = self.app
        cfg = app.phone_cfg()
        if not (cfg.get("enabled") and cfg.get("host")):
            return h._plain(403, "El acceso desde el teléfono está apagado.")
        if not app.take_pairing(q.get("t", "")):
            return h._plain(403, "Ese enlace ya se usó o venció. " + NEW_CODE)
        self.enroll_page(h)

    def _key_request(self, h):
        """The JSON body of a key door (enroll, sign_in), or None once refused: tailnet Host, JSON, the tailnet
        Origin (a page's fetch always sends it), and a small body."""
        if not self.on_tailnet(h):
            self._json(h, 403, ok=False, error="El acceso desde el teléfono está apagado.")
            return None
        if (h.headers.get("Content-Type") or "").split(";")[0].strip().lower() != "application/json":
            self._json(h, 415, ok=False, error="Petición no válida.")
            return None
        if h.headers.get("Origin") != f"https://{self.app.phone_cfg()['host']}":
            self._json(h, 403, ok=False, error="Petición no válida.")
            return None
        try:
            size = uploads.read_length(h, MAX_JSON, name="La petición", allow_empty=False)
            body = json.loads(h.rfile.read(size))
            if not isinstance(body, dict):
                raise ValueError
        except (uploads.TooBig, ValueError):
            self._json(h, 400, ok=False, error="Petición no válida.")
            return None
        return body

    def _open(self, h, device):
        """A session for a browser that proved it holds its device's key; it lives only in this server's memory."""
        app = self.app
        sid = app.new_session(via="phone")
        app.sessions[sid].update({"device": device["id"], "key": True})
        h.set_cookies.append(("Set-Cookie", f"{app.cookie}={sid}; {SESSION_FLAGS}"))

    def enroll(self, h):
        """POST /emparejar/llave {inscripcion, llave, firma}: the new key's public half, signed by the key itself as
        the browser read it back from its storage, so a key that storage lost never becomes a device. Spends the
        enrollment; the device and its first session start here."""
        app = self.app
        body = self._key_request(h)
        if body is None:
            return
        token = body.get("inscripcion")
        device_id = app.take_enrollment(token)
        if device_id is None:
            return self._json(h, 403, ok=False, error="Este emparejamiento venció. " + NEW_CODE)
        try:
            key = phone.decode_key(body.get("llave"))
        except ValueError:
            return self._json(h, 400, ok=False, error="Petición no válida.")
        if not phone.signed(body["llave"], body.get("firma"), "emparejar", app.phone_cfg()["host"], device_id, token):
            return self._json(h, 403, ok=False, error=PAIR_FAILED)
        with app.lock:
            try:
                device = phone.add_device(phone.label_for(h.headers.get("User-Agent", "")), device_id, key,
                                          app.phone_state)
            except phone.state_file.Unreadable:
                return self._json(h, 500, ok=False, error=UNREADABLE)
        self._open(h, device)
        self._json(h, 200, ok=True)

    def sign_in(self, h):
        """POST /emparejar/entrar {dispositivo, reto, firma}: the device's key signed a challenge this run issued,
        which the attempt spends. A device the Mac no longer has, or a signature its key did not make, answers
        `olvidar` so the page drops its key and shows the code form."""
        app = self.app
        body = self._key_request(h)
        if body is None:
            return
        challenge = body.get("reto")
        if not app.take_challenge(challenge):
            return self._json(h, 403, ok=False, error=SIGN_IN_FAILED)
        cfg = app.phone_cfg()
        device = phone.key_device(cfg, body.get("dispositivo") if isinstance(body.get("dispositivo"), str) else None)
        if device is None or not phone.signed(device["key"], body.get("firma"), "entrar", cfg["host"], device["id"],
                                              challenge):
            return self._json(h, 403, ok=False, olvidar=True, error=UNPAIRED)
        phone.touch(device["id"], app.phone_state)
        self._open(h, device)
        self._json(h, 200, ok=True)

    def code(self, h):
        """POST /emparejar: the typed code, from a phone with no session yet; tailnet Host only."""
        app = self.app
        if not self.on_tailnet(h):
            return h._plain(403, "El acceso desde el teléfono está apagado.")
        try:
            form = h._form()
        except (uploads.TooBig, ValueError) as e:
            return h._plain(400, str(e))
        origin = h.headers.get("Origin")
        if origin and origin not in phone.allowed_origins(app.phone_cfg(), app.port):
            return h._plain(403, "Formulario vencido: recarga la página e inténtalo de nuevo.")
        with app.lock:
            redeemed = app.take_code(form.get("codigo", ""))
        if not redeemed:
            return self.page(h, "Ese código no coincide o ya venció. " + NEW_CODE)
        self.enroll_page(h)

    # ---- the iPhone app's door: JSON, no cookie, tailnet Host only ----
    def _json(self, h, status, **data):
        h._send(status, json.dumps(data, ensure_ascii=False), "application/json; charset=utf-8")

    def sentence(self, h, device):
        """GET /api/extensiones/frase: today's sentence of the weekday notice and when it was made, or nulls."""
        found = daily_notice.today_sentence() or {"frase": None, "hecha": None}
        self._json(h, 200, **found)

    def share(self, h, device):
        """POST /api/extensiones/compartir {url, text}: the share sheet's «Mandar a Hunter». Answers
        {ok, mensaje} (the sentence the sheet shows), 200 when the role is held and 422 when it could not be.
        The route takes no app lock: the capture path locks only to read and write."""
        try:
            size = uploads.read_length(h, MAX_SHARE, name="Lo compartido", allow_empty=False)
            body = json.loads(h.rfile.read(size))
            if not isinstance(body, dict):
                raise ValueError
        except uploads.TooBig:
            return self._json(h, 413, ok=False, mensaje="Lo compartido es demasiado grande.")
        except ValueError:
            return self._json(h, 400, ok=False, mensaje="Petición no válida.")
        url, text = body.get("url"), body.get("text")
        if not all(isinstance(x, (str, type(None))) for x in (url, text)):
            return self._json(h, 400, ok=False, mensaje="Petición no válida.")
        saved, sentence = self.share_role(url, text)
        self._json(h, 200 if saved else 422, ok=saved, mensaje=sentence)

    def api(self, h, method, path):
        """/api/*: the app has no browser session. Pairing redeems the QR token or the typed code for the device's
        keys; the challenge proves this Mac holds them; every other route takes a request signed with one of them
        (`Authorization: Hunter …`, phone_keys): the app key opens a session, the extensions key only the routes
        marked for extensions. A fixed credential opens nothing here."""
        if not self.on_tailnet(h):
            return self._json(h, 403, error="El acceso desde el teléfono está apagado.")
        if path == "/api/emparejar":
            return self.pair_app(h) if method == "POST" else self._json(h, 405, error="Usa la app de Hunter.")
        if path == "/api/reto":
            return self.challenge(h) if method == "GET" else self._json(h, 405, error="Usa la app de Hunter.")
        if path == "/api/sesion":
            purpose, route = "app", Views.open_session if method == "POST" else None
        else:
            routes = self.EXTENSION_ROUTES.get(path)
            if routes is None:
                return self._json(h, 404, error="No existe esa dirección.")
            purpose, route = "extensiones", routes.get(method)
        if route is None:
            return self._json(h, 405, error="Usa la app de Hunter.")
        signed = phone_keys.parse_header(h.headers.get("Authorization", ""))
        device = phone.app_device(self.app.phone_cfg(), signed and signed["device"])
        if device is None:
            return self._json(h, 401, error=APP_UNPAIRED)
        try:
            ok = self.app.phone_keys.verify(signed, purpose, method, h.path)
        except phone_keys.Unavailable as e:
            failures.record(failures.route(h), e)
            return self._json(h, 503, error=KEYCHAIN_DOWN)
        if not ok:
            return self._json(h, 403, error="Petición vencida o repetida.")
        phone.touch(device["id"], self.app.phone_state)
        return route(self, h, device)

    def challenge(self, h):
        """GET /api/reto?dispositivo=&nonce=&uso=app|extensiones: proves this Mac holds the device's key before the
        app sends anything signed. It reveals nothing a request could reuse: the proof's text starts apart from a
        request's, and its nonce is the phone's own."""
        device_id, nonce, purpose = (h.q.get(k, "") for k in ("dispositivo", "nonce", "uso"))
        if (not phone_keys.ID_RX.match(device_id) or not phone_keys.NONCE_RX.match(nonce)
                or purpose not in phone_keys.PURPOSES):
            return self._json(h, 400, error="Petición no válida.")
        if phone.app_device(self.app.phone_cfg(), device_id) is None:
            return self._json(h, 401, error=APP_UNPAIRED)
        try:
            answer = self.app.phone_keys.proof(device_id, purpose, nonce)
        except phone_keys.Unavailable as e:
            failures.record(failures.route(h), e)
            return self._json(h, 503, error=KEYCHAIN_DOWN)
        if answer is None:
            return self._json(h, 401, error=APP_UNPAIRED)
        self._json(h, 200, **answer)

    def open_session(self, h, device):
        """POST /api/sesion, signed with the app key: a session for the web view and the deck, which lives only in
        this server's memory, so stopping Hunter ends it. The device's earlier sessions end here."""
        app = self.app
        with app.lock:
            app.drop_phone_sessions(device["id"])
            sid = app.new_session(via="phone")
            app.sessions[sid].update({"device": device["id"], "signed": True})
        self._json(h, 200, cookie=app.cookie, sesion=sid)

    def notices_on(self, h, device):
        """POST /api/extensiones/aviso/activar {"token"}: the app got an address from Apple after the person allowed notices."""
        try:
            size = uploads.read_length(h, MAX_JSON, name="La petición", allow_empty=False)
            body = json.loads(h.rfile.read(size))
            token = body.get("token") if isinstance(body, dict) else None
            if not isinstance(token, str):
                raise ValueError
            with self.app.lock:
                phone.set_token(device["id"], token, self.app.phone_state)
        except (uploads.TooBig, ValueError):
            return self._json(h, 400, error="Petición no válida.")
        except phone.state_file.Unreadable:
            return self._json(h, 500, error="No pude leer el archivo del teléfono; no lo sobrescribí.")
        self._json(h, 200, llave=apns.configured(), activo=True)

    def notices_off(self, h, device):
        """POST /api/extensiones/aviso/desactivar: the person turned notices off in the app."""
        with self.app.lock:
            phone.clear_token(device["id"], self.app.phone_state)
        self._json(h, 200, llave=apns.configured(), activo=False)

    def notices_test(self, h, device):
        """POST /api/extensiones/aviso/probar: one notice now, to this iPhone only."""
        ok, message = apns.test_notice(device["id"], phone_path=self.app.phone_state)
        self._json(h, 200 if ok else 409, **({"mensaje": message} if ok else {"error": message}))

    EXTENSION_ROUTES = {"/api/extensiones/frase": {"GET": sentence},
                        "/api/extensiones/aviso/activar": {"POST": notices_on},
                        "/api/extensiones/aviso/desactivar": {"POST": notices_off},
                        "/api/extensiones/aviso/probar": {"POST": notices_test},
                        "/api/extensiones/compartir": {"POST": share}}

    def pair_app(self, h):
        app = self.app
        if (h.headers.get("Content-Type") or "").split(";")[0].strip().lower() != "application/json":
            return self._json(h, 415, error="Petición no válida.")
        origin = h.headers.get("Origin")
        if origin and origin not in phone.allowed_origins(app.phone_cfg(), app.port):
            return self._json(h, 403, error="Petición no válida.")
        try:
            size = uploads.read_length(h, MAX_JSON, name="La petición", allow_empty=False)
            body = json.loads(h.rfile.read(size))
            if not isinstance(body, dict):
                raise ValueError
        except (uploads.TooBig, ValueError):
            return self._json(h, 400, error="Petición no válida.")
        token, code = body.get("t"), body.get("codigo")
        with app.lock:
            ok = (app.take_pairing(token) if isinstance(token, str) and token
                  else app.take_code(code) if isinstance(code, str) else False)
            if not ok:
                return self._json(h, 403, error="Ese código no coincide o ya venció. Pide uno nuevo en tu Mac: "
                                                "Ajustes → Teléfono → Emparejar teléfono.")
            keep = phone.app_device_ids(app.phone_cfg())
        device_id = phone.new_device_id()
        try:
            # The Keychain can wait on a dialog: never under the app lock.
            app_key, extensions_key = app.phone_keys.mint(device_id, keep)
        except phone_keys.Unavailable as e:
            failures.record(failures.route(h), e)
            return self._json(h, 503, error="No pude guardar las llaves en el llavero de tu Mac (¿está bloqueado?). "
                                            "Pide un código nuevo e inténtalo otra vez.")
        with app.lock:
            try:
                phone.add_app_device(APP_LABEL, device_id, app.phone_state)
            except phone.state_file.Unreadable:
                return self._json(h, 500, error=UNREADABLE)
        self._json(h, 200, dispositivo=device_id, llave_app=app_key, llave_extensiones=extensions_key)
