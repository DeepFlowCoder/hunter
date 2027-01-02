"""Ajustes, Claude y gastos, Laboratorio, Teléfono pairing and Apagar. `Views` is built and routed in app.make_handler."""
import os
import re
from tooling import filevault
from tooling import app_core as core
from tooling import claude_code, failures, gmail_alerts, mail_llm, phone, phone_keys, qrcode_min, providers, second_reader, grouping, vistas, actualizaciones, canal, paquete, cv_gen, cv_ui, datos_ui, datos_zip, decision_cards, decision_cards_html, negociacion_ai, voz, agente_tarjeta, agente_formulario
from tooling.version import VERSION
from tooling.cards_html import models_box_html, second_box_html
from tooling.targets_edit import read_targets
from tooling.ui_base import CSS, _e, _hidden, head_html, segmented_html


from tooling import rutas

class Views:
    def routes(self):
        return [
            rutas.Route("GET", "/ajustes", self.ajustes),
            rutas.Route("GET", "/ajustes/claude", self.claude_ajustes),
            rutas.Route("GET", "/ajustes/laboratorio", self.laboratorio),
            rutas.Route("GET", "/telefono", self.telefono),
            rutas.Route("POST", "/perfil/presupuesto", self.presupuesto_lector),
            rutas.Route("POST", "/perfil/segundo-lector", self.segundo_lector),
            rutas.Route("POST", "/perfil/modelo", self.modelo),
            rutas.Route("POST", "/perfil/clave", self.clave),
            rutas.Route("POST", "/perfil/cv", self.cv),
            rutas.Route("POST", "/ajustes/claude/plan", self.plan),
            rutas.Route("POST", "/ajustes/laboratorio/mostrar", self.laboratorio_mostrar),
            rutas.Route("POST", "/ajustes/misma-empresa", self.misma_empresa),
            rutas.Route("POST", "/ajustes/vistas", self.vistas),
            rutas.Route("POST", "/ajustes/aviso-fila", self.aviso_fila),
            rutas.Route("POST", "/ajustes/buscar-version", self.buscar_version, lock="own"),
            rutas.Route("POST", "/ajustes/canal", self.canal),
            rutas.Route("POST", "/ajustes/quitar", self.quitar, mac_only="Hunter solo se quita desde la Mac."),
            rutas.Route("POST", "/ajustes/quitar/carpeta", self.quitar_carpeta, mac_only="Solo desde la Mac."),
            rutas.Route("POST", "/apagar", self.apagar, mac_only="Hunter solo se apaga desde la Mac."),
            rutas.Route("POST", "/telefono/activar", self.telefono_activar),
            rutas.Route("POST", "/telefono/apagar", self.telefono_apagar, lock="own"),
            rutas.Route("POST", "/telefono/emparejar", self.telefono_emparejar),
            rutas.Route("POST", "/telefono/desvincular", self.telefono_desvincular, lock="own"),
        ]

    def __init__(self, app):
        self.app = app

    def ajustes(self, h, resultado=None):
        h.sess.pop("desde", None)
        n_targets = len(read_targets(self.app.targets_path)) if os.path.isfile(self.app.targets_path) else 0
        sections = [
            ("/perfil", "Lo que busco", "Tipos de puesto, habilidades, ubicación y sueldo."),
            ("/ajustes/claude", "Claude y gastos", "Quién recibe tus datos, claves y presupuesto."),
            ("/ajustes/caso-listo", "El caso, listo", "Que Hunter prepare tu CV y tu nota antes de que los pidas."),
            ("/prellenado", "Mis datos", "Lo que Hunter llena por ti en tu CV y en la página de la empresa."),
            ("/fuentes", "Fuentes y conexiones", f"{n_targets} empresas, Gmail y búsqueda diaria."),
            ("/ajustes/telefono", "Teléfono", "Tu acceso por la red privada.")]
        if second_reader.laboratory():
            sections.append(("/comparar", "Comparar con mis decisiones", "Laboratorio: la evaluación de Claude frente a lo que decidiste."))
        rows = "".join(f'<a class=row-link href={href}><b>{label}</b><span class=hint>{_e(hint)}</span></a>'
                       for href, label, hint in sections)
        days = grouping.window_days()
        same = (f'<form method=post action=/ajustes/misma-empresa>{_hidden(h.sess["csrf"])}'
                '<h3>Misma empresa</h3>'
                '<p class=hint>Si ya postulaste en una empresa, Decidir junta sus otras vacantes aparte y, antes de '
                'postular a otra, te lo recuerda y te pide confirmar. Nunca te impide postular. Cuentan las que '
                'preparas o siguen en curso, y las que enviaste en estos días (0: solo las que siguen en curso).</p>'
                f'<label>Días que cuenta una postulación enviada<input name=dias value="{days}" inputmode=numeric '
                f'aria-describedby=dias-h></label><span id=dias-h class=hint>Entre 0 y {grouping.MAX_WINDOW}; '
                f'de inicio, {grouping.DEFAULT_WINDOW}.</span><div class=row><button>Guardar</button></div></form>')
        view = (f'<form method=post action=/ajustes/vistas>{_hidden(h.sess["csrf"])}<h3>Cómo ver tu búsqueda</h3>'
                f'<fieldset><legend>Historial</legend>{segmented_html("Historial", vistas.HISTORIAL_AGRUPAR, vistas.historial_agrupar(), name="agrupar")}</fieldset>'
                f'<fieldset><legend>Al abrir Hunter</legend>{segmented_html("Al abrir Hunter", vistas.PANORAMA_ABRE, vistas.panorama_abre(), name="abre")}</fieldset>'
                '<div class=row><button>Guardar</button></div></form>')
        on = vistas.aviso_fila()
        notice = (f'<form method=post action=/ajustes/aviso-fila>{_hidden(h.sess["csrf"], estado="off" if on else "on")}'
                  '<h3>Avisos en la Mac</h3><p class=hint>Cuando Hunter termina de llenar formularios o de escribir borradores y no '
                  'estás mirando Preparando, te lo dice una vez, con cantidades y sin nombres. Al pulsarlo abre Preparando.</p>'
                  f'<button role=switch aria-checked={str(on).lower()}>Avisarme en la Mac cuando Hunter termine: '
                  f'{"sí" if on else "no"}</button></form>')
        lab = (f'<details><summary>Opciones de prueba</summary>'
               '<p>Muestra el Laboratorio en Ajustes. Esto no cambia cómo se califican las vacantes.</p>'
               f'<form method=post action=/ajustes/laboratorio/mostrar>{_hidden(h.sess["csrf"], estado="off" if second_reader.laboratory() else "on")}'
               f'<button role=switch aria-checked={str(second_reader.laboratory()).lower()}>'
               f'{"Ocultar" if second_reader.laboratory() else "Mostrar"} Laboratorio</button></form></details>')
        off = missing = ""
        if h.sess.get("via") != "phone":
            # After an import, what the .zip does not carry and each Mac sets up again, until the person closes it.
            missing = "".join(decision_cards_html.card_html(card, h.sess["csrf"], core._today(), n)
                              for n, card in enumerate(decision_cards.setup_cards({"record": datos_zip.import_record(self.app.data_root)}), 1))
            # Only on this Mac, and only after a second, explicit tap.
            off = (f"<details class=box><summary>Apagar Hunter</summary>"
                   f"<p>Se cierra en esta Mac. Para volver, sal de la ventana con Cmd+Q y abre Hunter otra vez.</p>"
                   f"<form method=post action=/apagar>{_hidden(h.sess['csrf'])}<button>Sí, apagar Hunter</button></form></details>")
            off = (f'<section class=box id=datos aria-labelledby=tus-datos><h2 id=tus-datos class=group>'
                   f'Tus datos</h2>{filevault.notice()}{datos_ui.section(h.sess["csrf"])}</section>' + off)
            off += self._quitar_box(h)
        h.page("/ajustes", "Ajustes", head_html("Ajustes", h._schedule_status()[1])
                                         + missing + f"<nav class=box aria-label=\"Secciones de Ajustes\">{rows}</nav>"
                                         f"<section class=box aria-labelledby=mas-opciones><h2 id=mas-opciones class=group>"
                                         f"Más opciones</h2>{view}{same}{notice if h.sess.get('via') != 'phone' else ''}{lab}</section>{off}"
                                         f"<p class=hint id=version>Hunter {_e(VERSION)}</p>"
                                         + self._buscar_version(h, resultado))

    def _quitar_box(self, h):
        return ('<details class=box id=quitar><summary>Quitar Hunter de esta Mac</summary>'
                '<p>Apaga la búsqueda diaria y te dice dónde quedan tus datos. <b>Nunca borra tus datos</b>: '
                'tu CV, tu banco de historias y tus vacantes siguen en su carpeta hasta que tú la tires. '
                'Después arrastras Hunter a la papelera.</p>'
                f'<form method=post action=/ajustes/quitar>{_hidden(h.sess["csrf"])}'
                '<label><input type=checkbox name=llaves value=1> También borrar mis llaves del Llavero '
                '(Gmail, Claude, DeepSeek y la app del iPhone). Te pido confirmar antes.</label>'
                '<div class=row><button>Quitar Hunter de esta Mac</button></div></form></details>')

    def quitar(self, h, form):
        csrf = _hidden(h.sess["csrf"])
        if form.get("llaves") == "1" and form.get("confirmar") != "1":
            names = "".join(f"<li>{_e(label)}</li>" for label, _, _ in paquete.key_services())
            return h.page("/ajustes", "Quitar Hunter",
                          '<h1>¿Borrar tus llaves del Llavero?</h1><p class=sub>Se borran estas llaves, si existen. '
                          'No se puede deshacer: tendrías que volver a ponerlas.</p>'
                          '<p><b>Son de tu cuenta de macOS, no solo de esta Hunter:</b> cualquier otra Hunter en esta '
                          'cuenta también las pierde.</p>'
                          f'<div class=box><ul>{names}</ul>'
                          f'<form method=post action=/ajustes/quitar>{csrf}<input type=hidden name=llaves value=1>'
                          '<input type=hidden name=confirmar value=1><div class=row>'
                          '<button class=p>Sí, quitar Hunter y borrar mis llaves</button>'
                          '<a class=btn href=/ajustes>Cancelar</a></div></form></div>')
        lines = []
        try:
            self.app.schedule.set_enabled(False)
            lines.append("Búsqueda diaria apagada.")
        except (OSError, ValueError) as e:
            lines.append(f"No pude apagar la búsqueda diaria: {e}")
        if form.get("llaves") == "1":
            deleted, absent = paquete.delete_keys()
            lines.append("Llaves borradas del Llavero: " + (", ".join(deleted) or "ninguna") + "."
                         + (f" No había: {', '.join(absent)}." if absent else ""))
        else:
            lines.append("Tus llaves siguen en el Llavero.")
        folder = paquete.data_summary()
        body = "".join(f"<li>{_e(x)}</li>" for x in lines)
        h.page("/ajustes", "Quitar Hunter",
               f'<h1>Hunter está listo para quitarse</h1><div class=box><ul>{body}</ul></div>'
               '<div class=box><h3>Tus datos siguen aquí</h3>'
               f'<p class=inf-mono id=carpeta-datos>{_e(folder)}</p>'
               '<p class=hint>Hunter no los borró ni los borrará. Si ya no los quieres, tira esa carpeta tú. '
               'Para terminar, apaga Hunter (Ajustes) y arrastra Hunter.app a la papelera.</p>'
               f'<form method=post action=/ajustes/quitar/carpeta>{csrf}<button>Mostrar la carpeta de datos</button></form></div>')

    def quitar_carpeta(self, h, form):
        if not paquete.show(paquete.data_summary()):
            h._flash("err", "No pude abrir la carpeta; está en " + paquete.data_summary())
        h._redirect("/ajustes")

    def _buscar_version(self, h, resultado):
        found = ""
        if resultado:
            link = (f' <a href="{_e(resultado["url"])}" target=_blank rel=noopener>Ver la versión y descargarla</a>'
                    if resultado.get("url") and resultado["estado"] != "error" else "")
            found = f'<p id=version-resultado role=status>{_e(resultado["texto"])}{link}</p>'
        if actualizaciones.integrado() and h.sess.get("via") == "phone":
            return ('<p class=hint>Buscar una versión nueva se hace desde la ventana de Hunter en la Mac: '
                    'abre Hunter allí y presiona «Buscar versión nueva».</p>')
        hint = ('Hunter consulta la lista de versiones solo cuando presionas el botón, y solo instala si tú lo pides '
                'en el diálogo: tus datos no se tocan.' if actualizaciones.integrado() else
                'Consulta GitHub solo cuando presionas el botón; no descarga ni instala nada.')
        return (f'<form method=post action=/ajustes/buscar-version>{_hidden(h.sess["csrf"])}'
                f'<button>Buscar versión nueva</button></form><p class=hint>{hint}</p>' + found
                + (self._canal_box(h) if actualizaciones.integrado() else ""))

    def _canal_box(self, h):
        actual = canal.leer()
        options = "".join(f'<label><input type=radio name=canal value={c}{" checked" if c == actual else ""}>'
                          f'<span>{canal.NOMBRES[c]}</span></label>' for c in canal.CANALES)
        return (f'<form class=box id=canal-versiones method=post action=/ajustes/canal>{_hidden(h.sess["csrf"])}'
                f'<fieldset><legend><b>Canal de versiones</b></legend><div class=choices>{options}</div></fieldset>'
                f'<p class=hint>{_e(canal.FRASE)}</p><div class=row><button>Guardar canal</button></div></form>')

    def canal(self, h, form):
        if not actualizaciones.integrado() or h.sess.get("via") == "phone":
            return h._plain(403, "El canal de versiones se elige desde la ventana de Hunter en la Mac.")
        try:
            canal.guardar(form.get("canal", ""))
            h._flash("ok", f"Canal de versiones: {canal.NOMBRES[canal.leer()]}.")
        except (ValueError, OSError) as e:
            h._flash("err", str(e))
        h._redirect("/ajustes")

    def buscar_version(self, h, form):
        # The dispatch runs this route without the app lock: the version lookup waits on the network,
        # so the lock is taken only around the render.
        if actualizaciones.integrado():
            # The window answers the button with its own dialog; a request that reaches the server came from
            # a browser (the phone, a bookmark) and must not look anything up on its behalf.
            resultado = {"estado": "error", "texto": "La actualización se hace desde la ventana de Hunter en la Mac: "
                         "abre Hunter y presiona «Buscar versión nueva»."}
        else:
            resultado = actualizaciones.check()
        with self.app.lock:
            self.ajustes(h, resultado)

    def claude_ajustes(self, h):
        csrf = h.sess["csrf"]
        budget = second_reader.shown_usage()  # one read of uso.jsonl for both boxes
        h.page("/ajustes/claude", "Claude y gastos", head_html("Claude y gastos", "Elige quién recibe tus datos y cuánto gastar.")
                  + models_box_html(csrf, budget)
                  + plan_html(csrf)
                  + f"<details class=box{' open' if h.q.get('evaluacion') == '1' else ''}><summary>Evaluación de vacantes y presupuesto diario</summary>" + second_box_html(csrf, budget) + "</details>"
                  + "<details class=box><summary>Generador de CV: páginas e instrucciones</summary>" + cv_ui.settings_html(csrf) + "</details>")

    def plan(self, h, form):
        """«Tu plan de Claude»: one confirmation, for the account Claude Code has now, covers every Claude-plan send."""
        try:
            if form.get("quitar"):
                with self.app.lock:
                    second_reader.set_confirmed_account("")
                h._flash("ok", "Quité la confirmación: Hunter no envía nada con tu plan de Claude hasta que confirmes otra vez.")
            elif claude_code.QUOTA_BLOCK:  # nothing is saved for a plan that stays blocked
                h._flash("err", claude_code.QUOTA_BLOCK)
            elif form.get("extra_off") != "1":
                h._flash("err", "Confirma que el uso adicional de tu cuenta de Claude está apagado.")
            elif not (account := claude_code.claude_status()["account"]):
                h._flash("err", "No pude identificar la cuenta de Claude Code con sesión; no guardé nada.")
            else:
                with self.app.lock:
                    second_reader.set_confirmed_account(account)
                h._flash("ok", "Confirmado para la cuenta que tiene sesión en Claude Code. Si cambias de cuenta, te lo pido otra vez.")
        except OSError as exc:
            h._flash("err", str(exc))
        h._redirect("/ajustes/claude")

    def misma_empresa(self, h, form):
        try:
            days = grouping.set_window_days(form.get("dias", ""))
            h._flash("ok", f"Guardado: cuentan las postulaciones enviadas en los últimos {days} días.")
        except (ValueError, OSError) as error:
            h._flash("err", str(error))
        h._redirect("/ajustes")

    def vistas(self, h, form):
        try:
            vistas.save_settings(form.get("agrupar", ""), form.get("abre"))
            h._flash("ok", "Guardado: Historial y el inicio quedan como elegiste.")
        except (ValueError, OSError) as error:
            h._flash("err", str(error))
        h._redirect("/ajustes")

    def aviso_fila(self, h, form):
        try:
            vistas.save_aviso_fila(form.get("estado") == "on")
        except OSError as error:
            h._flash("err", str(error))
        h._redirect("/ajustes")

    def laboratorio_mostrar(self, h, form):
        second_reader.set_laboratory(form.get("estado") == "on")
        h._redirect("/ajustes")

    def laboratorio(self, h):
        """The old one-box page lives inside Comparar now; this address stays for whoever saved it."""
        h._redirect("/comparar" if second_reader.laboratory() else "/ajustes")

    def telefono(self, h):
        token = self.app.live_pairing()
        cfg = self.app.phone_cfg()
        if not token or not cfg.get("host"):
            return h._plain(400, "No hay un enlace de emparejamiento vigente. "
                                    "Pídelo en Ajustes → Teléfono.")
        url = phone.pairing_url(cfg, token)
        code = self.app.live_code()
        by_code = (f"<h3>O escribe el código en la app de inicio</h3>"
                   f"<p class=sub>Safari y la app de la pantalla de inicio no comparten sesión. Abre {_e(cfg['host'])} "
                   f"en la app de inicio y escribe este código de un solo uso:</p>"
                   f"<p style=\"font-size:var(--t-xl);letter-spacing:.2em\"><b>{_e(code)}</b></p>" if code else "")
        body = (head_html("Emparejar tu teléfono", "Apunta la cámara de tu teléfono al código. El enlace es de un solo uso y vence en cinco minutos.")
                + f"<div class=box style=\"text-align:center\">{qrcode_min.svg(url, scale=5)}"
                f"<p><code>{_e(url)}</code></p>{by_code}"
                f"<p class=hint>Solo funciona con el teléfono en tu tailnet. Si no lo abre, revisa que "
                f"Tailscale esté encendido en ambos. Nadie más ve este enlace: sale de tu Mac solo por "
                f"tu red privada.</p></div>"
                f"<p><a class=btn href=/ajustes/telefono>Volver a Teléfono</a></p>")
        h.page("/ajustes/telefono", "Emparejar teléfono", body)

    def telefono_activar(self, h, form):
        try:
            phone.enable(form.get("host", ""), self.app.phone_state)
            h._flash("ok", "Acceso desde el teléfono encendido. Ahora empareja con el QR.")
        except (ValueError, OSError) as e:
            h._flash("err", str(e))
        h._redirect("/ajustes/telefono")

    def _forget_app_keys(self, h):
        """After the devices left phone.json: the Keychain keeps only the keys of those still paired. Runs outside
        the app lock (the Keychain can wait on a dialog); a failure leaves keys no device record can use."""
        try:
            self.app.phone_keys.keep_only(phone.app_device_ids(self.app.phone_cfg()))
        except phone_keys.Unavailable as e:
            failures.record(failures.route(h), e)

    def telefono_apagar(self, h, form):
        """Unlocked route: it locks only its own changes, then forgets the app's keys outside the lock."""
        with self.app.lock:
            self.app.drop_phone_sessions()
            self.app.drop_pairing()
            try:
                phone.disable(self.app.phone_state)
            except (ValueError, OSError) as e:
                h._flash("err", str(e))
                return h._redirect("/ajustes/telefono")
        self._forget_app_keys(h)
        h._flash("ok", "Acceso desde el teléfono apagado; la app vuelve a responder solo en esta Mac.")
        h._redirect("/ajustes/telefono")

    def telefono_emparejar(self, h, form):
        cfg = self.app.phone_cfg()
        if not (cfg.get("enabled") and cfg.get("host")):
            h._flash("err", "Primero enciende el acceso con el nombre de tu Mac en tu red privada.")
            return h._redirect("/ajustes/telefono")
        try:
            # A name saved before the check existed may be the network's alone: its QR would open nothing.
            phone.valid_host(cfg["host"])
        except ValueError as e:
            h._flash("err", f"{e} Para cambiarlo, pulsa Apagar acceso y enciéndelo otra vez.")
            return h._redirect("/ajustes/telefono")
        self.app.mint_pairing()
        h._redirect("/telefono")

    def telefono_desvincular(self, h, form):
        """One device when the form names it (`id`), every device otherwise."""
        device_id = form.get("id", "")
        with self.app.lock:
            self.app.drop_phone_sessions(device_id or None)
            try:
                if device_id:
                    found = phone.remove_device(device_id, self.app.phone_state)
                else:
                    phone.remove_all_devices(self.app.phone_state)
            except (ValueError, OSError) as e:
                h._flash("err", str(e))
                return h._redirect("/ajustes/telefono")
        self._forget_app_keys(h)
        if device_id and not found:
            h._flash("err", "Ese teléfono ya no estaba emparejado.")
        elif device_id:
            h._flash("ok", "Teléfono desvinculado: dejó de abrir la app. Para volver a usarlo, empareja de nuevo.")
        else:
            h._flash("ok", "Teléfonos desvinculados: sus sesiones dejaron de abrir la app. "
                           "Para volver a usarlos, empareja de nuevo.")
        h._redirect("/ajustes/telefono")

    def presupuesto_lector(self, h, form):
        try:
            if 'centavos' in form:
                cents = form['centavos'].strip()
                if not re.fullmatch(r'[0-9]+', cents):
                    raise ValueError('Escribe un número entero de centavos, de cero en adelante.')
                amount = str(int(cents) / 100)
            else:
                amount = form.get('usd')
            second_reader.set_daily_budget(amount)
            h._flash('ok', 'Presupuesto guardado. Buscar ahora leerá las vacantes que quepan hoy.')
        except (ValueError, OSError) as exc:
            h._flash('err', str(exc))
        h._redirect('/ajustes/claude')

    def modelo(self, h, form):
        provider, _, model = (form.get("opcion") or "").partition("|")
        try:
            if form.get("apagar_voz"):
                with self.app.lock:
                    voz.deactivate()
                h._flash("ok", "Hunter ya no envía nada a ninguna IA. Tu memoria sigue en tu Mac.")
                return h._redirect("/ajustes/claude")
            if form.get("apagar_agente"):
                with self.app.lock:
                    agente_tarjeta.deactivate()
                h._flash("ok", "El agente de las tarjetas quedó apagado. No se envía nada a ninguna IA con él.")
                return h._redirect("/ajustes/claude")
            if form.get("apagar_formulario"):
                with self.app.lock:
                    agente_formulario.deactivate()
                h._flash("ok", "El agente del formulario quedó apagado. La ventana llena solo con las reglas y no envía nada a ninguna IA.")
                return h._redirect("/ajustes/claude")
            if form.get("apagar_correo"):
                with self.app.lock:
                    mail_llm.deactivate()
                    gmail_alerts.clear_model_reread(self.app.gmail_state)
                h._flash("ok", "La lectura del correo con un modelo quedó apagada. Hunter lee con sus reglas y no envía nada a ninguna IA.")
                return h._redirect("/ajustes/claude")
            if form.get("apagar_negociacion"):
                with self.app.lock:
                    negociacion_ai.deactivate()
                h._flash("ok", "La redacción de la contraoferta quedó apagada. No se envía nada a ninguna IA con ella.")
                return h._redirect("/ajustes/claude")
            with self.app.lock:
                second_reader.set_selection(form.get("uso", ""), provider, model)
            blocked = (form.get("uso") == "calificacion" and provider == "claude_plan" and claude_code.QUOTA_BLOCK)
            h._flash("ok", "Modelo guardado. " + (f"Todavía no puede leer vacantes: {claude_code.QUOTA_BLOCK}" if blocked
                                                  else "El próximo uso ya va con tu elección."))
        except (ValueError, OSError) as exc:
            h._flash("err", str(exc))
        h._redirect("/ajustes/claude")

    def cv(self, h, form):
        try:
            with self.app.lock:
                text = None if form.get("restaurar") else form.get("instrucciones", "")
                second_reader.set_cv_config(form.get("paginas"), text, cv_gen.DEFAULT_INSTRUCTIONS)
            h._flash("ok", "Instrucciones de Hunter restauradas." if form.get("restaurar") else "Generador de CV guardado. "
                     "La copia anterior de tus instrucciones sigue en tu Mac.")
        except (ValueError, OSError) as exc:
            h._flash("err", str(exc))
        h._redirect("/ajustes/claude")

    def clave(self, h, form):
        provider = form.get("proveedor", "")
        try:
            if provider not in providers.PROVIDERS:
                raise ValueError("Proveedor desconocido.")
            company = providers.PROVIDERS[provider]["company"]
            if form.get("borrar"):
                providers.delete_key(provider)
                with self.app.lock:
                    second_reader.key_saved(provider, "")
                h._flash("ok", f"Clave de {company} borrada de tu Llavero.")
            else:
                providers.save_key(provider, form.get("clave", ""))
                with self.app.lock:
                    second_reader.key_saved(provider)
                h._flash("ok", f"Clave de {company} guardada en tu Llavero. Nunca queda en un archivo.")
        except (ValueError, OSError) as exc:
            h._flash("err", str(exc))
        h._redirect("/ajustes/claude")

    def segundo_lector(self, h, form):
        on = form.get("estado") == "on"
        try:
            with self.app.lock:
                second_reader.set_enabled(on)
            h._flash("ok", f"Evaluación encendida: {second_reader.credit('calificacion')} leerá las vacantes nuevas en la próxima búsqueda."
                        if on else "Evaluación apagada: solo reglas por palabras clave.")
        except OSError:
            h._flash("err", "No pude guardar el cambio; la evaluación sigue como estaba.")
        h._redirect("/ajustes/claude")

    def apagar(self, h, form):
        h._send(200, f"<!doctype html><meta charset=utf-8><title>Apagada — Hunter</title><style>{CSS}</style>"
                        f"<main><h1>Apagada</h1><p class=sub>La app se apagó. Sal de la ventana con Cmd+Q "
                        f"(o cierra esta pestaña) y abre Hunter otra vez para volver.</p></main>")
        self.app.shutdown_soon()


