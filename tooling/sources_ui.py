"""Fuentes, the daily schedule, Gmail connection and the phone screen. `Views` is built and routed in app.make_handler."""
import dataclasses
import datetime
import json
import urllib.parse
from tooling import apns, discover, gmail_alerts, linkedin_connections, mail_llm, mail_recruiters, mail_replies, phone, providers, ui_text, uploads, sources, sources_rows_ui, state_file
from tooling import app_core as core
from tooling.decision_cards_html import day_words
from tooling.app_core import OAUTH_TTL
from tooling.targets_edit import add_target, apply_filters, filters_html, read_location, read_targets, remove_target, source_filters, target_defaults, update_target
from tooling.ui_base import CSS, _e, _hidden, head_html


from tooling import rutas

# Read once at import: the spool ceiling is the product's, not a test's patch of the handler's constant.
SPOOL_CONEXIONES = uploads.MAX_UPLOAD
SPOOL_BODY = uploads.MAX_BODY
SPOOL_KEY = apns.MAX_KEY

# A Desktop-app credential has Google send its answer to «Conectar Gmail» to 127.0.0.1 and nowhere else, which on a
# phone is the phone itself: a phone is told where to connect instead of being sent to a page it cannot reach. A
# Web-application credential registered with the Mac's tailnet https address (the guide's «Desde tu teléfono») brings the
# answer back to the phone, through the Mac.
FROM_THE_MAC = ("Con tu credencial actual, Gmail se conecta desde Hunter en tu Mac: al terminar, Google regresa a tu "
                "Mac, no a tu teléfono.")

# Hunter's window names itself in its requests (`applicationNameForUserAgent`, tooling/ventana/Ventana.swift) and runs
# Google's sign-in in macOS's own sign-in window (tooling/ventana/AccesoDeGoogle.swift), which a browser tab is not: no
# page can close a tab it did not open. Google still answers at this server, which finishes the connection and then
# sends that sign-in window to WINDOW_RETURN, the address that closes it.
WINDOW_AGENT = "HunterVentana"
WINDOW_RETURN = "hunter-gmail://listo"

# A press on a connect link leaves the window's own page in place, so that page asks every two seconds, and whenever the
# person comes back to it, whether Google answered (`/gmail/estado`), and reloads once the sign-in it saw waiting is
# over: the result is a message on its session.
GMAIL_RETURN_SCRIPT = """
(function(){var links=document.querySelectorAll('a[href="/gmail/conectar"]');if(!links.length)return;
var seen=false,timer=0,until=0;
function look(){if(!timer)return;if(Date.now()>until){clearInterval(timer);timer=0;return}
fetch('/gmail/estado',{credentials:'same-origin',headers:{Accept:'application/json'}})
.then(function(r){return r.ok?r.json():null})
.then(function(d){if(!d)return;if(d.waiting)seen=true;else if(seen||d.connected){clearInterval(timer);timer=0;location.reload()}})
.catch(function(){})}
links.forEach(function(a){a.addEventListener('click',function(){until=Date.now()+%d;if(!timer)timer=setInterval(look,2000)})});
addEventListener('focus',look);document.addEventListener('visibilitychange',function(){if(!document.hidden)look()})})();
""" % (OAUTH_TTL * 1000)


def redirect_for(h, app):
    """Where Google returns this sign-in: the Mac's loopback address, or for a phone the Mac's tailnet https address
    when the credential is a Web-application one registered with it; None when the phone cannot connect."""
    if h.sess.get("via") != "phone":
        return app.redirect_uri
    return phone.address(app.phone_cfg()) if gmail_alerts.is_web(gmail_alerts.shown_state(app.gmail_state)) else None


def connect_link(h, app, label, cls="p"):
    """The button that starts Google's sign-in, or on a phone that cannot the sentence that says where it is done."""
    if redirect_for(h, app) is None:
        return (f"<span class=hint>{_e(FROM_THE_MAC)} "
                f"<a href=/gmail/guia#telefono>Así se conecta desde tu teléfono</a>.</span>")
    return f"<a class=\"btn {cls}\" href=/gmail/conectar>{_e(label)}</a>"


