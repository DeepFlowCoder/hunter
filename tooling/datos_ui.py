"""Tus datos: «Exportar mis datos» and «Importar una carpeta o un .zip» (Ajustes, Bienvenida and the home's
«Empecemos» card, only on this Mac).

`Views` is built and routed in app.make_handler. The package itself is `datos_zip`; this module is the screens and the
one staged import the app holds at a time (a private folder that Cancelar, a new pick or Importar removes).
"""
import datetime
import os
import shutil
import tempfile
try:
    import app_core as core
    import datos_zip
    import pipeline_db
    import uploads
    from ui_base import _e, _hidden
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import app_core as core, datos_zip, pipeline_db, uploads
    from tooling.ui_base import _e, _hidden

try:
    import rutas
    import uploads
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import rutas, uploads

# Read once at import: the spool ceiling is the product's, not a test's patch of the handler's constant.
SPOOL_ZIP = datos_zip.MAX_BYTES
SPOOL_BODY = uploads.MAX_BODY


BASE = "/ajustes/importar"


def section(csrf):
    """The two actions of Ajustes → Tus datos."""
    return (f'<form method=post action=/ajustes/exportar data-download>{_hidden(csrf)}<h3>Exportar mis datos</h3>'
            '<p class=hint>Un .zip con tus vacantes, perfiles, documentos, historias y grabaciones, y una lista con la huella '
            'de cada archivo. El .zip no va cifrado: quien lo tenga puede leerlo, así que guárdalo donde solo tú llegues. No lleva llaves: Gmail y tu llave de IA se vuelven a poner en la Mac nueva.</p>'
            '<div class=row><button>Exportar mis datos</button></div></form>'
            f'<div><h3>Importar una carpeta o un .zip</h3>{section_import(csrf)}</div>')


def section_import(csrf):
    """The two pickers; Bienvenida («¿Ya usabas Hunter?») and the home's «Empecemos» card (in its fold «¿Ya usabas Hunter? Trae tus datos») reuse them."""
    return (f'{uploads.zone(csrf, BASE + "/zip", "Elegir un .zip…", "o arrástralo aquí. Hasta 2 GB.", ".zip", max_bytes=datos_zip.MAX_BYTES)}'
            f'{uploads.carpeta_zone(csrf, BASE, "Elegir una carpeta…", "Un .zip de Hunter, la carpeta de datos de otra Hunter o la carpeta del proyecto. Nada cambia hasta que confirmes.")}')


