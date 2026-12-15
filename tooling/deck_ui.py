"""Nuevas as a deck: one role at a time, right to apply, left to set aside, up to see it again in 7 days.

Every decision is the existing /disposicion form (`cards_html._gate` is each card's own form, which a page without
JavaScript shows for the top card); the script reads its fields, sends it as a fetch and the server keeps every gate.
`Views` in decidir_ui draws this inside Decidir.
"""
import urllib.parse
try:
    import grouping
    import workflow
    from cards_html import criteria_html, adjustments_html, _gate, same_badge, short_why, verdict_head_html
    from ui_base import _e
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import grouping, workflow
    from tooling.cards_html import criteria_html, adjustments_html, _gate, same_badge, short_why, verdict_head_html
    from tooling.ui_base import _e

# More than this many roles at once is more than anyone decides in one sitting; the rest wait behind the link.
MAX_CARDS = 60
WAIT_MS = 8000


def order(shown):
    """The roles in the order Nuevas has always listed them: those that pass, with no company twice in a row, then
    those of a company already applied to, then the ones you sent yourself that do not pass."""
    passing = [r for r in shown if r["result"]["recommendation"] in ("APPLY", "CONSIDER")]
    main = [r for r in passing if not r.get("same")]
    flat = []
    for item in grouping.interleave(main):
        flat += [item[1]] if item[0] == "card" else item[2]
    return flat + [r for r in passing if r.get("same")] + [r for r in shown if r not in passing]


def _chips(r):
    chips = [r.get("source_es") or ""]
    people = r.get("contacts") or []
    if people:
        chips.append(f"Conoces a {len(people)} · {people[0]['name']}"
                     + (f" ({people[0]['position']})" if people[0].get("position") else ""))
    chips.append({"confirmed": "Referencia confirmada", "sent": "Referencia pedida"}.get(r.get("ref_state"), ""))
    return "".join(f"<span class=chip>{_e(c)}</span>" for c in chips if c) + same_badge(r)


def card_html(r, csrf, back, profiles=()):
    """One role as a card. Its decision form is `_gate`'s: the script asks from what that form holds (the filled
    Postular button, a reason field, the confirmation box) and the server asks again whatever the script does."""
    res = r["result"]
    k = urllib.parse.quote(r["key"], safe="")
    where = " · ".join(_e(x) for x in (r.get("company"), r.get("location")) if x)
    name = " — ".join(x for x in (r.get("company"), r.get("title")) if x)
    stamps = ("<span class=\"deck-stamp go\" aria-hidden=true>Postular</span>"
              "<span class=\"deck-stamp no\" aria-hidden=true>Descartar</span>"
              "<span class=\"deck-stamp up\" aria-hidden=true>En 7 días</span>")
    chips = _chips(r)
    return (f"<article class=deck-card data-k=\"{_e(r['key'])}\" data-name=\"{_e(name)}\" "
            f"aria-label=\"{_e(r.get('title') or '(sin título)')}\">{stamps}"
            f"{verdict_head_html(res, profiles)}"
            f"<h2 class=deck-title>{_e(r.get('title') or '(sin título)')}</h2>"
            f"<p class=deck-co>{where}</p>{short_why(res)}"
            f"<div class=chips>{chips}</div>"
            f"<details class=deck-more><summary>Ver por qué</summary>{criteria_html(res)}{adjustments_html(res)}"
            f"<p><a href=\"/vacante?k={k}\">Abrir la vacante completa</a></p></details>"
            f"<div class=deck-form>{_gate(r, csrf, back)}</div></article>")


