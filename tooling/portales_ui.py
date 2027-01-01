"""«Mis portales» (Mis datos) and the form window's sign-in door (`/llenar/ventana/entrar`, `/llenar/ventana/portal`).

Intent (docs/prellenado.md «Mis portales»): Hunter's Mac window may type the password of a company's portal, once saved, into that
portal's own sign-in page. The value is typed only in Hunter's own form and goes from that page to the window's native message
handler, which writes it to the Keychain on `security`'s standard input; it never reaches this module, a file, a log, a
receipt, Tus datos or a model. Here Python learns the exact host, the email it belongs to, and the outcome of each use. The
page Hunter's server sends carries none of it: the window asks the door `portal` for the list and draws it, so a browser or the
phone that loads Mis datos never receives a portal, an email or a use. `entrar` hands the sign-in script (tooling/entrar_ventana.js) to the window only for the top frame of
an https page whose host is the opened role's own company site, once per page load, while the person's «Llenar en Hunter» pass lasts;
`reservar` pauses the host before the window presses anything, so a wrong or unknown outcome is never followed by a second try.
"""
import threading
from pathlib import Path
from typing import Any

from tooling import portales, prefill
from tooling.ui_base import _e

ENTRAR_JS = Path(__file__).resolve().parent / "entrar_ventana.js"
MAX_ASKED = 200
MAX_ASKS = 3
ACTIONS = {"guardada", "olvidada", "reanudada", "lista", "preparar"}

SCRIPT = """
(() => {
  const root = document.querySelector('[data-portales]');
  const bridge = window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.portales;
  if (!root || !bridge) return;
  root.hidden = false;
  const state = root.querySelector('[data-portal-estado]'), list = root.querySelector('[data-portal-lista]');
  const offered = root.querySelector('[data-portal-ofrecidos]'), uses = root.querySelector('[data-portal-usos]');
  const form = root.querySelector('[data-portal-alta]');
  const host = root.querySelector('[data-portal-host]'), account = root.querySelector('[data-portal-cuenta]');
  const secret = root.querySelector('[data-portal-clave]');
  const lister = window.webkit.messageHandlers.portalesLista;
  const DOC = crypto.randomUUID();  // answers of the window carry it back: one of an older document is dropped
  const say = (text) => { state.textContent = String(text).slice(0, 240); };
  const el = (tag, text, attrs) => { const n = document.createElement(tag); if (text) n.textContent = text; Object.assign(n, attrs || {}); return n; };
  const action = (label, run) => { const b = el('button', label, { type: 'button', className: 'btn t' }); b.addEventListener('click', run); return b; };
  const draw = (data) => {
    list.replaceChildren();
    for (const item of data.portales) {
      const li = el('li'), row = el('span', '', { className: 'row' });
      li.append(el('b', item.host, { className: 'inf-mono' }), el('span', ' · ' + item.cuenta + ' · Llavero de la Mac · guardada ' + item.guardado));
      if (item.pausado) li.append(el('mark', ' · pausado: Hunter no entra solo hasta que pulses Reanudar'));
      row.append(action('Reemplazar', () => { form.open = true; host.value = item.host; account.value = item.cuenta; secret.focus(); }),
                 action('Olvidar', () => bridge.postMessage({ accion: 'olvidar', host: item.host, doc: DOC })));
      if (item.pausado) row.append(action('Reanudar', () => bridge.postMessage({ accion: 'reanudar', host: item.host, doc: DOC })));
      li.append(' ', row);
      list.append(li);
    }
    if (!data.portales.length) list.append(el('li', 'Todavía no guardaste ningún portal.', { className: 'hint' }));
    offered.textContent = data.ofrecidos.length ? 'Portales de tus vacantes por enviar sin contraseña guardada: ' + data.ofrecidos.join(', ') + '.' : '';
    uses.replaceChildren(...data.usos.map((u) => el('li', u.host + ' · ' + u.date + ' · ' + u.texto, { className: 'hint' })));
  };
  // The list is the reply to this document's own request, so a reloaded page never receives what an older one asked for.
  const refresh = () => lister.postMessage({}).then((json) => { if (typeof json === 'string') draw(JSON.parse(json)); }, () => say('Hunter no pudo leer tu lista de portales.'));
  window.HunterPortales = Object.freeze({
    doc: DOC,
    listo: (text, doc) => { if (doc !== DOC) return; say(text); refresh(); },
    dice: (text, doc) => { if (doc === DOC) say(text); },
  });
  root.querySelector('[data-portal-guardar]').addEventListener('click', () => {
    const value = secret.value;
    secret.value = '';
    if (!host.value.trim() || !account.value.trim() || !value) { say('Escribe el portal, tu correo y la contraseña.'); return; }
    say('Guardando en tu Llavero…');
    bridge.postMessage({ accion: 'guardar', host: host.value.trim(), cuenta: account.value.trim(), valor: value, doc: DOC });
  });
  root.querySelector('[data-portal-olvidar]').addEventListener('click', () => {
    secret.value = '';
    if (!host.value.trim()) { say('Escribe el portal que Hunter debe olvidar.'); return; }
    say('Olvidando…');
    bridge.postMessage({ accion: 'olvidar', host: host.value.trim(), doc: DOC });
  });
  refresh();
})();
"""