class Views:
    def routes(self):
        return [
            rutas.Route("GET", "/fuentes", self.fuentes),
            rutas.Route("GET", "/fuentes/nueva", self.fuentes_nueva),
            rutas.Route("GET", "/fuentes/empresa", self.fuentes_empresa),
            rutas.Route("GET", "/gmail/conectar", self.gmail_conectar),
            rutas.Route("GET", "/gmail/estado", self.gmail_estado, lock="own"),
            rutas.Route("GET", "/ajustes/telefono", self.telefono_ajustes),
            rutas.Route("POST", "/fuentes/conexiones", self.conexiones, upload=SPOOL_CONEXIONES),
            rutas.Route("POST", "/gmail/cliente/subir", self.gmail_cliente_subir, upload=SPOOL_BODY),
            rutas.Route("POST", "/fuentes/revisar", self.fuentes_revisar, lock="own"),
            rutas.Route("POST", "/fuentes/agregar", self.fuentes_agregar, lock="own"),
            rutas.Route("POST", "/fuentes/empresa", self.fuentes_empresa_guardar),
            rutas.Route("POST", "/fuentes/horario", self.fuentes_horario),
            rutas.Route("POST", "/fuentes/getonboard", self.fuentes_getonboard),
            rutas.Route("POST", "/fuentes/quitar", self.fuentes_quitar),
            rutas.Route("POST", "/gmail/cliente", self.gmail_cliente),
            rutas.Route("POST", "/gmail/etiqueta", self.gmail_etiqueta),
            rutas.Route("POST", "/gmail/desconectar", self.gmail_desconectar),
            rutas.Route("POST", "/gmail/empresas", self.gmail_empresas),
            rutas.Route("POST", "/gmail/reclutadores", self.gmail_reclutadores),
            rutas.Route("POST", "/gmail/modelo", self.gmail_modelo),
            rutas.Route("POST", "/telefono/aviso/llave", self.aviso_llave, upload=SPOOL_KEY),
            rutas.Route("POST", "/telefono/aviso/quitar", self.aviso_quitar),
            rutas.Route("POST", "/telefono/aviso/probar", self.aviso_probar, lock="own"),
        ]

    def __init__(self, app):
        self.app = app

    def fuentes(self, h, phone_only=False):
        csrf = h.sess["csrf"]
        schedule_state, schedule_label = h._schedule_status()
        schedule_box = (f"<div class=box><h3>Búsqueda diaria</h3><p>{_e(schedule_label)}</p>"
                        f"<form method=post action=/fuentes/horario>{_hidden(csrf)}"
                        f"<button role=switch aria-checked={'true' if schedule_state == 'on' else 'false'} "
                        f"name=enabled value={'0' if schedule_state == 'on' else '1'}>"
                        f"{'Apagar búsqueda diaria' if schedule_state == 'on' else 'Buscar cada mañana a las 6:30'}</button>"
                        "</form><p class=hint>Se activa solo cuando lo eliges. Usa este Mac; "
                        "si estaba dormido, busca al despertar. No envía postulaciones ni mensajes.</p></div>")
        targets = read_targets(self.app.targets_path)
        phone_cfg = self.app.phone_cfg()
        if phone_cfg.get("enabled"):
            paired_devices = phone.devices(phone_cfg)
            rows = "".join(
                f"<li class=row><span><b>{_e(d.get('label') or 'Teléfono')}</b> "
                f"<span class=hint>emparejado el {_e(ui_text.date(d.get('paired_at', '')))} · "
                f"último uso el {_e(ui_text.date(d.get('last_seen', '')))}</span></span>"
                f"{self._notice_state(d)}"
                f"<form method=post action=/telefono/desvincular>{_hidden(csrf)}"
                f"<input type=hidden name=id value=\"{_e(d.get('id', ''))}\">"
                f"<button>Desvincular</button></form></li>" for d in paired_devices)
            paired = (f"<ul class=plain>{rows}</ul>" if paired_devices
                      else "<span class=hint>Sin teléfono emparejado todavía</span>")
            unlink_all = (f"<form method=post action=/telefono/desvincular>{_hidden(csrf)}"
                          f"<button>Desvincular todos</button></form>" if paired_devices else "")
            phone_box = (f"<div class=box><h3>Desde tu teléfono</h3>"
                         f"<p>Encendido. Solo tu red privada: <b>{_e(phone_cfg.get('host') or '')}</b></p>"
                         f"{paired}"
                         f"<form method=post action=/telefono/emparejar class=row>{_hidden(csrf)}"
                         f"<button class=p>Emparejar teléfono (QR y código de un solo uso)</button></form>"
                         f"{self._apns_box(h, csrf, paired_devices)}"
                         f"<div class=row>{unlink_all}"
                         f"<form method=post action=/telefono/apagar>{_hidden(csrf)}"
                         f"<button>Apagar acceso</button></form></div>"
                         f"<p class=hint>La app sigue escuchando solo en tu Mac; Tailscale la alcanza dentro "
                         f"de tu red privada. Nada se abre a internet. Si algo falla, repasa <a href=/telefono/guia>la guía</a>. "
                         f"</p></div>")
        else:
            phone_box = (f"<div class=box><h3>Desde tu teléfono</h3>"
                         f"<p class=hint>Apagado. Tu teléfono abre la app por Tailscale: solo tus "
                         f"dispositivos la ven, y el teléfono entra con un QR o un código de un solo uso. "
                         f"Sigue <a href=/telefono/guia>la guía</a> de tres pasos: instala Tailscale, copia el nombre de tu Mac y "
                         f"enciende el acceso aquí.</p>"
                         f"<form method=post action=/telefono/activar>{_hidden(csrf)}"
                         f"<label for=telefono-host>Nombre completo de tu Mac en tu red privada</label>"
                         f"<input id=telefono-host name=host aria-describedby=telefono-host-h>"
                         f"<p class=hint id=telefono-host-h>El de tu Mac, un punto y el de tu red, por ejemplo "
                         f"mac-ejemplo.colas-alfa.ts.net; sale en tailscale serve status.</p>"
                         f"<div class=row><button class=p>Encender acceso desde el teléfono</button></div>"
                         f"</form></div>")
        if phone_only:
            return h.page("/ajustes/telefono", "Teléfono", head_html("Teléfono", "Abrir Hunter en tu teléfono, solo por tu red privada.") + phone_box,
                          script=self.NOTICES_SCRIPT if h.sess.get("via") == "phone" else "")
        entries = [t for t in targets if isinstance(t, dict)]
        states = sources.statuses(entries, discover.REPORTS_DIR, ui_text.date)
        labels = {"ok": "Leídas", "wait": "En espera", "err": "No se pudieron leer", "manual": "Solo manuales",
                  "new": "Aún no leídas"}
        grouped = {kind: [] for kind in labels}
        for t in entries:
            c = str(t.get("company", ""))
            st = states[c]
            system = sources.system_of(t)
            label = sources.LABELS[system] if system else "Página de la empresa"
            line = (f"<span class=ojo>⚠ {_e(st.text)}</span>" if st.kind == "err"
                    else f"<span class=hint>{_e(label)} · {_e(st.text)}</span>")
            grouped[st.kind].append(
                f'<a class=row-link href="/fuentes/empresa?c={_e(urllib.parse.quote(c, safe=""))}">'
                f"<b>{_e(c)}</b>{line}</a>")
        wanted = h.q.get("empresa", "").strip()
        add_box = (f"<section class=box aria-labelledby=agregar-t><h3 id=agregar-t>"
                   f"{_e('Agregar ' + wanted) if wanted else 'Agregar una empresa'}</h3>"
                   f"<form method=post action=/fuentes/revisar>{_hidden(csrf, company=wanted)}"
                   f"<label for=url>Enlace de su página de empleo</label>"
                   f"<input id=url name=url inputmode=url autocomplete=off required "
                   f"placeholder=\"https://jobs.lever.co/empresa\">"
                   f"<div class=row><button class=t>Revisar enlace</button></div></form>"
                   f"<p class=hint>Hunter reconoce Greenhouse, Lever, Ashby, Workday, Teamtailor, Eightfold, "
                   f"BambooHR y las páginas de empleo de Google, Amazon y Microsoft.</p></section>")
        groups = "".join(f"<details{' open' if kind == 'err' else ''}><summary>{labels[kind]} ({len(rows)})</summary>"
                         + "".join(rows) + "</details>" for kind, rows in grouped.items() if rows)
        targets_box = (f"<section class=\"box sources\" aria-labelledby=empresas-t><h3 id=empresas-t>Tus empresas ({len(entries)})</h3>"
                       + (groups or "<p class=hint>Aún no hay empresas. Pega arriba el enlace de la primera.</p>")
                       + "</section>")
        items = self._more_sources(csrf, entries, h)
        wanted_source = h.q.get("fuente")
        if wanted_source is not None:
            return self._source_page(h, items, wanted_source)
        more = sources_rows_ui.rows(items)
        st = self.app.search.status
        st = st if st["running"] else self.app.search.last()
        last = ("Buscando…" if st and st["running"] else
                f"Última búsqueda: {day_words(st['finished_on'], core._today())}, {st['finished']}" if st and st["finished"]
                else "Todavía no has buscado")
        h.page("/fuentes", "Fuentes", head_html("Fuentes", f"{last} · {schedule_label}", action=(
                  f"<form method=post action=/buscar class=row>{_hidden(csrf)}<button class=p>Buscar ahora</button></form>"))
                  + "<p class=hint>Buscar ahora lee Gmail, tus bolsas y vuelve a calificar.</p>"
                  + targets_box + add_box + "<h2 class=group>Más fuentes</h2>" + more + schedule_box)

    def _more_sources(self, csrf, entries, h):
        """The sources beside the companies: (id, name, line, chip, connected, body) each, in the order of the list."""
        gm = gmail_alerts.shown_state(self.app.gmail_state)
        client_form = (uploads.zone(csrf, "/gmail/cliente/subir", "Elegir el archivo de Google…",
                                    "client_secret….json, de la consola de Google. Queda en tu Llavero; después bórralo de Descargas.", ".json")
                       + f"<details><summary>¿No puedes elegir el archivo?</summary><form method=post action=/gmail/cliente>{_hidden(csrf)}"
                         f"<label for=ct>Pega aquí su contenido</label><textarea name=texto id=ct></textarea>"
                         f"<div class=row><button>Guardar credencial</button><span class=hint>Queda en tu Llavero.</span></div></form></details>")
        # A credential made in Google's Personal mode keeps its access past the 7 days of a project left in Testing.
        change = f"<details><summary>Cambiar la credencial</summary>{client_form}</details>"
        if gm.get("connected"):
            g = (f"<div class=kv><span>Estado</span><span>Conectado · {_e(gm.get('email') or '')}</span>"
                 f"<span>Última lectura</span><span>{_e(ui_text.date(gm.get('last_sync')) if gm.get('last_sync') else 'todavía no')}"
                 f"{' · ' + ui_text.n(gm.get('last_messages'), 'alerta', 'alertas') + ', ' + ui_text.n(gm.get('last_new'), 'nueva', 'nuevas') if gm.get('last_sync') else ''}"
                 f"</span></div>"
                 + (f"<p class=\"flash err\">{_e(gm['error'])}</p>" if gm.get("error") else "")
                 + f"<form method=post action=/gmail/etiqueta class=row>{_hidden(csrf)}"
                 f"<input name=label value=\"{_e(gm.get('label') or '')}\" placeholder=\"Etiqueta (opcional): "
                 f"LinkedIn/Alertas\" style=\"max-width:280px\"><button>Guardar etiqueta</button></form>"
                 + self._company_mail(csrf, mail_replies.reads_company_mail(gm))
                 + self._recruiter_mail(csrf, mail_recruiters.reads(gm))
                 + self._model_mail(csrf)
                 + f"<form method=post action=/gmail/desconectar class=row>{_hidden(csrf)}"
                 f"<button>Desconectar Gmail</button></form>" + change)
        elif gm.get("needs_reconnect"):
            g = (h._gmail_reconnect()
                 + (f"<div class=kv><span>Cuenta</span><span>{_e(gm['email'])}</span></div>" if gm.get("email") else "")
                 + f"<form method=post action=/gmail/desconectar class=row>{_hidden(csrf)}"
                 f"<button>Desconectar Gmail</button></form>" + change)
        else:
            g = ((f"<p class=\"flash err\">{_e(gm['error'])}</p>" if gm.get("error") else "")
                 + "<p>Lee tus alertas de LinkedIn, los mensajes de reclutadores que LinkedIn copia a Gmail y los correos de las empresas de tu embudo, solo lectura; de estos guarda solo el estado, nunca el texto del correo, salvo una oferta que tú decidas guardar: solo con tu sí, cifrada en este Mac.</p>"
                 + (f"<p>{connect_link(h, self.app, 'Conectar Gmail')}</p>" if gm.get("client_saved")
                    else "<p><a class=\"btn p\" href=/gmail/guia>Guía paso a paso: crea tu proyecto de Google</a></p>")
                 + (change if gm.get("client_saved") else client_form))
        gmail_state = ("Conectado" if gm.get("connected") else "Por reconectar" if gm.get("needs_reconnect") else "Sin conectar")
        gob_on = any(t.get("ats") == "getonboard" for t in entries)
        connections = linkedin_connections.load(targets_path=self.app.targets_path)
        return [
            ("gmail", "Gmail", "Lee tus alertas y el estado de tus postulaciones.", gmail_state, gm.get("connected") is True, g),
            ("getonboard", "Get on Board", "Vacantes de tecnología de tu país y remotas.", "Conectado" if gob_on else "Sin conectar", gob_on,
             ("<p>Ya está en Tus empresas.</p>" if gob_on else
              "<p>Vacantes de tecnología de tu país y remotas, leídas de su API pública y gratuita. Solo se le pide la categoría y tu país; "
              "tus puestos y tus ciudades se filtran en este Mac. Cada vacante dice que viene de Get on Board y enlaza a su publicación original.</p>"
              f"<form method=post action=/fuentes/getonboard>{_hidden(csrf)}<div class=row><button class=p>Agregar Get on Board</button></div></form>")),
            ("conexiones", "Tus conexiones de LinkedIn", "Cruza tus contactos con tus vacantes.", "Conectado" if connections.count else "Sin conectar",
             bool(connections.count),
             "<p>En LinkedIn: Configuración → Privacidad de datos → Obtener una copia de tus datos → Conexiones. "
             "Elige aquí el archivo Connections.csv que te llegue. Se lee localmente al abrir tus vacantes; no se visita LinkedIn.</p>"
             + uploads.zone(csrf, "/fuentes/conexiones", "Elegir Connections.csv…", "o arrástralo aquí.", ".csv", primary=not connections.count)
             + f"<p>{_e(connections.error) if connections.error else str(connections.count) + ' conexiones disponibles.'}</p>"
             "<p class=hint>Los nombres de empresa de arriba también se usan para cruzar contactos. "
             "Los nombres y puestos solo se muestran en esta app local.</p>"),
            ("alerta", "Pegar una alerta", "Sin Gmail: pega el correo de la alerta.", "Manual", None,
             "<p class=hint>Sin Gmail conectado: en Gmail abre la alerta → ⋮ → Mostrar original → Copiar al portapapeles, y pégalo.</p>"
             f"<form method=post action=/alerta>{_hidden(csrf)}<textarea name=texto></textarea>"
             "<div class=row><button class=p>Leer alerta</button></div></form>"),
        ]

    def _source_page(self, h, items, ident):
        item = next((i for i in items if i[0] == ident), None)
        if item is None:
            h._flash("err", "Esa fuente no existe.")
            return h._redirect("/fuentes")
        h.page("/fuentes", item[1], sources_rows_ui.page_body(item), parent=("/fuentes", "Fuentes"))

    def conexiones(self, h):
        """The official Connections.csv picked in the browser: checked, then kept where the contact map reads it."""
        def work(h):
            data = uploads.read_body(h)
            if not h.q.get("nombre", "").lower().endswith(".csv"):
                raise ValueError("Elige el archivo Connections.csv de la exportación de LinkedIn.")
            try:
                text = data.decode("utf-8-sig")
            except UnicodeDecodeError:
                raise ValueError("No pude leer Connections.csv. Revisa que sea la exportación oficial de conexiones.")
            count = len(linkedin_connections.parse_connections(text))
            state_file.write(linkedin_connections.CONNECTIONS_PATH, text)
            h._flash("ok", f"Conexiones guardadas en este Mac: {count}.")
            return sources_rows_ui.url("conexiones")
        uploads.answer(h, work)

    def _source_entry(self, h, company):
        return next((t for t in read_targets(self.app.targets_path)
                     if isinstance(t, dict) and str(t.get("company", "")) == company), None)

    def fuentes_nueva(self, h):
        state = h.sess.get("fuente")
        if not state:
            return h._redirect("/fuentes")
        csrf = h.sess["csrf"]
        retry = (f"<form method=post action=/fuentes/revisar class=box>{_hidden(csrf, company=state.get('named') or '')}"
                 f"<label for=url>Probar otro enlace</label><input id=url name=url inputmode=url autocomplete=off "
                 f"required value=\"{_e(state.get('url') or '')}\"><div class=row><button class=t>Revisar enlace</button>"
                 f"</div></form>")
        if state.get("error"):
            body = (f"<h1>No se puede leer esta página</h1><p class=sub>{_e(state['error'])}</p>"
                    f"<p><a class=\"btn p\" href=/capturar data-sheet=mandar>＋ Mandar vacante</a></p>"
                    + retry + "<p><a href=/fuentes>Volver a Fuentes</a></p>")
            return h.page("/fuentes/nueva", "Página no leída", body)
        found, pv, entry = state["found"], state["preview"], state["entry"]
        label = sources.LABELS[found["system"]]
        what = f"Es {label}." if found["system"] in discover.OWN_SITES else f"Es un portal {label}."
        where = (f"La encontró dentro de la página que pegaste. {what}" if found["via_page"] else what)
        narrow = pv["detail_limit"] == "exceeded"
        actions = "" if narrow else "<button class=p>Agregar empresa</button>"
        actions += (f'<button{" class=p" if narrow else ""} formaction=/fuentes/revisar '
                    'name=recontar value=1>Volver a contar</button>')
        if narrow:
            count = (f"<p class=big>Coinciden {pv['kept']} vacantes; Hunter puede leer como máximo {discover.GREENHOUSE_DETAIL_CAP} fichas.</p>"
                     "<p class=hint>Acota los puestos o las ciudades y vuelve a contar antes de agregar la empresa.</p>")
        elif pv["detail_limit"] == "conditional":
            count = (f"<p class=big>La empresa publica {pv['kept']} vacantes.</p>"
                     "<p class=hint>Si la descarga completa supera el límite, tendrás que acotar la lista "
                     f"a {discover.GREENHOUSE_DETAIL_CAP} fichas o menos.</p>")
        elif not pv["complete"]:
            count = ("<p class=big>La vista previa no terminó de contar las vacantes.</p>"
                     "<p class=hint>Puedes agregar la empresa. La próxima búsqueda intentará leer la lista completa.</p>")
        elif pv["kept"]:
            count = (f"<p class=big>Se leerán <b>{pv['kept']}</b> vacante{'s' if pv['kept'] != 1 else ''} "
                     f"con tus filtros</p><p class=hint>De {pv['posted']} publicada{'s' if pv['posted'] != 1 else ''} hoy.</p>"
                     "<ul>" + "".join(f"<li>{_e(t)}</li>" for t in pv["titles"]) + "</ul>")
        else:
            count = (f"<p class=big>Se leerán <b>0</b> vacantes con tus filtros</p><p class=hint>Hoy tiene "
                     f"{pv['posted']} publicada{'s' if pv['posted'] != 1 else ''}; ninguna pasa tus filtros. "
                     f"Cuando aparezca una que sí, llegará en la búsqueda diaria.</p>")
        body = (f"<h1>Revisa antes de agregar</h1><p class=sub>Hunter reconoce esta página. {_e(where)}</p>"
                f"<div class=\"box hero\">{count}</div>"
                f"<form method=post action=/fuentes/agregar class=box>{_hidden(csrf, url=state['url'])}"
                f"<label for=company>Nombre de la empresa</label>"
                f"<input id=company name=company required value=\"{_e(state['company'])}\">"
                + filters_html(entry, target_defaults(self.app.targets_path), self._home())
                + f"<div class=row>{actions}</div>"
                  "<p class=hint>Contar otra vez vuelve a leer la página con estos filtros.</p></form>"
                + "<p><a href=/fuentes>Cancelar</a></p>")
        h.page("/fuentes/nueva", "Revisar empresa", body)

    def fuentes_empresa(self, h):
        company = h.q.get("c", "")
        entry = self._source_entry(h, company)
        if entry is None:
            h._flash("err", "Esa empresa ya no está en tu lista.")
            return h._redirect("/fuentes")
        csrf = h.sess["csrf"]
        st = sources.statuses([entry], discover.REPORTS_DIR, ui_text.date)[company]
        system = sources.system_of(entry)
        label = sources.LABELS[system] if system else "Página de la empresa"
        status = (f"<p class=warn><span class=visually-hidden>⚠ </span>{_e(st.text)}</p>" if st.kind == "err" else f"<p>{_e(st.text)}</p>")
        manual = ("<p><a class=\"btn t\" href=/capturar data-sheet=mandar>＋ Mandar vacante</a></p>"
                  if st.kind == "manual" else "")
        link = sources.public_link(entry)
        body = (f"<p><a href=/fuentes>← Fuentes</a></p><h1>{_e(company)}</h1>"
                f"<p class=sub>{_e(label)}</p><div class=box>{status}{manual}"
                + (f'<p><a href="{_e(link)}" target=_blank rel=noopener>Abrir su página de empleo</a></p>' if link else "")
                + f"</div><form method=post action=/fuentes/empresa class=box>{_hidden(csrf, company=company)}"
                f"<h3>Qué traer de {_e(company)}</h3>"
                + filters_html(entry, target_defaults(self.app.targets_path), self._home())
                + "<div class=row><button class=p>Guardar filtros</button></div>"
                  "<p class=hint>Se aplican desde la próxima búsqueda.</p></form>"
                + f"<details class=box><summary>Quitar de tus fuentes</summary>"
                  f"<p class=hint>Las vacantes que ya trajo se quedan.</p>"
                  f"<form method=post action=/fuentes/quitar>{_hidden(csrf, company=company)}"
                  f"<button>Sí, quitar {_e(company)}</button></form></details>")
        h.page("/fuentes/empresa", company, body)

    def fuentes_revisar(self, h, form):
        """Detect and count without the app lock: only network, no shared files."""
        url = (form.get("url") or "").strip()
        pending = h.sess.get("fuente") or {}
        named = (form.get("company") or "").strip()
        # `named` is the person's own name for the company, which «Probar otro enlace» carries on;
        # a name guessed from a link belongs to that link and would mislabel the next one.
        state = {"url": url, "company": named, "named": named}
        try:
            if form.get("recontar") and pending.get("found") and pending.get("url") == url:
                found = sources.Found(**pending["found"])
            else:
                found = sources.detect(url, self.app.client_factory())
            own = found.entry.get("ats") == "own-site"
            entry = (apply_filters(found.entry, source_filters(form, own, self._choices(found.entry))) if form.get("recontar")
                     else dict(found.entry))
            state["company"] = named or found.company
            if named == found.company:  # «Volver a contar» sends the shown field, which starts as the guess
                state["named"] = ""
            pv = sources.preview(entry, state["company"], self.app.client_factory(), target_defaults(self.app.targets_path), self._home())
            state.update(found=dataclasses.asdict(found), entry=entry, preview=dataclasses.asdict(pv))
        except sources.Unreadable as e:
            state["error"] = str(e)
        h.sess["fuente"] = state
        h._redirect("/fuentes/nueva")

    def _home(self):
        return read_location(self.app.targets_path)

    def _choices(self, entry):
        return sources.city_choices(self._home(), entry)

    def fuentes_agregar(self, h, form):
        pending = h.sess.get("fuente") or {}
        if not pending.get("entry") or pending.get("url") != (form.get("url") or "").strip():
            h._flash("err", "Vuelve a revisar el enlace antes de agregar la empresa.")
            return h._redirect("/fuentes")
        company = (form.get("company") or "").strip()
        own = pending["entry"].get("ats") == "own-site"
        entry = {"company": company, **apply_filters(pending["entry"], source_filters(form, own, self._choices(pending["entry"])))}
        preview = pending["preview"]
        if (entry.get("ats") == "greenhouse" and preview["posted"] > discover.GREENHOUSE_DETAIL_CAP
                and any(entry.get(k) != pending["entry"].get(k) for k in ("cities", "title_include", "title_exclude"))):
            return self.fuentes_revisar(h, {**form, "recontar": "1"})
        if preview["detail_limit"] == "exceeded":
            return h._redirect("/fuentes/nueva")
        try:
            with self.app.lock:
                add_target(self.app.targets_path, entry)
        except ValueError as e:
            h._flash("err", str(e))
            return h._redirect("/fuentes/nueva")
        h.sess.pop("fuente", None)
        h._flash("ok", f"Agregada: {company}. Entra en la próxima búsqueda.")
        h._redirect("/fuentes")

    def fuentes_empresa_guardar(self, h, form):
        company = form.get("company", "")
        entry = self._source_entry(h, company)
        try:
            if entry is None:
                raise ValueError(f"{company} no está en tu lista.")
            update_target(self.app.targets_path, company,
                          source_filters(form, str(entry.get("ats") or "").lower() == "own-site", self._choices(entry)))
            h._flash("ok", f"Filtros de {company} guardados. Se aplican desde la próxima búsqueda.")
        except ValueError as e:
            h._flash("err", str(e))
        h._redirect("/fuentes/empresa?c=" + urllib.parse.quote(company, safe=""))

    def fuentes_getonboard(self, h, form):
        try:
            if not read_location(self.app.targets_path):
                raise ValueError("Elige tu país en Lo que busco → Dónde buscas antes de agregar Get on Board.")
            add_target(self.app.targets_path, {"company": "Get on Board", "ats": "getonboard"})
            h._flash("ok", "Agregada: Get on Board. Entra en la próxima búsqueda.")
        except ValueError as e:
            h._flash("err", str(e))
        h._redirect(sources_rows_ui.url("getonboard"))

    def fuentes_horario(self, h, form):
        try:
            if form.get("enabled") not in {"0", "1"}:
                raise ValueError("Elige encender o apagar la búsqueda diaria.")
            self.app.schedule.set_enabled(form["enabled"] == "1")
            h._flash("ok", "Búsqueda diaria activada: 06:30." if form["enabled"] == "1" else
                        "Búsqueda diaria apagada.")
        except (OSError, ValueError) as e:
            h._flash("err", str(e))
        h._redirect("/fuentes")

    def fuentes_quitar(self, h, form):
        try:
            with self.app.lock:
                remove_target(self.app.targets_path, form.get("company", ""))
            h._flash("ok", f"Quitada: {form.get('company')}.")
        except ValueError as e:
            h._flash("err", str(e))
        h._redirect("/fuentes")

    # Shown only inside the iPhone app, whose web view registers the `hunterAviso` handler: the permission prompt and
    # the push address belong to the app, never to a page. A browser on the phone leaves this hidden.
    APP_NOTICES_BOX = (
        "<div class=box data-aviso hidden><h3>Avisos en este iPhone</h3>"
        "<p class=hint>Entre semana, tras la búsqueda de las 6:30, Apple trae un aviso que solo dice «Hunter tiene algo para ti»; "
        "esta app le pide a tu Mac la frase del día. Si tu Mac no contesta, queda ese texto.</p>"
        "<p role=status data-aviso-estado></p>"
        "<div class=row><button class=p data-aviso-activar>Avisarme en este iPhone</button>"
        "<button data-aviso-probar>Probar aviso</button><button data-aviso-quitar>Dejar de avisarme</button></div></div>")
    NOTICES_SCRIPT = r'''
const bridge = window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.hunterAviso;
const box = document.querySelector('[data-aviso]');
if (bridge && box) {
  box.hidden = false;
  const say = box.querySelector('[data-aviso-estado]');
  const ask = async accion => {
    say.textContent = '';
    try {
      const answer = await bridge.postMessage({accion});
      say.textContent = answer.mensaje || '';
    } catch (error) { say.textContent = 'No pude hablar con la app.'; }
  };
  box.querySelector('[data-aviso-activar]').addEventListener('click', () => ask('activar'));
  box.querySelector('[data-aviso-probar]').addEventListener('click', () => ask('probar'));
  box.querySelector('[data-aviso-quitar]').addEventListener('click', () => ask('quitar'));
}
'''

    @staticmethod
    def _notice_state(device):
        return ("<span class=hint>Avisos activados</span>" if device.get("apns_token")
                else "<span class=hint>Sin avisos</span>")

    def _apns_box(self, h, csrf, paired_devices):
        """Ajustes → Teléfono → Avisos en el iPhone. On the Mac: the person's APNs key, once. On a phone: only the
        explanation; the iPhone app's own buttons live in the native bridge script of the page."""
        info = apns.state()
        keyed = apns.configured()
        if h.sess.get("via") == "phone":
            return self.APP_NOTICES_BOX
        why = apns.unavailable()
        if why:
            return (f"<div class=box><h3>Avisos en el iPhone</h3><p class=hint>{_e(why)}</p></div>")
        if keyed:
            probe = "".join(
                f"<form method=post action=/telefono/aviso/probar class=row>{_hidden(csrf, id=d.get('id', ''))}"
                f"<span>{_e(d.get('label') or 'Teléfono')}</span><button>Probar aviso</button></form>"
                for d in paired_devices if d.get("apns_token"))
            body = (f"<p>Llave lista (identificador {_e(info.get('key_id', ''))}, equipo {_e(info.get('team_id', ''))}). "
                    "Entre semana, tras la búsqueda de las 6:30, cada iPhone con los avisos activados recibe uno por Apple.</p>"
                    f"{probe or '<p class=hint>Ningún iPhone ha activado los avisos todavía: se hace desde la app, en Ajustes → Teléfono.</p>'}"
                    f"<form method=post action=/telefono/aviso/quitar class=row>{_hidden(csrf)}"
                    "<button>Quitar la llave</button></form>")
        else:
            body = ("<p class=hint>Hunter avisa al iPhone por Apple directo desde tu Mac, sin servidor de por medio. "
                    "El aviso solo dice «Hunter tiene algo para ti»; la frase del día la pide la app a tu Mac. "
                    "Necesita tu propia llave de avisos (.p8, solo de producción, para io.github.deepflowcoder.hunter). "
                    "Se guarda en el Llavero de este Mac, nunca en un archivo.</p>"
                    + uploads.zone(csrf, "/telefono/aviso/llave", "Elegir la llave .p8…", "o arrástrala aquí.", ".p8",
                                   max_bytes=apns.MAX_KEY,
                                   extra_html=("<label for=apns-id>Identificador de la llave</label>"
                                               "<input id=apns-id data-extra name=id maxlength=10 autocomplete=off>"
                                               "<label for=apns-equipo>Identificador del equipo</label>"
                                               "<input id=apns-equipo data-extra name=equipo maxlength=10 autocomplete=off>")))
        return f"<div class=box><h3>Avisos en el iPhone</h3>{body}</div>"

    def aviso_llave(self, h):
        """The .p8 picked in the browser, with its two ids as query fields: kept in the Keychain, never a file."""
        def work(h):
            if h.sess.get("via") == "phone":
                raise ValueError("La llave se sube desde tu Mac.")
            data = h.rfile.read(uploads.read_length(h, apns.MAX_KEY, too_big="Ese archivo no es una llave .p8 de Apple."))
            apns.store_key(self.app.apns_keychain, data, h.q.get("id", ""), h.q.get("equipo", ""))
            h._flash("ok", "Llave guardada en tu Llavero. Ahora activa los avisos desde la app del iPhone.")
            return "/ajustes/telefono"
        try:
            uploads.answer(h, work)
        except gmail_alerts.GmailError as exc:
            h._send(400, json.dumps({"error": str(exc)}), "application/json")

    def aviso_quitar(self, h, form):
        try:
            apns.forget_key(self.app.apns_keychain)
            h._flash("ok", "Llave quitada del Llavero. Los iPhone dejan de recibir avisos.")
        except (gmail_alerts.GmailError, OSError) as exc:
            h._flash("err", str(exc))
        h._redirect("/ajustes/telefono")

    def aviso_probar(self, h, form):
        ok, message = apns.test_notice(form.get("id", ""), phone_path=self.app.phone_state)
        h._flash("ok" if ok else "err", message)
        h._redirect("/ajustes/telefono")

    def telefono_ajustes(self, h):
        return self.fuentes(h, phone_only=True)

    def gmail_cliente(self, h, form):
        try:
            gmail_alerts.store_client(self.app.keychain, form.get("texto") or "", self.app.gmail_state)
            h._flash("ok", "Credencial guardada en tu Llavero. Ahora: Conectar Gmail.")
        except (gmail_alerts.GmailError, OSError) as e:
            h._flash("err", str(e))
        h._redirect(sources_rows_ui.url("gmail"))

    def gmail_cliente_subir(self, h):
        """The Google credential (client_secret….json) picked in the browser: stored in the Keychain, never kept as a file."""
        def work(h):
            data = uploads.read_body(h)
            try:
                text = data.decode("utf-8-sig")
            except UnicodeDecodeError:
                raise ValueError("No pude leer ese archivo. Elige el client_secret….json que descargaste de Google.")
            try:
                gmail_alerts.store_client(self.app.keychain, text, self.app.gmail_state)
            except gmail_alerts.GmailError as e:
                raise ValueError(str(e))
            h._flash("ok", "Credencial guardada en tu Llavero. Ahora: Conectar Gmail.")
            return sources_rows_ui.url("gmail")
        uploads.answer(h, work)

    def gmail_conectar(self, h):
        redirect = redirect_for(h, self.app)
        if redirect is None:
            h._flash("err", FROM_THE_MAC)
            return h._redirect(sources_rows_ui.url("gmail"))
        try:
            url, pending = gmail_alerts.begin_auth(self.app.keychain, redirect)
        except gmail_alerts.GmailError as e:
            h._flash("err", str(e))
            return h._redirect(sources_rows_ui.url("gmail"))
        in_window = WINDOW_AGENT in (h.headers.get("User-Agent") or "").split()
        self.app.oauth[pending["state"]] = (pending, datetime.datetime.now().timestamp() + OAUTH_TTL, h.sid, in_window)
        h._send(303, "", headers=[("Location", url)])

    def gmail_estado(self, h):
        """What the page that started a sign-in asks (GMAIL_RETURN_SCRIPT): whether Gmail is connected, and whether a
        sign-in this session started still waits for Google's answer."""
        now = datetime.datetime.now().timestamp()
        waiting = any(sid == h.sid and expires > now for _, expires, sid, _ in list(self.app.oauth.values()))
        connected = gmail_alerts.shown_state(self.app.gmail_state).get("connected") is True
        h._send(200, json.dumps({"connected": connected, "waiting": waiting}), "application/json; charset=utf-8")

    def gmail_callback(self, h, q):
        pending, expires, sid, in_window = self.app.oauth.pop(q["state"])
        ok = False
        if datetime.datetime.now().timestamp() > expires:
            msg = "La conexión tardó demasiado. Vuelve a intentarlo desde Fuentes."
        else:
            try:
                address = gmail_alerts.finish_auth(self.app.keychain, pending, q, http=self.app.gmail_http,
                                                   state_path=self.app.gmail_state)
                msg, ok = f"Gmail conectado ({address or 'solo lectura'}).", True
            except gmail_alerts.GmailError as e:
                msg = f"No se conectó: {e}"
            except gmail_alerts.state_file.Unreadable as e:
                msg = f"No se conectó: {e}"
        started = self.app.sessions.get(sid)
        if started is not None:  # the page that started it reloads itself and shows this (GMAIL_RETURN_SCRIPT)
            started["flash"] = ("ok" if ok else "err", msg)
        if in_window:  # the sign-in window of macOS that Hunter's window opened closes on this address
            return h._send(303, "", headers=[("Location", WINDOW_RETURN)])
        # A page, not a redirect: Google's redirect back is a cross-site navigation, so the SameSite=Strict cookie is
        # not sent here even from a signed-in browser; the click on this link is same-site and sends it. A window built
        # before it ran the sign-in itself opens Google's page in the person's browser, which has no session: there the
        # window is the way back, and no page can close a browser tab that a script of its own did not open.
        where = "la app de Hunter en tu teléfono" if started is not None and started.get("via") == "phone" else "la ventana de Hunter"
        back = (f"<p>Ya puedes cerrar esta pestaña: {where} se actualiza sola y lo muestra.</p>"
                "<p class=hint>Si usas Hunter en este navegador: "
                "<a class=\"btn t\" href=/fuentes?fuente=gmail>Volver a la app</a></p>")
        h._send(200, f"<!doctype html><meta charset=utf-8><title>Gmail — Hunter</title><style>{CSS}</style>"
                        f"<main><h1>Gmail</h1><p>{_e(msg)}</p>{back}</main>")

    @staticmethod
    def _company_mail(csrf, on):
        """The switch «Leer correos de empresas»: off, a read keeps to the alerts and the person's «Vacante» mail."""
        return (f"<form method=post action=/gmail/empresas class=row>{_hidden(csrf, estado='off' if on else 'on')}"
                f"<button role=switch aria-checked={'true' if on else 'false'}>"
                f"{'Dejar de leer correos de empresas' if on else 'Leer correos de empresas'}</button></form>"
                "<p class=hint>" + ("Lee los correos de las empresas de tu embudo y de las bolsas solo cuando hablan de "
                                    "una postulación: recibos, boletines y promociones no cuentan." if on else
                                    "Apagado: no lee correos de empresas. Al encenderlo, lee los que lleguen desde "
                                    "entonces.") + "</p>")

    def gmail_empresas(self, h, form):
        try:
            st = gmail_alerts.load_state_for_write(self.app.gmail_state)
        except gmail_alerts.state_file.Unreadable as exc:
            h._flash("err", str(exc))
            return h._redirect(sources_rows_ui.url("gmail"))
        st["company_mail"] = form.get("estado") == "on"
        gmail_alerts.save_state(st, self.app.gmail_state)
        h._flash("ok", "Hunter vuelve a leer los correos de empresas." if st["company_mail"]
                 else "Hunter ya no lee correos de empresas.")
        h._redirect(sources_rows_ui.url("gmail"))

    @staticmethod
    def _recruiter_mail(csrf, on):
        """The switch «Leer mensajes de reclutadores»: off, Gmail sync keeps to alerts and company mail."""
        return (f"<form method=post action=/gmail/reclutadores class=row>{_hidden(csrf, estado='off' if on else 'on')}"
                f"<button role=switch aria-checked={'true' if on else 'false'}>"
                f"{'Dejar de leer mensajes de reclutadores' if on else 'Leer mensajes de reclutadores'}</button></form>"
                "<p class=hint>" + ("Lee los mensajes de reclutadores que LinkedIn copia a Gmail y te pregunta si son una "
                                    "oportunidad. Solo lee el remitente, el asunto y la fecha (y, si enciendes la lectura con un modelo, el inicio del "
                                    "texto, solo para entender el mensaje); nunca abre LinkedIn ni guarda el texto del correo." if on else
                                    "Apagado: no lee los mensajes de reclutadores que LinkedIn copia a Gmail. Al encenderlo, "
                                    "lee los recientes.") + "</p>")

    def gmail_reclutadores(self, h, form):
        try:
            st = gmail_alerts.load_state_for_write(self.app.gmail_state)
        except gmail_alerts.state_file.Unreadable as exc:
            h._flash("err", str(exc))
            return h._redirect(sources_rows_ui.url("gmail"))
        st["recruiter_mail"] = form.get("estado") == "on"
        if st["recruiter_mail"]:
            st["history_id"] = ""  # read recent mail once, as after a reconnect
            st["recruiter_rules"] = mail_recruiters.VERSION
        gmail_alerts.save_state(st, self.app.gmail_state)
        h._flash("ok", "Hunter vuelve a leer los mensajes de reclutadores." if st["recruiter_mail"]
                 else "Hunter ya no lee los mensajes de reclutadores.")
        h._redirect(sources_rows_ui.url("gmail"))

    @staticmethod
    def _model_mail(csrf):
        """«Leer con un modelo»: off until the person turns it on for the provider and model named here. The form carries
        both, so turning on refuses when the choice changed since the page was drawn."""
        try:
            sel = mail_llm.selection()
        except state_file.Unreadable as exc:
            return f"<p class=\"flash err\">{_e(str(exc))}</p>"
        model = providers.model_name(sel["model"])
        cost = mail_llm.per_mail(sel["provider"], sel["model"])
        if sel["provider"] == "claude_plan":
            spend = "No cuesta por correo: gasta del límite incluido de tu plan, no de tu tope diario."
        else:
            spend = (f"Cuesta unos {ui_text.cents(cost)} por correo y cuenta en tu tope diario." if cost is not None
                     else "No tiene precio conocido, así que no lo envía.")
        data = providers.USES[mail_llm.USE]["data"]
        last = mail_llm.summary()
        said = ("<p class=hint>" + _e(f"Última lectura ({ui_text.date(last['day'])}): {last.get('model', 0)} con el modelo, "
                f"{last.get('rules', 0)} con las reglas" + (f". {last['reason']}" if last.get("reason") else ".")) + "</p>"
                ) if last.get("day") else ""
        if mail_llm.activated(sel["provider"], sel["model"]):
            return (f"<form method=post action=/gmail/modelo class=row>{_hidden(csrf, estado='off')}"
                    f"<button role=switch aria-checked=true>Dejar de leer con un modelo</button></form>"
                    f"<p class=hint>Encendido con {_e(sel['company'])}, modelo {_e(model)}: lee el asunto y el inicio de cada "
                    "correo de tu proceso y Hunter comprueba cada cita en el correo; si el modelo no está disponible, "
                    f"o no se puede comprobar, lee con sus reglas y lo dice aquí.</p>{said}")
        return (f"<form method=post action=/gmail/modelo class=row>{_hidden(csrf, estado='on', proveedor=sel['provider'], modelo=sel['model'])}"
                f"<button role=switch aria-checked=false>Leer con {_e(sel['short'])}</button></form>"
                f"<p class=hint>Apagado: Hunter lee con sus reglas. Al encenderlo enviaría a <b>{_e(sel['company'])}</b>, "
                f"al modelo {_e(model)}, solo esto: {_e(data)}. {_e(spend)} En la próxima lectura relee una vez los correos de proceso que ya tiene guardados, "
                "con ese mismo costo por correo, y después solo los nuevos. "
                "Eliges la empresa y el modelo en Ajustes → Claude y gastos; lo apagas ahí o aquí.</p>" + said)

    def gmail_modelo(self, h, form):
        try:
            sel = mail_llm.selection()
            with self.app.lock:
                if form.get("estado") == "on":
                    if (form.get("proveedor"), form.get("modelo")) != (sel["provider"], sel["model"]):
                        raise ValueError("Cambió el modelo del correo desde que abriste esta página. Revisa a quién se "
                                         "enviaría y vuelve a encenderlo.")
                    st = gmail_alerts.load_state_for_write(self.app.gmail_state)
                    st["recheck"], st[mail_replies.MODEL_REREAD] = True, True  # the first read that can use the model judges the stored process mail with it
                    gmail_alerts.save_state(st, self.app.gmail_state)  # before activating: a failed save must not leave the use on without its re-read
                    mail_llm.activate(sel["provider"], sel["model"], core._today())
                    h._flash("ok", f"Hunter leerá tus correos de proceso con {sel['short']}: en la próxima lectura, también "
                                   "los que ya tenía guardados, una vez. Lo que no pueda comprobar lo lee con sus reglas.")
                else:
                    mail_llm.deactivate()
                    gmail_alerts.clear_model_reread(self.app.gmail_state)
                    h._flash("ok", "Hunter lee el correo solo con sus reglas y no envía nada a ninguna IA.")
        except (ValueError, OSError, state_file.Unreadable) as exc:
            h._flash("err", str(exc))
        h._redirect(sources_rows_ui.url("gmail"))

    def gmail_etiqueta(self, h, form):
        try:
            st = gmail_alerts.load_state_for_write(self.app.gmail_state)
        except gmail_alerts.state_file.Unreadable as exc:
            h._flash("err", str(exc))
            return h._redirect(sources_rows_ui.url("gmail"))
        st["label"] = (form.get("label") or "").strip()
        st["history_id"] = ""  # a different label means a fresh read
        gmail_alerts.save_state(st, self.app.gmail_state)
        h._flash("ok", "Etiqueta guardada.")
        h._redirect(sources_rows_ui.url("gmail"))

    def gmail_desconectar(self, h, form):
        try:
            gmail_alerts.disconnect(self.app.keychain, self.app.gmail_state)
            h._flash("ok", "Gmail desconectado: el token se borró de tu Llavero.")
        except (gmail_alerts.GmailError, OSError) as e:
            h._flash("err", str(e))
        h._redirect(sources_rows_ui.url("gmail"))