def deck_html(roles, csrf, back, profiles, nonce):
    """The deck, its three buttons, the notice for what waits and the script. `roles` are already in order."""
    shown = roles[:MAX_CARDS]
    cards = "".join(card_html(r, csrf, back, profiles) for r in shown)
    if not roles:
        end = "No hay nuevas desde ayer. Lo demás puede esperar."
    elif len(roles) > len(shown):
        end = ""
    else:
        end = "Viste las nuevas. Lo demás puede esperar."
    # Without JavaScript the end shows only when no card is left; the script shows it when the last one goes.
    more = (f"<a class=\"btn t\" href=\"{_e(back)}\">Seguir con las siguientes</a>" if len(roles) > len(shown) else "")
    all_link = "<a class=\"btn t\" href=\"/decidir?vista=todas\">Ver todas</a>"
    reasons = "".join(f"<option>{_e(x)}</option>" for x in workflow.DISCARD_REASONS)
    keys = ("<p class=\"hint deck-keys\">Con el foco en el mazo: → postular · ← descartar · ↑ en 7 días · Z deshace. "
            "Cada decisión espera 8 segundos antes de registrarse.</p>")
    return (f"<div class=deck id=deck data-wait={WAIT_MS} data-csrf=\"{_e(csrf)}\" data-back=\"{_e(back)}\">"
            f"<div class=deck-stage>{cards}</div>"
            f"<div class=\"deck-end{'' if roles else ' on'}\">"
            f"{f'<p class=done><span aria-hidden=true>✓</span> {end}</p>' if end else ''}{more}{all_link}</div>"
            "<div class=deck-gate role=group aria-label=\"Antes de postular\" hidden></div>"
            "<div class=deck-bar>"
            "<button type=button data-act=descartar aria-keyshortcuts=ArrowLeft>Descartar</button>"
            "<button type=button data-act=despues aria-keyshortcuts=ArrowUp>En 7 días</button>"
            "<button type=button class=p data-act=aplicar aria-keyshortcuts=ArrowRight>Postular</button></div>"
            "<div class=deck-notice role=status aria-live=polite><span class=deck-say></span>"
            "<label class=\"hint deck-why\" hidden>Razón (opcional)<select><option value=''>Sin indicar</option>"
            f"{reasons}</select></label>"
            "<button type=button class=t data-undo hidden aria-keyshortcuts=z>Deshacer</button>"
            "<a class=deck-open hidden>Abrir ahora</a></div>"
            f"{keys}<script nonce=\"{nonce}\">{SCRIPT}</script></div>")