def plan_html(csrf):
    """Ajustes → Claude y gastos: the person's word that their Claude account has extra usage off. Claude Code cannot
    show that setting, so without it a plan send could be billed past the plan's included limit; it covers one account."""
    confirmed = second_reader.confirmed_account()
    forget = (f"<form method=post action=/ajustes/claude/plan class=row>{_hidden(csrf, quitar=1)}"
              "<button>Quitar la confirmación</button></form>" if confirmed else "")
    if claude_code.QUOTA_BLOCK:  # the program is not asked about the account while nothing can be sent
        return f"<div class=box><h3>Tu plan de Claude</h3><p>{_e(claude_code.QUOTA_BLOCK)}</p>{forget}</div>"
    status = claude_code.claude_status()
    if not (status["installed"] and status["signed_in"] and status["account"]):
        detail = status["detail"] if not status["signed_in"] else "No pude identificar la cuenta de Claude Code con sesión."
        return f"<div class=box><h3>Tu plan de Claude</h3><p>{_e(detail)}</p>{forget}</div>"
    if confirmed and confirmed == status["account"]:
        return ("<div class=box><h3>Tu plan de Claude</h3><p><b>Confirmado.</b> La cuenta con sesión en Claude Code tiene el "
                f"uso adicional apagado, según tu confirmación; los usos que elijas con tu plan pueden enviar.</p>{forget}</div>")
    again = "<p class=warn>La cuenta con sesión cambió desde tu confirmación; confírmala otra vez.</p>" if confirmed else ""
    return ("<div class=box><h3>Tu plan de Claude</h3>"
            "<p>Claude Code está instalado y con sesión. Tu suscripción incluye un límite de uso; si en tu cuenta está "
            "encendido el «uso adicional», Claude Code puede cobrarte créditos cuando ese límite se acaba, y Hunter no puede "
            "leer ese ajuste. Por eso nada sale con tu plan hasta que confirmes que lo apagaste.</p>" + again
            + f"<form method=post action=/ajustes/claude/plan>{_hidden(csrf)}"
            "<label><input type=checkbox name=extra_off value=1 required> Confirmo que el uso adicional de mi cuenta de "
            "Claude está apagado.</label><div class=row><button class=t>Confirmar</button></div></form></div>")
