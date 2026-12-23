"""phone_ui.py — how a phone gets in: the QR link, the typed code, and the device cookie that keeps it signed in.

`Views` is built and routed in app.make_handler. Every function takes the request handler `h`.
"""
try:
    import phone
    import uploads
    from ui_base import CSS, HEAD_ICONS, _e
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import phone, uploads
    from tooling.ui_base import CSS, HEAD_ICONS, _e

SESSION_FLAGS = "HttpOnly; Secure; SameSite=Strict; Path=/"


class Views:
    def __init__(self, app):
        self.app = app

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
