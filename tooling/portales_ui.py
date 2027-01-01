"""«Mis portales» (Mis datos) and the form window's sign-in door (`/llenar/ventana/entrar`, `/llenar/ventana/portal`).

Intent (docs/prellenado.md «Mis portales»): Hunter's Mac window may type the password of a company's portal, once saved, into that
portal's own sign-in page. The value is typed only in Hunter's own form and goes from that page to the window's native message
handler, which writes it to the Keychain on `security`'s standard input; it never reaches this module, a file, a log, a
receipt, Tus datos or a model. Here Python learns the exact host, how the password is kept, the email it belongs to, and
the outcome of each use. `entrar` hands the sign-in script (tooling/entrar_ventana.js) to the window only for the top frame of
an https page whose host is the opened role's own, once per page load, while the person's «Llenar en Hunter» pass lasts.
"""
import threading
from typing import Any
from pathlib import Path

from tooling import portales, rutas
from tooling import bank_ui
from tooling.ui_base import _e

ENTRAR_JS = Path(__file__).resolve().parent / "entrar_ventana.js"
MAX_ASKED = 200
MAX_ASKS = 3
ACTIONS = {"guardada", "olvidada"}

SCRIPT = """
(() => {
  const root = document.querySelector('[data-portales]');
  const bridge = window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.portales;
  if (!root || !bridge) return;
  root.hidden = false;
  const state = root.querySelector('[data-portal-estado]');
  const say = (text) => { state.textContent = text; };
  window.HunterPortales = Object.freeze({
    listo: (text) => { say(String(text).slice(0, 200)); setTimeout(() => location.reload(), 900); },
  });
  const host = root.querySelector('[data-portal-host]'), account = root.querySelector('[data-portal-cuenta]');
  const secret = root.querySelector('[data-portal-clave]');
  root.querySelector('[data-portal-guardar]').addEventListener('click', () => {
    const value = secret.value;
    secret.value = '';
    if (!host.value.trim() || !account.value.trim() || !value) { say('Escribe el portal, tu correo y la contraseña.'); return; }
    say('Guardando en tu Llavero…');
    bridge.postMessage({ accion: 'guardar', host: host.value.trim(), cuenta: account.value.trim(), valor: value });
  });
  root.querySelectorAll('[data-portal-olvidar]').forEach((button) => button.addEventListener('click', () => {
    bridge.postMessage({ accion: 'olvidar', host: button.dataset.portalOlvidar });
  }));
  root.querySelectorAll('[data-portal-reemplazar]').forEach((button) => button.addEventListener('click', () => {
    host.value = button.dataset.portalReemplazar; secret.focus();
  }));
})();
"""


def _line(host, entry):
    way = "1Password" if entry.get("metodo") == "1password" else "Llavero de la Mac"
    paused = ' · <mark>pausado tras un error</mark>' if entry.get("pausado") else ""
    return f"<b class=inf-mono>{_e(host)}</b> · {_e(entry.get('cuenta', ''))} · {way} · guardada {_e(entry.get('guardado', ''))}{paused}"


