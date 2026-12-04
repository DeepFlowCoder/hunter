"""Ajustes, Claude y gastos, Laboratorio, Teléfono pairing and Apagar. `Views` is built and routed in app.make_handler."""
import os
import re
import urllib.parse
try:
    import phone
    import qrcode_min
    import providers
    import second_reader
    import grouping
    import actualizaciones
    from version import VERSION
    from cards_html import models_box_html, second_box_html
    from targets_edit import read_targets
    from ui_base import CSS, _e, _hidden
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import phone, qrcode_min, providers, second_reader, grouping, actualizaciones
    from tooling.version import VERSION
    from tooling.cards_html import models_box_html, second_box_html
    from tooling.targets_edit import read_targets
    from tooling.ui_base import CSS, _e, _hidden


class Views:
    def __init__(self, app):
        self.app = app

    def ajustes(self, h, resultado=None):
        n_targets = len(read_targets(self.app.targets_path)) if os.path.isfile(self.app.targets_path) else 0
        sections = [
            ("/perfil", "Lo que busco", "Tipos de puesto, habilidades, ubicación y sueldo."),
            ("/ajustes/claude", "Claude y gastos", "Quién recibe tus datos, claves y presupuesto."),
            ("/prellenado", "Mis datos", "Lo que Hunter llena por ti en tu CV y en la página de la empresa."),
            ("/fuentes", "Fuentes y conexiones", f"{n_targets} empresas · Gmail · búsqueda diaria."),
            ("/ajustes/telefono", "Teléfono", "Tu acceso por la red privada.")]
        if second_reader.laboratory():
            sections.append(("/ajustes/laboratorio", "Laboratorio", "Encaje por rol y comparación de tus decisiones."))
        rows = "".join(f'<a class=row-link href={href}><b>{label}</b><span class=hint>{_e(hint)}</span></a>'
                       for href, label, hint in sections)
        days = grouping.window_days()
        same = (f'<form class=box method=post action=/ajustes/misma-empresa>{_hidden(h.sess["csrf"])}'
                '<h2 class=group style="margin-top:0">Misma empresa</h2>'
                '<p class=hint>Si ya postulaste en una empresa, Decidir junta sus otras vacantes aparte y, antes de '
                'postular a otra, te lo recuerda y te pide confirmar. Nunca te impide postular. Cuentan las que '
                'preparas o siguen en curso, y las que enviaste en estos días (0: solo las que siguen en curso).</p>'
                f'<label>Días que cuenta una postulación enviada<input name=dias value="{days}" inputmode=numeric '
                f'aria-describedby=dias-h></label><span id=dias-h class=hint>Entre 0 y {grouping.MAX_WINDOW}; '
                f'de inicio, {grouping.DEFAULT_WINDOW}.</span><div class=row><button>Guardar</button></div></form>')
        lab = (f'<details class=box><summary>Opciones de prueba</summary>'
               '<p>Muestra el Laboratorio en Ajustes. Esto no cambia cómo se califican las vacantes.</p>'
               f'<form method=post action=/ajustes/laboratorio/mostrar>{_hidden(h.sess["csrf"], estado="off" if second_reader.laboratory() else "on")}'
               f'<button role=switch aria-checked={str(second_reader.laboratory()).lower()}>'
               f'{"Ocultar" if second_reader.laboratory() else "Mostrar"} Laboratorio</button></form></details>')
        off = ""
        if h.sess.get("via") != "phone":
            # Only on this Mac, and only after a second, explicit tap.
            off = (f"<details class=box><summary>Apagar Hunter</summary>"
                   f"<p>Se cierra en esta Mac. Para volver, sal de la ventana con Cmd+Q y abre Hunter otra vez.</p>"
                   f"<form method=post action=/apagar>{_hidden(h.sess['csrf'])}<button>Sí, apagar Hunter</button></form></details>")
        h.page("/ajustes", "Ajustes", f"<h1>Ajustes</h1><p class=sub>{_e(h._schedule_status()[1])}</p>"
                                         f"<div class=box>{rows}</div>{same}{lab}{off}"
                                         f"<p class=hint id=version>Hunter {_e(VERSION)}</p>"
                                         + self._buscar_version(h, resultado))

    def _buscar_version(self, h, resultado):
        found = ""
        if resultado:
            link = (f' <a href="{_e(resultado["url"])}" target=_blank rel=noopener>Ver la versión y descargarla</a>'
                    if resultado.get("url") and resultado["estado"] != "error" else "")
            found = f'<p id=version-resultado role=status>{_e(resultado["texto"])}{link}</p>'
        return (f'<form method=post action=/ajustes/buscar-version>{_hidden(h.sess["csrf"])}'
                '<button>Buscar versión nueva</button></form>'
                '<p class=hint>Consulta GitHub solo cuando presionas el botón; no descarga ni instala nada.</p>' + found)

    def buscar_version(self, h, form):
        self.ajustes(h, actualizaciones.check())

    def claude_ajustes(self, h):
        h.page("/ajustes/claude", "Claude y gastos", '<h1>Claude y gastos</h1><p class=sub>Elige quién recibe tus datos y cuánto gastar.</p>'
                  + second_box_html(h.sess["csrf"]) + models_box_html(h.sess["csrf"]))

    def misma_empresa(self, h, form):
        try:
            days = grouping.set_window_days(form.get("dias", ""))
            h._flash("ok", f"Guardado: cuentan las postulaciones enviadas en los últimos {days} días.")
        except (ValueError, OSError) as error:
            h._flash("err", str(error))
        h._redirect("/ajustes")

    def laboratorio_mostrar(self, h, form):
        second_reader.set_laboratory(form.get("estado") == "on")
        h._redirect("/ajustes")

    def laboratorio(self, h):
        if not second_reader.laboratory():
            return h._redirect("/ajustes")
        body = ('<h1>Laboratorio</h1><p class=sub>Pruebas que tú decides activar. Mostrar esta sección no cambia la calificación.</p>'
                '<div class=box><h3>Encaje por rol</h3><p>El interruptor, tus listas y «Revisar vacantes» están en '
                '<a href=/perfil>Lo que busco</a>.</p>'
                '<p><a href=/comparar>Comparar con mis decisiones</a> antes de cambiar el sistema.</p></div>')
        h.page("/ajustes/laboratorio", "Laboratorio", body)

    def telefono(self, h):
        token = self.app.live_pairing()
        cfg = self.app.phone_cfg()
        if not token:
            return h._plain(400, "No hay un enlace de emparejamiento vigente. "
                                    "Pídelo desde Fuentes → Desde tu teléfono.")
        url = phone.pairing_url(cfg, token)
        body = (f"<h1>Emparejar tu teléfono</h1><p class=sub>Apunta la cámara de tu teléfono al código. "
                f"El enlace es de <b>un solo uso</b> y vence en cinco minutos.</p>"
                f"<div class=box style=\"text-align:center\">{qrcode_min.svg(url, scale=5)}"
                f"<p><code>{_e(url)}</code></p>"
                f"<p class=hint>Solo funciona con el teléfono en tu tailnet. Si no lo abre, revisa que "
                f"Tailscale esté encendido en ambos. Nadie más ve este enlace: sale de tu Mac solo por "
                f"tu red privada.</p></div>"
                f"<p><a class=btn href=/fuentes>Volver a Fuentes</a></p>")
        h.page("/fuentes", "Emparejar teléfono", body)

    def telefono_activar(self, h, form):
        try:
            phone.enable(form.get("host", ""), self.app.phone_state)
            h._flash("ok", "Acceso desde el teléfono encendido. Ahora empareja con el QR.")
        except ValueError as e:
            h._flash("err", str(e))
        h._redirect("/ajustes/telefono")

    def telefono_apagar(self, h, form):
        phone.disable(self.app.phone_state)
        self.app.drop_phone_sessions()
        self.app.pairing = None
        h._flash("ok", "Acceso desde el teléfono apagado; la app vuelve a responder solo en esta Mac.")
        h._redirect("/ajustes/telefono")

    def telefono_emparejar(self, h, form):
        cfg = self.app.phone_cfg()
        if not (cfg.get("enabled") and cfg.get("host")):
            h._flash("err", "Primero enciende el acceso con el nombre de tu Mac en tu red privada.")
            return h._redirect("/ajustes/telefono")
        self.app.mint_pairing()
        h._redirect("/telefono")

    def telefono_desvincular(self, h, form):
        self.app.drop_phone_sessions()
        st = phone.load(self.app.phone_state)
        st.pop("paired_at", None)
        phone.save(st, self.app.phone_state)
        h._flash("ok", "Teléfono desvinculado: sus sesiones dejaron de abrir la app. "
                          "Para volver a usarlo, empareja de nuevo.")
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
            with self.app.lock:
                second_reader.set_selection(form.get("uso", ""), provider, model)
            h._flash("ok", "Modelo guardado. El próximo uso ya va con tu elección.")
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
        except ValueError as exc:
            h._flash("err", str(exc))
        h._redirect("/ajustes/claude")

    def segundo_lector(self, h, form):
        on = form.get("estado") == "on"
        try:
            with self.app.lock:
                second_reader.set_enabled(on)
            h._flash("ok", "Segundo lector encendido: Claude leerá las vacantes nuevas en la próxima búsqueda."
                        if on else "Segundo lector apagado: solo reglas, como antes.")
        except OSError:
            h._flash("err", "No pude guardar el cambio; el segundo lector sigue como estaba.")
        h._redirect("/ajustes/claude")

    def apagar(self, h, form):
        if h.sess.get("via") == "phone":
            return h._plain(403, "Hunter solo se apaga desde la Mac.")
        h._send(200, f"<!doctype html><meta charset=utf-8><title>Apagada — Hunter</title><style>{CSS}</style>"
                        f"<main><h1>Apagada</h1><p class=sub>La app se apagó. Sal de la ventana con Cmd+Q "
                        f"(o cierra esta pestaña) y abre Hunter otra vez para volver.</p></main>")
        self.app.shutdown_soon()
