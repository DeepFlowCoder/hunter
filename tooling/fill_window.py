"""«Llenar en Hunter» and the apply screens' text inside Hunter's Mac window (flow_html, por_enviar_ui, decision_cards_html).

The page cannot tell a window from a browser on the server: the window adds `html.ventana` at document start and is the
only one with the `llenar` message handler, so everything here switches on those two on the client.
"""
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
      // The window has no session of its own: this visit tells Hunter it is the one opening the form.
      fetch('/formulario/visita?clave=' + encodeURIComponent(clave), {credentials: 'same-origin'}).catch(() => null)
        .finally(() => puente.postMessage({clave}));
    });
  });
})();
"""