class Views:
    def routes(self):
        mac = "Mis portales es solo de la Mac."
        return [
            rutas.Route("POST", "/prellenado/portales/referencia", self.reference, mac_only=mac),
            rutas.Route("POST", "/prellenado/portales/olvidar", self.forget_reference, mac_only=mac),
            rutas.Route("POST", "/prellenado/portales/reanudar", self.resume, mac_only=mac),
        ]

    def __init__(self, app, prefill_views):
        self.app, self.prefill = app, prefill_views
        self.form: Any = None  # formulario_ui.Views, set by app.make_handler: its `_preparing` is the one rule for «a role being prepared»
        self.lock = threading.Lock()
        self.asked = {}  

    # ---- «Mis portales» on Mis datos ----
    def section(self, h):
        """Hidden until Hunter's own window answers: only it has the `portales` message handler, so a browser or the phone never shows it."""
        try:
            saved = portales.load()
            offered = portales.offered(self.prefill._enriched())
            uses = portales.uses(8)
        except (OSError, ValueError):
            return ""
        rows = []
        for host, entry in sorted(saved.items()):
            buttons = []
            if entry.get("metodo") == "llavero":
                buttons = [f'<button type=button class="btn t" data-portal-reemplazar="{_e(host)}">Reemplazar</button>',
                           f'<button type=button class="btn t" data-portal-olvidar="{_e(host)}">Olvidar</button>']
            else:
                buttons = [f'<form method=post action=/prellenado/portales/olvidar class=row>{bank_ui.hidden(h, host=host)}'
                           '<button class="btn t">Olvidar</button></form>']
            if entry.get("pausado"):
                buttons.append(f'<form method=post action=/prellenado/portales/reanudar class=row>{bank_ui.hidden(h, host=host)}'
                               '<button class="btn t">Reanudar</button></form>')
            rows.append(f"<li>{_line(host, entry)} <span class=row>{''.join(buttons)}</span></li>")
        ask = [x for x in offered if x not in saved]
        options = "".join(f'<option value="{_e(x)}">' for x in offered)
        log = "".join(f"<li class=hint><span class=inf-mono>{_e(u.get('host', ''))}</span> · {_e(u.get('date', ''))} · "
                      f"{_e(portales.OUTCOMES.get(u.get('outcome'), ''))}</li>" for u in uses)
        return (
            '<div class=box data-portales hidden><h3>Mis portales</h3>'
            '<p class=hint>Algunas empresas piden una cuenta propia para postular (Workday, una por empresa). Guarda aquí la contraseña de cada portal una vez: '
            'Hunter la escribe solo en la página de inicio de sesión de ese mismo portal, después de tu Touch ID, y pulsa Sign In una sola vez, sin reintentar. '
            'Crear la cuenta, los términos, los códigos y los captchas los haces tú. '
            'La contraseña se escribe solo en este formulario, se guarda en el Llavero de esta Mac y Hunter no la vuelve a mostrar; nunca va a un modelo, a un archivo ni a tus datos exportados.</p>'
            + (f'<ul>{"".join(rows)}</ul>' if rows else '<p class=hint>Todavía no guardaste ningún portal.</p>')
            + (f'<p class=hint>Portales de tus vacantes por enviar sin contraseña guardada: {", ".join(_e(x) for x in ask)}.</p>' if ask else "")
            + f'<datalist id=portales-lista>{options}</datalist>'
            '<h4>Guardar o reemplazar la contraseña de un portal</h4>'
            '<div class=two><div><label>Portal (su dirección exacta)<input data-portal-host list=portales-lista maxlength=253 autocomplete=off></label>'
            '<label>Tu correo en ese portal<input data-portal-cuenta type=email maxlength=200 autocomplete=off></label>'
            '<label>Contraseña<input data-portal-clave type=password maxlength=200 autocomplete=off></label>'
            '<div class=row><button type=button class="btn p" data-portal-guardar>Guardar en el Llavero</button></div>'
            '<p class=hint data-portal-estado role=status></p></div>'
            '<div><p class=hint>¿Prefieres 1Password? Guarda solo la referencia del elemento (op://bóveda/elemento/campo); Hunter lee el valor con tu 1Password al entrar y no guarda copia.</p>'
            f'<form method=post action=/prellenado/portales/referencia>{bank_ui.hidden(h)}'
            '<label>Portal<input name=host maxlength=253 autocomplete=off></label>'
            '<label>Tu correo en ese portal<input name=cuenta type=email maxlength=200 autocomplete=off></label>'
            '<label>Referencia<input name=ref maxlength=250 autocomplete=off placeholder="op://Personal/Workday/password"></label>'
            '<div class=row><button class="btn t">Guardar la referencia</button></div></form></div></div>'
            + (f'<h4>Usos recientes</h4><ul>{log}</ul>' if log else "")
            + f'<script nonce="{_e(h.nonce)}">{SCRIPT}</script></div>')

    # ---- the routes of the page ----
    def _back(self, h, kind, text):
        h._flash(kind, text)
        h._redirect("/prellenado")

    def reference(self, h, form):
        try:
            portales.remember(portales.host_of(form.get("host")), "1password", form.get("cuenta"), form.get("ref"))
        except (ValueError, OSError) as exc:
            return self._back(h, "err", str(exc))
        self._back(h, "ok", "Guardé la referencia de 1Password. Hunter no guarda la contraseña: la lee con tu 1Password al entrar.")

    def forget_reference(self, h, form):
        try:
            host = portales.host_of(form.get("host"))
            entry = portales.saved(host)
            if entry and entry.get("metodo") != "1password":
                raise ValueError("La contraseña de este portal está en el Llavero: olvídala desde la ventana de Hunter.")
            portales.forget(host)
        except (ValueError, OSError) as exc:
            return self._back(h, "err", str(exc))
        self._back(h, "ok", "Olvidé ese portal.")

    def resume(self, h, form):
        try:
            portales.pause(portales.host_of(form.get("host")), False)
        except (ValueError, OSError) as exc:
            return self._back(h, "err", str(exc))
        self._back(h, "ok", "Hunter volverá a entrar ahí la próxima vez que abras el formulario.")

    # ---- the window's doors (formulario_ui.Views.api holds the app lock and turns each exception into its status) ----
    def entrar(self, body):
        """paso «pedir»: the sign-in script for this page load, or PermissionError (the window stays quiet).
        paso «resultado»: how the use ended, for the one host this load asked about; -> the one line to show."""
        row = self.form._preparing(body.get("key"))
        key, load = row["key"], str(body.get("load") or "")
        if not load or body.get("main") is not True:
            raise PermissionError("Solo el marco principal entra a un portal.")
        if body.get("paso") == "resultado":
            return self._outcome(key, load, str(body.get("outcome") or ""))
        found = portales.entrance(str(body.get("url") or ""), [row])
        passes = self.app.passes
        if not found or not (passes.expires(key) is not None or passes.again(key, load)):
            raise PermissionError("Hunter no entra a esta página.")
        host, entry = found
        with self.lock:
            held = self.asked.get((key, load))
            # A page load may show a sign-in view, then its create-account view: up to MAX_ASKS looks, one at a time, and
            # none once a use of this load has ended (typed, refused or failed).
            if held and (held["closed"] or held["waiting"] or held["n"] >= MAX_ASKS):
                raise PermissionError("Hunter ya miró esta página: no lo intenta de nuevo.")
            held = {"host": host, "n": held["n"] + 1 if held else 1, "waiting": True, "closed": False}
            self.asked = dict(list(self.asked.items())[-MAX_ASKED:]) | {(key, load): held}
        entry = entry or {}
        ready = bool(entry) and not entry.get("pausado")
        return {"host": host, "guardada": ready, "metodo": entry.get("metodo", "") if ready else "",
                "cuenta": entry.get("cuenta", "") if ready else "", "ref": entry.get("ref", "") if ready else "",
                "script": ENTRAR_JS.read_text(encoding="utf-8")}

    def _outcome(self, key, load, outcome):
        with self.lock:
            held = self.asked.get((key, load))
            if held is None or not held["waiting"] or (outcome != "nada" and outcome not in portales.OUTCOMES):
                raise PermissionError("No hay un resultado que recibir para esta página.")
            held["waiting"] = False
            held["closed"] = outcome != "nada"
            host = held["host"]
        if outcome == "nada":
            return {"line": ""}
        portales.log_use(host, outcome)
        if outcome in portales.PAUSING:
            portales.pause(host)
        return {"line": portales.OUTCOMES[outcome]}

    def portal(self, body):
        """The main window's notice that it saved or forgot a Keychain item: host, email and the word only."""
        action = str(body.get("accion") or "")
        if action not in ACTIONS:
            raise ValueError("Petición no válida.")
        host = portales.host_of(body.get("host"))
        if action == "guardada":
            portales.remember(host, "llavero", body.get("cuenta"))
        else:
            portales.forget(host)
        return {"ok": True}

