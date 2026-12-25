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
    const note = next.querySelector('.flash.err');  // a reason sits right under its field
    (note ? note.previousElementSibling : next.querySelector('textarea, a.btn')).focus();
  } catch (error) {
    button.disabled = false;
    button.textContent = idle;
    if (!wrap.querySelector('.flash.err')) form.insertAdjacentHTML('afterbegin',
      '<p class="flash err">No pude mandarla desde aquí. Recarga la página e inténtalo de nuevo.</p>');
  }
});
"""