class Views:
    def routes(self):
        return [
            rutas.Route("GET", "/ajustes/importar/vista", self.vista),
            rutas.Route("POST", "/ajustes/exportar", self.exportar, lock="own", mac_only="Tus datos se exportan e importan solo desde la Mac."),
            rutas.Route("POST", "/ajustes/importar/confirmar", self.confirmar, mac_only="Tus datos se exportan e importan solo desde la Mac."),
            rutas.Route("POST", "/ajustes/importar/cancelar", self.cancelar, mac_only="Tus datos se exportan e importan solo desde la Mac."),
            rutas.Route("POST", "/ajustes/importar/zip", self.subir_zip, upload=SPOOL_ZIP),
            rutas.Route("POST", "/ajustes/importar/empezar", self.empezar, upload=SPOOL_BODY, upload_empty=True),
            rutas.Route("POST", "/ajustes/importar/archivo", self.archivo, upload=SPOOL_ZIP, upload_empty=True),
            rutas.Route("POST", "/ajustes/importar/listo", self.listo, upload=SPOOL_BODY, upload_empty=True),
        ]

    def __init__(self, app):
        self.app = app
        self.staged = None  # (Stage, Paquete or None, "zip" | "carpeta")

    # ---- guards ----
    def _mac(self, h):
        if h.sess.get("via") == "phone":
            h._plain(403, "Tus datos se exportan e importan solo desde la Mac.")
            return False
        return True

    def _need_mac(self, h):
        if h.sess.get("via") == "phone":
            raise ValueError("Tus datos se importan solo desde la Mac.")

    def _drop(self):
        if self.staged:
            self.staged[0].discard()
        self.staged = None

    def _flow(self, h, title, body):
        if h.sess.get("desde") == "bienvenida":
            return h.focus(title, "", body)
        return h.page("/ajustes", title, body)

    @staticmethod
    def _return(h, cancelled=False):
        """Where a cancelled or refused import goes back to: the card that offered it, else Ajustes (Bienvenida only on Cancelar)."""
        desde = h.sess.get("desde")
        if desde == "conversacion":
            return "/"
        return "/bienvenida" if cancelled and desde == "bienvenida" else "/ajustes"

    # ---- export ----
    def exportar(self, h, form):
        """Runs outside the app lock (its route is declared lock="own"): it takes the lock only to measure the data, warn and copy
        it, so other screens answer while the .zip is built and while a paused save panel holds the download."""
        with self.app.lock:
            size = sum(os.path.getsize(os.path.join(self.app.data_root, r)) for r in datos_zip.exportable(self.app.data_root))
            if size > datos_zip.MAX_BYTES and form.get("seguir") != "1":
                # The person's data leaves either way; the warning is that Hunter cannot import a .zip over its 2 GB limit.
                csrf = h.sess["csrf"]
                gb = size / 1024 ** 3
                return h.page("/ajustes", "Exportar mis datos", (
                    f"<h1>Tus datos pesan {gb:.1f} GB</h1><div class=box><p>Hunter importa hasta 2 GB, así que este .zip no podría "
                    "traerse de vuelta. Sigue sirviendo como copia tuya; para poder importarlo, borra antes las grabaciones que ya no uses.</p>"
                    f"<div class=row><form method=post action=/ajustes/exportar data-download>{_hidden(csrf)}<input type=hidden name=seguir value=1>"
                    "<button class=p>Exportar de todos modos</button></form><a class=btn href=/ajustes#datos>Cancelar</a></div></div>"))
        folder = tempfile.mkdtemp(prefix="hunter-export-")
        try:
            out = os.path.join(folder, "datos.zip")
            datos_zip.export(self.app.data_root, out, db=pipeline_db.DB, lock=self.app.lock)
            name = datos_zip.export_name(datetime.date.today())
            with open(out, "rb") as f:  # streamed: a package can be gigabytes
                h._send(200, f, "application/zip", [("Content-Disposition", f'attachment; filename="{name}"')])
        finally:
            shutil.rmtree(folder, ignore_errors=True)

    # ---- staging (the upload routes: CSRF header, JSON answers) ----
    def _begin(self, kind):
        self._drop()
        stage = datos_zip.Stage(tempfile.gettempdir())
        self.staged = (stage, None, kind)
        return stage

    def subir_zip(self, h):
        def work(h):
            self._need_mac(h)
            self._drop()
            scratch = tempfile.mkdtemp(prefix="hunter-zip-")
            holder = datos_zip.Stage(tempfile.gettempdir())
            try:
                path = os.path.join(scratch, "datos.zip")
                with open(path, "wb") as f:
                    for block in uploads.body_chunks(h, datos_zip.MAX_BYTES, "Ese .zip"):
                        f.write(block)
                datos_zip.stage_zip(path, holder)
                self.staged = (holder, datos_zip.inspect(holder), "zip")
            except BaseException:
                holder.discard()
                raise
            finally:
                shutil.rmtree(scratch, ignore_errors=True)
            return BASE + "/vista"
        uploads.answer(h, work)

    def empezar(self, h):
        def work(h):
            self._need_mac(h)
            self._begin("carpeta")
            return BASE
        uploads.answer(h, work)

    def archivo(self, h):
        def work(h):
            self._need_mac(h)
            if not self.staged or self.staged[2] != "carpeta" or self.staged[1] is not None:
                raise ValueError("Empieza de nuevo: elige la carpeta otra vez.")
            try:
                mtime = int(h.q.get("m") or 0) or None
            except ValueError:
                mtime = None
            chunks = uploads.body_chunks(h, datos_zip.MAX_BYTES, "Ese archivo", allow_empty=True)
            try:
                if not self.staged[0].offer(h.q.get("ruta", ""), chunks, mtime):
                    for _ in chunks:  # a file the package never keeps: read and dropped, so the connection stays clean
                        pass
            except BaseException:
                self._drop()
                raise
            return BASE
        uploads.answer(h, work)

    def listo(self, h):
        def work(h):
            self._need_mac(h)
            if not self.staged or self.staged[2] != "carpeta":
                raise ValueError("Empieza de nuevo: elige la carpeta otra vez.")
            stage = self.staged[0]
            try:
                pkg = datos_zip.inspect(stage)
            except BaseException:
                self._drop()
                raise
            self.staged = (stage, pkg, "carpeta")
            return BASE + "/vista"
        uploads.answer(h, work)

    # ---- preview, confirmation, result ----
    def vista(self, h):
        if not self._mac(h):
            return
        if not self.staged or not self.staged[1]:
            h._flash("err", "No hay nada por importar. Elige un .zip o una carpeta.")
            return h._redirect("/ajustes#datos")
        r = self.staged[1].resumen
        have = bool(datos_zip.exportable(self.app.data_root))
        rows = "".join(f"<li><b>{n}</b> {_e(label)}</li>" for n, label in (
            (r["vacantes"], "vacantes"), (r["perfiles"], "perfiles"), (r["documentos"], "documentos"),
            (r["historias"], "historias")))
        when = _e(r["fecha"]) if r["fecha"] else "sin fecha"
        check = ("Cada archivo coincide con la huella de la lista del .zip." if r["con_lista"]
                 else "Esta carpeta no trae lista de huellas; Hunter la revisa archivo por archivo al terminar.")
        keep = ("<p>Ya tienes una búsqueda en esta Mac. Antes de cambiar nada, Hunter guarda un .zip con lo de ahora en "
                "<span class=inf-mono>antes-de-importar</span>, y si algo falla te devuelve lo anterior.</p>" if have else "")
        csrf = h.sess["csrf"]
        body = (f"<h1>Esto es lo que trae</h1><p class=sub>Datos del {when}. {r['archivos']} archivos.</p>"
                f"<div class=box><ul>{rows}</ul><p class=hint>{_e(check)}</p>{keep}"
                f"<div class=row><form method=post action={BASE}/confirmar>{_hidden(csrf)}<button class=p>Importar</button></form>"
                f"<form method=post action={BASE}/cancelar>{_hidden(csrf)}<button>Cancelar</button></form></div></div>")
        self._flow(h, "Importar mis datos", body)

    def cancelar(self, h, form):
        self._drop()
        back = self._return(h, cancelled=True)
        h.sess.pop("desde", None)
        h._redirect(back)

    def confirmar(self, h, form):
        if not self.staged or not self.staged[1]:
            h._flash("err", "No hay nada por importar. Elige un .zip o una carpeta.")
            return h._redirect("/ajustes")
        stage, pkg, kind = self.staged
        try:
            done = datos_zip.apply(pkg, self.app.data_root, db=pipeline_db.DB)
        except datos_zip.Rechazo as e:
            self._drop()
            h._flash("err", str(e))
            return h._redirect(self._return(h))
        except OSError as e:
            self._drop()
            h._flash("err", f"No pude importar y dejé tus datos como estaban ({e}).")
            return h._redirect(self._return(h))
        self._drop()
        try:
            datos_zip.record_import(self.app.data_root, core._today())
        except OSError as e:
            h._flash("err", f"Tus datos ya están aquí, pero no pude anotar la importación ({e}): la lista de lo que falta queda solo en esta página.")
        self.app.scores.clear()
        h.sess.pop("desde", None)
        origin = "al .zip" if kind == "zip" else "a lo que elegiste"
        saved = ("<p class=hint>Lo que había antes quedó en <span class=inf-mono>antes-de-importar</span>.</p>"
                 if done["respaldo"] else "")
        todo = "".join(f"<li><b>{_e(t)}</b>: {_e(why)} <a href=\"{_e(href)}\">{_e(label)}</a></li>"
                       for t, why, href, label in datos_zip.lo_que_falta())
        h.page("/ajustes", "Datos importados",
               f"<h1>Listo, tus datos están aquí</h1><div class=box><p id=verificado><b>{done['archivos']} archivos, iguales {origin}.</b></p>"
               f"{saved}<a class=\"btn p\" href=/>Ver Oportunidades</a></div>"
               f"<div class=box><h3>Lo que falta</h3><p class=hint>Esto no viaja en el .zip; se pone en cada Mac.</p><ul>{todo}</ul></div>")
