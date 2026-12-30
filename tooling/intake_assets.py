"""The look and the script of «Mandar una vacante» (the sheet and its page) and of the card agent's chat and activation
screen. `CSS` is appended to `ui_base.CSS` and uses only its tokens; `SCRIPT` runs in every page's frame.

The sheet's script keeps the person in the sheet: it posts the same form to `/capturar` with `hoja=1`, which answers JSON
instead of redirecting, polls `GET /capturar?estado=1` while a link is read and puts the form again (with the reasons
beside their fields) or the saved role in its place. Without scripts nothing here runs and the redirects are the
ones they always were."""

CSS = """
.intake{margin:0}.intake-more{margin:var(--sp-3) 0 0;padding:0;border:0}
.intake-more legend{padding:0;margin:0 0 var(--sp-2);font:var(--type-group)}
.intake .flash.err{margin:var(--sp-1) 0 var(--sp-2)}
.intake button[disabled]{opacity:.6;cursor:progress}
.intake-done{display:flex;flex-direction:column;gap:var(--sp-2)}.intake-done p{margin:0}
.intake-role{display:flex;align-items:center;gap:var(--sp-3)}.intake-role>div{min-width:0}.intake-role b{display:block;overflow-wrap:anywhere}
.act-box{max-width:40rem}.act-rows{display:grid;gap:var(--sp-2);margin:0 0 var(--sp-3)}
.act-rows>div{display:grid;grid-template-columns:7rem minmax(0,1fr);gap:var(--sp-3)}
.act-rows dt{color:var(--muted);font-size:var(--t-sm)}.act-rows dd{margin:0}
.turn{display:flex;flex-direction:column;gap:var(--sp-2);margin:0 0 var(--sp-4)}
.turn .say.me{align-self:flex-end;max-width:88%;margin:0;padding:var(--sp-2) var(--sp-4);background:var(--chip);
border-radius:var(--r-3);overflow-wrap:anywhere}
.turn .say-hunter{max-width:100%}.turn .reply p{margin:var(--sp-2) 0}.turn .consulted{margin:0}
@media (max-width:760px){.act-rows>div{grid-template-columns:minmax(0,1fr);gap:0}}
"""

SCRIPT = r"""
document.addEventListener('input', event => {
  const field = event.target;
  if (field.matches && field.matches('[data-intake] [aria-describedby]')) {  // typing in a field takes its reason away
    const note = field.closest('[data-intake]').querySelector('#' + field.getAttribute('aria-describedby'));
    field.ariaInvalid = null;  // the property, since pages are checked for that attribute's name appearing only on a refused field
    field.removeAttribute('aria-describedby');
    if (note) note.remove();
  }
  if (!field.matches || !field.matches('[data-intake] textarea[name=texto]')) return;
  const note = field.closest('[data-intake]').querySelector('[data-linkedin]');
  if (note) note.hidden = !/https?:\/\/([\w-]+\.)*linkedin\.com/i.test(field.value);
});
document.addEventListener('close', event => {
  if (event.target.matches && event.target.matches('dialog.sheet') && event.target.querySelector('.intake-done')) location.reload();
}, true);
document.addEventListener('submit', async event => {
  const form = event.target;
  if (!form.matches || !form.matches('[data-intake-form]') || !window.fetch) return;
  event.preventDefault();
  const wrap = form.closest('[data-intake]'), button = form.querySelector('button'), idle = button.textContent;
  button.disabled = true;
  button.textContent = /https?:\/\//.test(form.elements.texto.value) ? 'Leyendo el enlace…' : 'Mandando…';
  const ask = (url, options) => fetch(url, {...options, headers: {Accept: 'application/json'}}).then(r => r.json());
  try {
    const body = new URLSearchParams(new FormData(form));
    body.set('hoja', '1');
    let answer = await ask(form.action, {method: 'POST', body});
    while (answer.estado === 'leyendo') {
      await new Promise(done => setTimeout(done, 1000));
      answer = await ask('/capturar?estado=1');
    }
    if (!answer.html) throw new Error('empty');
    wrap.insertAdjacentHTML('afterend', answer.html);
    const next = wrap.nextElementSibling;
    wrap.remove();
    if (document.documentElement.classList.contains('ventana') && next.querySelector('[data-postular-llenar]'))
      next.querySelectorAll('[data-secundario-en-ventana]').forEach(o => o.classList.replace('p', 't'));
    const note = next.querySelector('.flash.err');  // a reason sits right under its field
    (note ? note.previousElementSibling : next.querySelector('textarea, a.btn')).focus();
  } catch (error) {
    button.disabled = false;
    button.textContent = idle;
    if (!wrap.querySelector('.flash.err')) form.insertAdjacentHTML('afterbegin',
      '<p class="flash err">No pude mandarla desde aquí. Recarga la página e inténtalo de nuevo.</p>');
  }
});
document.addEventListener('click', async event => {
  const button = event.target.closest && event.target.closest('[data-postular-llenar]');
  if (!button) return;
  const box = button.closest('[data-postular-llenar-caja]'), csrf = box.querySelector('input[name=csrf]').value;
  const handlers = window.webkit && window.webkit.messageHandlers;  // not spelled out: envio_ui tells the pages that open the form by that text
  const puente = handlers && handlers['llenar'];
  let note = box.querySelector('[role=status]');
  if (!note) { note = document.createElement('p'); note.className = 'hint'; note.setAttribute('role', 'status'); box.appendChild(note); }
  const post = (url, fields, json) => fetch(url, {method: 'POST', credentials: 'same-origin',
    headers: {'Content-Type': 'application/x-www-form-urlencoded', Accept: json ? 'application/json' : '*/*'},
    body: new URLSearchParams({csrf, ...fields})}).then(r => r.ok ? r.json() : null);
  button.disabled = true;
  try {
    // The send's id lets a retry after a lost answer get the first answer back instead of a second decision.
    button.dataset.envio = button.dataset.envio || Math.random().toString(36).slice(2);
    const lote = [{r: button.dataset.ref, d: 'aplicar', envio: button.dataset.envio + (button.dataset.misma || ''),
                   ...(button.dataset.misma ? {misma_empresa: '1'} : {})}];
    const decided = await post('/disposicion', {lote: JSON.stringify(lote)}, true);
    const result = decided && decided.resultados && decided.resultados[0];
    if (!result || !result.ok) {
      note.textContent = result ? result.mensaje : 'No pude guardar la decisión. Inténtalo otra vez.';
      if (result && /Sí, postular también a esta/.test(result.mensaje)) {
        button.dataset.misma = '1'; button.textContent = 'Sí, postular también a esta';
      }
      button.disabled = false;
      return;
    }
    note.textContent = result.mensaje;
    const visit = puente ? await post(button.dataset.visita, {clave: button.dataset.clave}, true) : null;
    if (visit && visit.visita) puente.postMessage({clave: button.dataset.clave, visita: visit.visita});
    else note.textContent += ' No pude abrir el formulario: ábrelo desde la vacante con «Llenar en Hunter».';
  } catch (error) {
    note.textContent = 'No pude postular desde aquí. Recarga la página e inténtalo de nuevo.';
  }
  button.disabled = false;
});
"""