class Withdrawn(PermissionError):
    """The checked refusal of a reservation: the saved password was forgotten, replaced, paused or added since the look."""
    withdrawn = True


class Views:
    def routes(self):
        return []  # every Mis portales action goes through the window's own message handler and the door `portal`

    def __init__(self, app, prefill_views):
        self.app, self.prefill = app, prefill_views
        self.form: Any = None  # formulario_ui.Views, set by app.make_handler: its `_preparing` is the one rule for «a role being prepared»
        self.lock = threading.Lock()
        self.asked = {}

    # ---- «Mis portales» on Mis datos ----
    def section(self, h):
        """An empty frame, hidden until Hunter's own window answers: only it has the `portales` message handler, and it
        fills the list through the door `portal`, so the page a browser or the phone loads holds no portal data."""
        return (
            '<div class=box data-portales hidden><h3>Mis portales</h3>'
            '<p class=hint>Algunas empresas piden una cuenta propia para postular (Workday, una por empresa). Guarda aquí la contraseña de cada portal una vez: '
            'Hunter la escribe solo en la página de inicio de sesión de ese mismo portal, después de tu Touch ID, y pulsa Sign In una sola vez, sin reintentar. '
            'Crear la cuenta, los términos, los códigos y los captchas los haces tú. Los portales que varias empresas comparten los haces tú. '
            'La contraseña se escribe solo en este formulario, se guarda en el Llavero de esta Mac y Hunter no la vuelve a mostrar; nunca va a un modelo, a un archivo ni a tus datos exportados.</p>'
            '<ul data-portal-lista></ul><p class=hint data-portal-ofrecidos></p>'
            '<details data-portal-alta><summary>Guardar o reemplazar la contraseña de un portal</summary>'
            '<label>Portal (su dirección exacta)<input data-portal-host maxlength=253 autocomplete=off></label>'
            '<label>Tu correo en ese portal<input data-portal-cuenta type=email maxlength=200 autocomplete=off></label>'
            '<label>Contraseña<input data-portal-clave type=password maxlength=200 autocomplete=off></label>'
            '<div class=row><button type=button class="btn t" data-portal-guardar>Guardar en el Llavero</button>'
            '<button type=button class="btn t" data-portal-olvidar>Olvidar este portal</button></div></details>'
            '<p class=hint data-portal-estado role=status></p><ul data-portal-usos></ul>'
            f'<script nonce="{_e(h.nonce)}">{SCRIPT}</script></div>')

    # ---- the window's doors (formulario_ui.Views.api holds the app lock and turns each exception into its status) ----
    def entrar(self, body):
        """paso «pedir»: the sign-in script for this page load, or PermissionError (the window stays quiet).
        paso «reservar»: the window is about to press Sign In; the host is paused first, so nothing presses twice.
        paso «resultado»: how the use ended, for the one host this load asked about; -> the one line to show."""
        row = self.form._preparing(body.get("key"))
        key, load = row["key"], str(body.get("load") or "")
        if not load or body.get("main") is not True:
            raise PermissionError("Solo el marco principal entra a un portal.")
        paso = body.get("paso")
        if paso == "resultado":
            return self._outcome(key, load, str(body.get("outcome") or ""))
        found = portales.entrance(str(body.get("url") or ""), [row])
        passes = self.app.passes
        if not found or not (passes.expires(key) is not None or passes.again(key, load)):
            raise PermissionError("Hunter no entra a esta página.")
        host, entry = found
        if paso == "reservar":
            return self._reserve(key, load, host, entry, str(body.get("cuenta") or ""), str(body.get("op") or ""))
        with self.lock:
            held = self.asked.get((key, load))
            # A page load may show a sign-in view, then its create-account view: up to MAX_ASKS looks, one at a time, and
            # none once a use of this load has ended (typed, refused or failed).
            if held and (held["closed"] or held["waiting"] or held["n"] >= MAX_ASKS):
                raise PermissionError("Hunter ya miró esta página: no lo intenta de nuevo.")
            held = {"host": host, "n": held["n"] + 1 if held else 1, "waiting": True, "closed": False,
                    "v": portales.version_of(entry), "spent": False}
            self.asked = dict(list(self.asked.items())[-MAX_ASKED:]) | {(key, load): held}
        state = portales.state_of(entry)
        ready = state == "disponible"
        return {"host": host, "estado": state, "cuenta": (entry or {}).get("cuenta", "") if ready else "",
                "script": ENTRAR_JS.read_text(encoding="utf-8")}

    def _reserve(self, key, load, host, entry, account, op):
        """The last check before a press or a generated password: the look is still this load's, the host is still saved
        and awake for the same email (or still absent, for a new password). Then the host is paused until Reanudar."""
        if op not in ("entrar", "crear"):
            raise PermissionError("Operación desconocida.")
        state = portales.state_of(entry)
        with self.lock:
            held = self.asked.get((key, load))
            if held is None or not held["waiting"] or held["host"] != host or held["spent"]:
                raise PermissionError("Esta página no está esperando un acceso.")
            # The look and the press must be about the very same saved entry: a password forgotten, replaced, paused or
            # added since the look is a different entry, and nothing is typed with it.
            if portales.version_of(entry) != held["v"] or state != ("disponible" if op == "entrar" else "ausente"):
                raise Withdrawn("Hunter ya no entra a este portal con esa cuenta.")
            if op == "entrar" and entry.get("cuenta") != account:
                raise PermissionError("Esa cuenta no es la guardada para este portal.")  # nothing changed: a neutral refusal, no withdrawal
            held["spent"] = True
            if state == "disponible":
                portales.pause(host)
        return {"ok": True}

    def _outcome(self, key, load, outcome):
        with self.lock:
            held = self.asked.get((key, load))
            if held is None or not held["waiting"] or (outcome != "nada" and outcome not in portales.OUTCOMES):
                raise PermissionError("No hay un resultado que recibir para esta página.")
            held["waiting"] = False
            held["closed"] = outcome != "nada"
            host, spent, seen = held["host"], held["spent"], held["v"]
        if outcome == "nada":
            return {"line": ""}
        portales.log_use(host, outcome)
        # A press that was reserved already paused the host; a later word never pauses again an entry that was replaced or resumed since.
        if outcome in portales.PAUSING and not spent and portales.version_of(portales.load().get(host)) == seen:
            portales.pause(host)
        return {"line": portales.OUTCOMES[outcome]}

    def portal(self, body):
        """The main window's notice that it saved, forgot or resumed a Keychain item (host, email and the word only), or its
        request for the list Mis portales shows: only the window holds the credential for this door."""
        action = str(body.get("accion") or "")
        if action not in ACTIONS:
            raise ValueError("Petición no válida.")
        if action == "lista":
            return self._listing()
        host = portales.company_host(body.get("host"))
        if action == "preparar":
            # The email a replacement takes over comes from the saved entry, never from what the page says it was.
            entry = portales.load().get(host) or {}
            return {"anterior": entry.get("cuenta", ""), "v": portales.version_of(entry) or ""}
        if action == "guardada":
            portales.remember(host, body.get("cuenta"))
        elif action == "reanudada":
            portales.pause(host, False)
        else:
            portales.forget(host)
        return {"ok": True}

    def _listing(self):
        """What Mis portales draws, read only for the roles in Preparando."""
        saved = portales.load()
        rows = [self.prefill.find_row(r["key"]) or r for r in self.prefill.rows() if r.get("status") in prefill.PREPARING]
        return {"portales": [{"host": host, "cuenta": entry.get("cuenta", ""), "guardado": entry.get("guardado", ""), "pausado": bool(entry.get("pausado"))}
                             for host, entry in sorted(saved.items())],
                "ofrecidos": [x for x in portales.offered(rows) if x not in saved],
                "usos": [{"host": u.get("host", ""), "date": u.get("date", ""), "texto": portales.OUTCOMES.get(u.get("outcome"), "")}
                         for u in portales.uses(8)]}
