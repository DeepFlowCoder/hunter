"""Abrir Hunter en tu teléfono, paso a paso: the guide inside the app, modelled on `gmail_guide_ui` (docs/telefono.md is
its long form). Three steps: install Tailscale, copy the Mac's name, turn the access on. The commands are the person's
to run; the app never runs them. `Views` is built and routed in app.make_handler."""
try:
    from ui_base import _e
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling.ui_base import _e

try:
    import rutas
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import rutas

# (title, link or None, what to do), as in gmail_guide_ui.STEPS.
STEPS = (
    ("Instala Tailscale en tu Mac y tu teléfono", "https://tailscale.com/download",
     ["Instálalo en los dos y entra con la misma cuenta en ambos: así tu teléfono y tu Mac quedan en una red privada que solo ven tus dispositivos.",
      "Nada se abre a internet: la app sigue escuchando solo en tu Mac. <b>Nunca uses</b> <code>tailscale funnel</code>, que sí la abriría a todos."]),
    ("Copia el nombre de tu Mac", None,
     ["En la Terminal de tu Mac, mira primero qué está servido: <code>tailscale serve status</code>. Si ves algo que no reconoces, apágalo tú antes de seguir.",
      "Sirve solo esta app: <code>tailscale serve --bg {port}</code>, y vuelve a correr <code>tailscale serve status</code>.",
      "El nombre es la dirección que imprime, sin <code>https://</code>: tu Mac, un punto y tu red, por ejemplo "
      "<code>mac-ejemplo.colas-alfa.ts.net</code>. <b>Cópialo completo</b>: el nombre de la red solo (<code>colas-alfa.ts.net</code>) no sirve."]),
    ("Enciende el acceso", "/ajustes/telefono",
     ["En <b>Ajustes → Teléfono</b> escribe ese nombre y pulsa <b>Encender acceso desde el teléfono</b>.",
      "Pulsa <b>Emparejar teléfono</b> y apunta la cámara de tu teléfono al código. El enlace es de un solo uso y vence en cinco minutos; "
      "si falla, pide otro.",
      "Para quitarlo: <b>Apagar acceso</b>, o <b>Desvincular</b> un teléfono, en la misma pantalla."]),
)


class Views:
    def routes(self):
        return [
            rutas.Route("GET", "/telefono/guia", self.guia),
        ]

    def __init__(self, app):
        self.app = app

    def guia(self, h):
        cfg = self.app.phone_cfg()
        top = ("<p class=\"flash ok\">El acceso ya está encendido para <b>" + _e(cfg.get("host") or "") + "</b>. "
               "<a href=/ajustes/telefono>Ir a Teléfono</a></p>" if cfg.get("enabled") else "")
        steps = "".join(
            f"<li><b>{_e(title)}</b>"
            + (f" — <a href=\"{url}\"{' target=_blank rel=noopener' if url.startswith('http') else ''}>"
               f"{'abrir ↗' if url.startswith('http') else 'ir a Teléfono'}</a>" if url else "")
            + f"<ul>{''.join(f'<li>{line.format(port=self.app.port)}</li>' for line in lines)}</ul></li>" for title, url, lines in STEPS)
        body = ("<h1>Abrir Hunter en tu teléfono, paso a paso</h1>"
                "<p class=sub>Se hace una sola vez, con Tailscale: tu teléfono abre Hunter por una red privada tuya.</p>"
                f"{top}<div class=box><ol>{steps}</ol></div>"
                "<p><a href=/ajustes/telefono>← Volver a Teléfono</a></p>")
        h.page("/ajustes/telefono", "Abrir Hunter en tu teléfono", body)
