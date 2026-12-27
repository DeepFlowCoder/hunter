"""«Llenar en Hunter» and the apply screens' text inside Hunter's Mac window (flow_html, por_enviar_ui, decision_cards_html).

The page cannot tell a window from a browser on the server: the window adds `html.ventana` at document start and is the
only one with the `llenar` message handler, so everything here switches on those two on the client.
"""
import time

from tooling import envio_auto, state_file


def permit_line(key):
    """The role's permit as the vacancy shows it: what the link to /envio leads to says whether Hunter may send."""
    try:
        if envio_auto.attempt_of(key):
            return "Hunter ya intentó enviarla: ver cómo quedó"
        if envio_auto.applied(key):  # your own click, confirmed or left uncertain: no new permit, a stored one can still be taken back
            return "Resultado de tu clic: ver cómo quedó" + (" o quitar el permiso guardado" if envio_auto.live(key, time.time()) else "")
        if envio_auto.live(key, time.time()):
            return "Permiso guardado (enviar todavía te toca a ti): ver o quitarlo" if not envio_auto.WITHDRAWAL_PROVEN \
                else "Permiso para enviar: ver si sigue vigente o quitarlo"
    except state_file.Unreadable:  # the vacancy stays; the screen of the permit says why Hunter will not send
        return "Permiso para enviar: no pude leer tus registros"
    return "Permiso para que Hunter la envíe" if envio_auto.WITHDRAWAL_PROVEN else "Dar permiso (Hunter la deja lista; enviar te toca a ti)"


CSS = """
/* Inside the window, which fills forms itself: the Chrome-extension text goes, and the «sent» card leads with continuing. */
[data-solo-ventana]{display:none}html.ventana [data-solo-ventana]{display:revert}html.ventana [data-solo-navegador]{display:none}
html.ventana .acts-sent>.continuar{order:-1;background:var(--apply);border-color:var(--apply);color:var(--on-apply);font-weight:600}
html.ventana .acts-sent>.continuar:hover{background:color-mix(in srgb,var(--apply) 88%,var(--fg))}
html.ventana .acts-sent>form:first-child>button{background:transparent;border-color:var(--field);color:var(--fg);font-weight:500}
"""

SCRIPT = """
(() => {
  const puente = window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.llenar;
  if (!puente) return;
  document.querySelectorAll('[data-llenar-clave]:not([data-listo])').forEach(button => {
    button.dataset.listo = '1'; button.closest('[data-llenar-hunter]').hidden = false;
    if (button.hasAttribute('data-primario')) { button.classList.replace('t', 'p');
      // Runs before the rest of the page is parsed, so the other button is found once it is.
      document.addEventListener('DOMContentLoaded', () => document.querySelectorAll('[data-secundario-en-ventana]').forEach(o => o.classList.replace('p', 't'))); }
    button.addEventListener('click', () => {
      const clave = button.dataset.llenarClave;
      // The window has no session of its own: Hunter gives this visit a token the window returns when it opens the form,
      // and a failed registration opens nothing.
      const csrf = document.querySelector('input[name=csrf]');
      const box = button.closest('[data-llenar-hunter]');
      let note = box.querySelector('[data-llenar-estado]');
      if (!note) { note = document.createElement('p'); note.className = 'hint'; note.setAttribute('role', 'status'); note.dataset.llenarEstado = ''; box.appendChild(note); }
      const failed = () => { note.textContent = 'No pude abrir el formulario: recarga la página e inténtalo de nuevo.'; };
      note.textContent = '';
      if (!csrf) { failed(); return; }
      fetch('/formulario/visita', {method: 'POST', credentials: 'same-origin',
        headers: {'Content-Type': 'application/x-www-form-urlencoded'},
        body: new URLSearchParams({csrf: csrf.value, clave})})
        .then(r => r.ok ? r.json() : null).then(j => { if (j && j.visita) puente.postMessage({clave, visita: j.visita}); else failed(); })
        .catch(failed);
    });
  });
})();
"""
