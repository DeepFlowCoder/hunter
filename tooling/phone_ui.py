"""phone_ui.py — how a phone gets in: the QR link, the typed code, and the device cookie that keeps it signed in.

`Views` is built and routed in app.make_handler. Every function takes the request handler `h`.
"""
import json

try:
    import apns
    import daily_notice
    import phone
    import uploads
    from ui_base import CSS, HEAD_ICONS, _e
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import apns, daily_notice, phone, uploads
    from tooling.ui_base import CSS, HEAD_ICONS, _e

SESSION_FLAGS = "HttpOnly; Secure; SameSite=Strict; Path=/"
MAX_JSON = 4096
MAX_SHARE = 100_000  # bytes of one shared page's address and text
APP_LABEL = "iPhone (app)"


class Views:
    def __init__(self, app, share):
        self.app = app
        self.share_role = share  # (url, text) -> (saved, sentence); prefill_ui.Views.share

    def on_tailnet(self, h):
        """The paired tailnet Host, never loopback: device cookies and pairing codes open nothing on the Mac's own."""
        cfg = self.app.phone_cfg()
        host = h.headers.get("Host", "")
        return bool(cfg.get("enabled") and cfg.get("host") and host in (cfg["host"], f"{cfg['host']}:443"))

    def session(self, h):
        """Every tailnet request re-reads its device cookie: it opens a session when there is none, and a session
        whose device was unlinked or expired ends here. The 90 days slide when last_seen is written (once a day)."""
        app = self.app
        if not self.on_tailnet(h):
            return
        credential = h._cookie(app.device_cookie)
        device = app.device_for(credential)
        if h.sess is not None and h.sess.get("via") == "phone" and (
                device is None or device["id"] != h.sess.get("device")):
            app.sessions.pop(h.sid, None)
            h.sid, h.sess = None, None
        if device is None:
            return
        if h.sess is None:
            h.sid = app.new_session(via="phone")
            h.sess = app.sessions[h.sid]
            h.sess["device"] = device["id"]
            h.set_cookies.append(("Set-Cookie", f"{app.cookie}={h.sid}; {SESSION_FLAGS}"))
        if phone.touch(device["id"], app.phone_state):
            h.set_cookies.append(("Set-Cookie", app.device_cookie_header(credential)))

    def _pair(self, h):
        """Pairs this phone: its own credential and a session bound to it; returns the two Set-Cookie headers."""
        app = self.app
        credential, device = phone.add_device(phone.label_for(h.headers.get("User-Agent", "")), app.phone_state)
        sid = app.new_session(via="phone")
        app.sessions[sid]["device"] = device["id"]
        return [("Set-Cookie", f"{app.cookie}={sid}; {SESSION_FLAGS}"),
                ("Set-Cookie", app.device_cookie_header(credential))]

    def page(self, h, error="", status=403):
        """What a tailnet request with no session sees: the code form, for the home-screen app that cannot use the QR."""
        note = f'<p class="flash err">{_e(error)}</p>' if error else ""
        h._send(status, "<!doctype html><html lang=es><head><meta charset=utf-8>"
                        "<meta name=viewport content=\"width=device-width,initial-scale=1\">"
                        f"<title>Emparejar — Hunter</title>{HEAD_ICONS}<style>{CSS}</style></head><body><main>"
                        "<h1>Emparejar este teléfono</h1>"
                        "<p class=sub>En tu Mac abre Ajustes → Teléfono y pulsa «Emparejar teléfono». "
                        "Escribe aquí el código de 8 dígitos que aparece junto al QR.</p>"
                        f"{note}<form method=post action=/emparejar>"
                        "<label for=codigo>Código de emparejamiento</label>"
                        "<input id=codigo name=codigo inputmode=numeric autocomplete=one-time-code "
                        "pattern=\"[0-9 ]*\" maxlength=12 required autofocus>"
                        "<div class=row><button class=p>Emparejar</button></div></form>"
                        "</main></body></html>")

    def qr(self, h, q):
        """The QR link: redeems the single-use pairing token into a device and a phone session."""
        app = self.app
        cfg = app.phone_cfg()
        if not (cfg.get("enabled") and cfg.get("host")):
            return h._plain(403, "El acceso desde el teléfono está apagado.")
        if not app.take_pairing(q.get("t", "")):
            return h._plain(403, "Ese enlace ya se usó o venció. Pide uno nuevo en tu Mac: "
                                    "Ajustes → Teléfono → Emparejar teléfono.")
        try:
            cookies = self._pair(h)
        except phone.state_file.Unreadable:
            return h._plain(500, "No pude leer el archivo del teléfono; no lo sobrescribí.")
        h._redirect("/", headers=cookies)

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
            if not app.take_code(form.get("codigo", "")):
                return self.page(h, "Ese código no coincide o ya venció. Pide uno nuevo en tu Mac: "
                                    "Ajustes → Teléfono → Emparejar teléfono.")
            try:
                cookies = self._pair(h)
            except phone.state_file.Unreadable:
                return h._plain(500, "No pude leer el archivo del teléfono; no lo sobrescribí.")
        h._redirect("/", headers=cookies)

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
        """/api/*: the app has no browser session. Pairing redeems the QR token or the typed code for credentials;
        every other route here is marked for extensions and opens only with that credential (a Bearer header,
        never the device cookie, so it opens no screen)."""
        app = self.app
        if not self.on_tailnet(h):
            return self._json(h, 403, error="El acceso desde el teléfono está apagado.")
        if path == "/api/emparejar":
            return self.pair_app(h) if method == "POST" else self._json(h, 405, error="Usa la app de Hunter.")
        routes = self.EXTENSION_ROUTES.get(path)
        if routes is None:
            return self._json(h, 404, error="No existe esa dirección.")
        route = routes.get(method)
        if route is None:
            return self._json(h, 405, error="Usa la app de Hunter.")
        scheme, _, credential = h.headers.get("Authorization", "").partition(" ")
        device = phone.extension_device(app.phone_cfg(), credential.strip()) if scheme.lower() == "bearer" else None
        if device is None:
            return self._json(h, 401, error="Esta app ya no está emparejada con tu Mac.")
        phone.touch(device["id"], app.phone_state)
        return route(self, h, device)

    def notices(self, h, device):
        """GET /api/extensiones/aviso: whether the Mac holds an APNs key and this iPhone's address is kept."""
        self._json(h, 200, llave=apns.configured(), activo=bool(device.get("apns_token")))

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
                        "/api/extensiones/aviso": {"GET": notices},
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
            try:
                credential, extensions, _ = phone.add_app_device(APP_LABEL, app.phone_state)
            except phone.state_file.Unreadable:
                return self._json(h, 500, error="No pude leer el archivo del teléfono; no lo sobrescribí.")
        self._json(h, 200, credencial=credential, extensiones=extensions, cookie=app.device_cookie,
                   segundos=phone.DEVICE_MAX_AGE)