SCRIPT = r"""
(() => {
const deck = document.getElementById('deck');
if (!deck) return;
deck.classList.add('live');
deck.tabIndex = 0;
const stage = deck.querySelector('.deck-stage'), gate = deck.querySelector('.deck-gate');
const say = deck.querySelector('.deck-say'), undoBtn = deck.querySelector('[data-undo]');
const openLink = deck.querySelector('.deck-open');
const why = deck.querySelector('.deck-why'), whySel = why.querySelector('select');
const end = deck.querySelector('.deck-end'), bar = deck.querySelector('.deck-bar');
const csrf = deck.dataset.csrf, back = deck.dataset.back;
const VERB = {aplicar: 'Postular', descartar: 'Descartar', despues: 'En 7 días'};
const reduced = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
const waiting = [], inflight = new Set();
// A card in flight is already decided: it is no longer the top one, whatever is left of its animation.
const top = () => stage.querySelector('.deck-card:not([data-leaving])');
const formOf = card => card.querySelector('.deck-form form');

function layout() {
  [...stage.querySelectorAll('.deck-card:not([data-leaving])')].forEach((card, i) => { card.dataset.depth = i < 3 ? i : 'far'; });
  const first = top();
  bar.hidden = !first;
  end.classList.toggle('on', !first);
  if (!gate.hidden && (!first || first.dataset.k !== gate.dataset.k)) closeGate();
}
function closeGate() { gate.hidden = true; gate.replaceChildren(); delete gate.dataset.k; }
function note(card, text) {
  let n = card.querySelector('.deck-msg');
  if (!n) { n = document.createElement('p'); n.className = 'warn deck-msg'; n.setAttribute('role', 'alert'); card.append(n); }
  n.textContent = text;
}
function clearNote(card) { const n = card.querySelector('.deck-msg'); if (n) n.remove(); }
function reset(card) {
  card.style.transform = ''; card.style.opacity = '';
  card.querySelectorAll('.deck-stamp').forEach(s => { s.style.opacity = ''; });
}

function refreshNotice() {
  const last = waiting[waiting.length - 1];
  openLink.hidden = true;
  undoBtn.hidden = why.hidden = !last;
  if (!last) return;
  say.textContent = `${VERB[last.d]}: ${last.card.dataset.name}. `;
  why.hidden = last.d !== 'descartar';
  whySel.value = last.extra.razon || '';
}
function show(text, k) {
  say.textContent = text; undoBtn.hidden = why.hidden = true;
  openLink.hidden = !k;
  if (k) openLink.href = '/vacante?k=' + encodeURIComponent(k);
}
// The frame's numbers follow what the server accepted: the role left Decidir, and an application is under way.
function bump(href, delta) {
  document.querySelectorAll(`a[href="${href}"] .n`).forEach(n => { n.textContent = String(Math.max(0, Number(n.textContent) + delta)); });
}
function count(d) {
  ['/decidir?vista=nuevas', '/decidir?vista=todas', '/decidir'].forEach(h => bump(h, -1));
  if (d === 'aplicar') bump('/en-curso', 1);
}

function body(item) {
  const p = new URLSearchParams(new FormData(formOf(item.card)));
  p.set('d', item.d);
  Object.entries(item.extra).forEach(([k, v]) => { if (v) p.set(k, v); });
  return p;
}
function bring(card, text) {
  reset(card);
  delete card.dataset.leaving;
  stage.insertBefore(card, stage.firstElementChild);
  note(card, text);
  layout();
}
// The page the card came from knows its gate now: a second role of the same company, a referral that changed.
async function renew(card) {
  try {
    const res = await fetch(location.href, {credentials: 'same-origin'});
    const doc = new DOMParser().parseFromString(await res.text(), 'text/html');
    const fresh = [...doc.querySelectorAll('.deck-card')].find(c => c.dataset.k === card.dataset.k);
    if (fresh) card.querySelector('.deck-form').replaceWith(fresh.querySelector('.deck-form'));
  } catch (e) { /* the card keeps its form; the server asks again */ }
}
async function post(item) {
  let answer;
  try {
    const res = await fetch('/disposicion', {method: 'POST', keepalive: true, credentials: 'same-origin',
      headers: {Accept: 'application/json', 'Content-Type': 'application/x-www-form-urlencoded'}, body: body(item)});
    answer = await res.json();
  } catch (e) {
    answer = {ok: false, mensaje: 'No se pudo registrar. Revisa que Hunter siga abierto e inténtalo de nuevo.'};
  }
  if (answer.ok) {
    count(item.d);
    if (!waiting.length) show(answer.mensaje, item.d === 'aplicar' ? item.card.dataset.k : ''); else refreshNotice();
    return;
  }
  clearTimeout(item.flight);
  bring(item.card, answer.mensaje);
  await renew(item.card);
  waiting.length ? refreshNotice() : show('Hunter no registró esa decisión.');
}
function send(item) {
  clearTimeout(item.timer);
  const at = waiting.indexOf(item);
  if (at < 0) return Promise.resolve();
  waiting.splice(at, 1);
  const job = post(item).finally(() => inflight.delete(job));
  inflight.add(job);
  return job;
}

// The decision exists from the gesture on: it waits for its 8 s and the pagehide send from this line, and the
// card's flight is only how it looks.
function leave(card, d, extra) {
  if (card !== top()) return;
  card.dataset.leaving = d;
  const item = {card, d, extra, timer: 0, flight: 0};
  item.timer = setTimeout(() => send(item), Number(deck.dataset.wait));
  waiting.push(item);
  closeGate(); clearNote(card);
  if (reduced()) card.remove();
  else {
    const dx = {aplicar: 1, descartar: -1, despues: 0}[d], dy = d === 'despues' ? -1 : 0;
    card.classList.remove('dragging');
    card.style.transform = `translate(${dx * innerWidth}px, ${dy * innerHeight}px)`;
    card.style.opacity = '0';
    item.flight = setTimeout(() => card.remove(), 200);
  }
  layout(); refreshNotice();
}
function spring(card) { card.classList.remove('dragging'); reset(card); }

function labelled(text, input, first) {
  const l = document.createElement('label'); l.append(first ? input : text, first ? text : input); return l;
}
// What the form asks of a right swipe: Postular is missing (not through the gate), or it wants a reason or a
// confirmation first. The form is the one gate; this only reads it.
function gated(card) {
  const f = formOf(card);
  return !f.querySelector('button[value=aplicar]') || !!f.elements.motivo || !!f.elements.misma_empresa;
}
function askBefore(card) {
  const f = formOf(card);
  gate.replaceChildren(); gate.hidden = false; gate.dataset.k = card.dataset.k;
  card.querySelectorAll('.deck-form > p').forEach((p, i) => {
    const copy = p.cloneNode(true); if (!i) copy.setAttribute('role', 'alert'); gate.append(copy);
  });
  const msg = gate.querySelector('p');
  const link = f.querySelector('a.btn') || card.querySelector('.deck-form > a');
  if (link) { const a = link.cloneNode(true); a.className = 'btn t'; gate.append(a); }
  const actions = document.createElement('div'); actions.className = 'deck-gate-actions';
  const cancel = document.createElement('button'); cancel.type = 'button'; cancel.textContent = 'Cancelar';
  cancel.addEventListener('click', () => { closeGate(); deck.focus({preventScroll: true}); });
  let motivo = null, again = null;
  const go = f.querySelector('button[value=aplicar]');
  if (go) {
    if (f.elements.motivo) {
      const field = f.elements.motivo;
      motivo = document.createElement('input'); motivo.maxLength = field.maxLength;
      gate.append(labelled(field.closest('label').firstChild.textContent, motivo, false));
    }
    if (f.elements.misma_empresa) {
      again = document.createElement('input'); again.type = 'checkbox';
      gate.append(labelled(f.elements.misma_empresa.closest('label').textContent.trim(), again, true));
    }
    const post = document.createElement('button'); post.type = 'button'; post.className = 't'; post.textContent = go.textContent;
    post.addEventListener('click', () => {
      if (top() !== card || gate.dataset.k !== card.dataset.k) return closeGate();
      if (motivo && !motivo.value.trim()) { msg.textContent = 'Escribe la razón de una línea para postular bajo el umbral.'; motivo.focus(); return; }
      if (again && !again.checked) { msg.textContent = 'Marca «Sí, postular también a esta» para seguir.'; again.focus(); return; }
      leave(card, 'aplicar', {motivo: motivo ? motivo.value : '', misma_empresa: again ? '1' : ''});
    });
    actions.append(post);
  }
  actions.append(cancel);
  if (waiting.length) {
    const undo = document.createElement('button'); undo.type = 'button'; undo.textContent = 'Deshacer';
    undo.addEventListener('click', undoLast); actions.append(undo);
  }
  gate.append(actions);
  (motivo || again || cancel).focus();
}
gate.addEventListener('keydown', e => {
  if (e.key === 'Escape') { e.stopPropagation(); closeGate(); deck.focus({preventScroll: true}); }
});

function decide(d) {
  const card = top();
  if (!card) return;
  if (d === 'aplicar' && gated(card)) { spring(card); return askBefore(card); }
  leave(card, d, {});
}
function undoLast() {
  const item = waiting.pop();
  if (!item) return;
  clearTimeout(item.timer); clearTimeout(item.flight);
  bring(item.card, '');
  clearNote(item.card);
  waiting.length ? refreshNotice() : show('Deshecho.');
}

deck.querySelectorAll('[data-act]').forEach(b => b.addEventListener('click', () => decide(b.dataset.act)));
undoBtn.addEventListener('click', undoLast);
whySel.addEventListener('change', () => { const last = waiting[waiting.length - 1]; if (last) last.extra.razon = whySel.value; });
// The keys work while the deck has the focus, never from the menu or a field, and one press is one decision.
deck.addEventListener('keydown', e => {
  if (e.defaultPrevented || e.repeat || e.metaKey || e.ctrlKey || e.altKey || e.shiftKey) return;
  if (e.target.closest('input,select,textarea,[contenteditable]')) return;
  if (document.querySelector('dialog[open]')) return;
  const act = {ArrowRight: 'aplicar', ArrowLeft: 'descartar', ArrowUp: 'despues'}[e.key];
  if (act) { e.preventDefault(); decide(act); }
  else if (e.key === 'z' || e.key === 'Z') { e.preventDefault(); undoLast(); }
});
// A trackpad's sideways scroll is how WebKit goes back a page: here it decides nothing and goes nowhere.
deck.addEventListener('wheel', e => { if (Math.abs(e.deltaX) > Math.abs(e.deltaY)) e.preventDefault(); }, {passive: false});
addEventListener('pagehide', () => waiting.slice().forEach(send));
// Going to another page of Hunter first lets what waits (and what is on its way) reach the server, so the next
// page never offers again what was just decided.
document.addEventListener('click', e => {
  const a = e.target.closest && e.target.closest('a[href]');
  if (!a || e.defaultPrevented || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || a.target
      || a.origin !== location.origin || !(waiting.length || inflight.size)) return;
  e.preventDefault();
  Promise.allSettled([...waiting.slice().map(send), ...inflight]).then(() => { location.href = a.href; });
});

let drag = null;
function cancelDrag() { if (drag) { spring(drag.card); drag = null; } }
stage.addEventListener('pointerdown', e => {
  if (drag) { if (e.pointerId !== drag.id) cancelDrag(); return; }  // a second finger ends the drag of the first
  const card = e.target.closest('.deck-card');
  if (!card || card !== top() || e.button > 0 || e.target.closest('summary,a,button,input,select,label,.deck-form,.criteria')) return;
  drag = {id: e.pointerId, card, x: e.clientX, y: e.clientY, dx: 0, dy: 0};
  card.setPointerCapture(e.pointerId);
  card.classList.add('dragging');
});
stage.addEventListener('pointermove', e => {
  if (!drag || e.pointerId !== drag.id) return;
  if (drag.card !== top()) return cancelDrag();
  drag.dx = e.clientX - drag.x; drag.dy = e.clientY - drag.y;
  const side = Math.abs(drag.dx) >= Math.abs(drag.dy);
  drag.card.style.transform = `translate(${drag.dx}px, ${Math.min(drag.dy, 0)}px) rotate(${drag.dx / 25}deg)`;
  const lit = (name, v) => { drag.card.querySelector('.deck-stamp.' + name).style.opacity = String(Math.max(0, Math.min(1, v / 100))); };
  lit('go', side ? drag.dx : 0); lit('no', side ? -drag.dx : 0); lit('up', side ? 0 : -drag.dy);
});
stage.addEventListener('pointerup', e => {
  if (!drag || e.pointerId !== drag.id) return;
  const {card, dx, dy} = drag;
  drag = null;
  if (card !== top()) return spring(card);
  const far = Math.min(120, card.offsetWidth / 3), side = Math.abs(dx) >= Math.abs(dy);
  const d = side ? (dx > far ? 'aplicar' : dx < -far ? 'descartar' : '') : (dy < -far ? 'despues' : '');
  if (!d) return spring(card);
  if (d === 'aplicar' && gated(card)) { spring(card); return askBefore(card); }
  leave(card, d, {});
});
stage.addEventListener('pointercancel', e => { if (drag && e.pointerId === drag.id) cancelDrag(); });
layout();
deck.focus({preventScroll: true});
})();
"""
