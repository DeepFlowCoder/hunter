"""Nuevas as a deck: one role at a time, right to apply, left to set aside, up to see it again in 7 days.

Every decision is the existing /disposicion form (`cards_html._gate` is each card's own form, which a page without
JavaScript shows for the top card); the script reads its fields, sends it as a fetch and the server keeps every gate.
`Views` in decidir_ui draws this inside Decidir.
"""
import hashlib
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


def ref(key):
    """A role's short name for the batch a closing page sends: keys can be long and keepalive requests share 64 KiB.
    The server finds the role again by the same digest (`decidir_ui.disposicion`)."""
    return hashlib.sha256(key.encode("utf-8")).hexdigest()[:16]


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
    return (f"<article class=deck-card data-k=\"{_e(r['key'])}\" data-ref=\"{ref(r['key'])}\" data-name=\"{_e(name)}\" "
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
    keys = ("<p class=\"hint deck-keys\">Haz clic en el mazo o llega con Tab; entonces → postular · ← descartar · ↑ en 7 días · Z deshace. "
            "Cada decisión espera 8 segundos antes de registrarse.</p>")
    return (f"<div class=deck id=deck data-wait={WAIT_MS}>"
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
            "<a class=deck-open hidden>Abrir ahora</a><a class=deck-recover hidden>Retomar la preparación</a></div>"
            f"{keys}<script nonce=\"{nonce}\">{SCRIPT}</script></div>")


SCRIPT = r"""
(() => {
const deck = document.getElementById('deck');
if (!deck) return;
deck.classList.add('live');
deck.tabIndex = 0;
const stage = deck.querySelector('.deck-stage'), gate = deck.querySelector('.deck-gate');
const say = deck.querySelector('.deck-say'), undoBtn = deck.querySelector('[data-undo]');
const openLink = deck.querySelector('.deck-open'), recover = deck.querySelector('.deck-recover');
const why = deck.querySelector('.deck-why'), whySel = why.querySelector('select');
const end = deck.querySelector('.deck-end'), bar = deck.querySelector('.deck-bar');
const VERB = {aplicar: 'Postular', descartar: 'Descartar', despues: 'En 7 días'};
const reduced = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
const waiting = [], inflight = new Set(), queued = new Set(), onWire = new Set();
let going = false, seq = 0;
const newId = () => (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random());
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

// What the notice says. `warn` (the server accepted a decision but could not prepare its documents, or could not
// confirm it) stays with its own link until another warning replaces it; `info` is the last accepted decision.
let info = null, warn = null;
function refreshNotice() {
  const last = waiting[waiting.length - 1];
  const parts = [];
  if (warn) parts.push(warn.text);
  if (last) parts.push(`${VERB[last.d]}: ${last.card.dataset.name}.`);
  else if (inflight.size) parts.push('Registrando…');
  else if (info) parts.push(info.text);
  say.textContent = parts.join(' ') + ' ';
  undoBtn.hidden = !last;
  gate.querySelectorAll('[data-gate-undo]').forEach(b => { b.hidden = !last; });
  why.hidden = !last || last.d !== 'descartar';
  if (last) whySel.value = last.extra.razon || '';
  // «Abrir ahora» is the Postular that waits; «Retomar la preparación» is the role of the warning, never another.
  const k = last ? (last.d === 'aplicar' ? last.card.dataset.k : '') : (info && info.k) || '';
  openLink.hidden = !k || !!(warn && warn.k === k);
  if (k) openLink.href = '/vacante?k=' + encodeURIComponent(k);
  recover.hidden = !(warn && warn.k);
  if (warn && warn.k) recover.href = '/vacante?k=' + encodeURIComponent(warn.k);
}
// The frame's numbers follow what the server accepted: the role left Decidir, and an application is under way.
function bump(href, delta) {
  document.querySelectorAll(`a[href="${href}"] .n`).forEach(n => { n.textContent = String(Math.max(0, Number(n.textContent) + delta)); });
}
function count(answer) {
  ['/decidir?vista=nuevas', '/decidir?vista=todas', '/decidir'].forEach(h => bump(h, -1));
  document.querySelectorAll('a[href="/en-curso"] .n').forEach(n => { n.textContent = String(answer.en_curso); });
}

function body(item) {
  const p = new URLSearchParams(new FormData(formOf(item.card)));
  p.delete('k'); p.set('r', item.card.dataset.ref);  // the role by its short ref: a request never carries a long key
  p.set('d', item.d);
  p.set('envio', item.id);
  Object.entries(item.extra).forEach(([k, v]) => { if (v) p.set(k, v); });
  return p;
}
// What a closing page sends: every decision not yet known to the server, each entry only what decides it. A
// keepalive request shares 64 KiB with the others on their way, so `leave` takes no gesture that would not fit.
const ENTRY = ['r', 'd', 'envio', 'razon', 'motivo', 'misma_empresa', 'vuelve'];
function lote(items) {
  const entries = items.map(i => { const f = body(i); return Object.fromEntries(ENTRY.filter(n => f.get(n)).map(n => [n, f.get(n)])); });
  return new URLSearchParams({csrf: body(items[0]).get('csrf'), lote: JSON.stringify(entries)});
}
const room = () => 65536 - 4096 - [...onWire].reduce((n, i) => n + (i.size || 0), 0);
function bring(card, text) {
  reset(card);
  delete card.dataset.leaving;
  stage.insertBefore(card, stage.firstElementChild);
  note(card, text);
  layout();
}
async function once(item) {
  const p = body(item);
  item.size = p.toString().length;
  const res = await fetch('/disposicion', {method: 'POST', keepalive: true, credentials: 'same-origin',
    headers: {Accept: 'application/json', 'Content-Type': 'application/x-www-form-urlencoded'}, body: p});
  return res.json();
}
// The role's card as Nuevas deals it now (verdict, gate, form), asked of the server by key: put back on the stack
// (true), false when Nuevas no longer lists the role, null when the page could not be read.
async function offer(k) {
  try {
    const res = await fetch('/decidir?vista=nuevas&k=' + encodeURIComponent(k), {credentials: 'same-origin', headers: {Accept: 'text/html'}});
    const page = new DOMParser().parseFromString(await res.text(), 'text/html');
    if (!res.ok || !page.getElementById('deck')) return null;
    const fresh = [...page.querySelectorAll('#deck .deck-card')].find(c => c.dataset.k === k);
    if (!fresh) return false;
    stage.insertBefore(document.importNode(fresh, true), stage.firstElementChild);
    return true;
  } catch (e) { return null; }
}
// -> true when the server registered it. A lost answer is not a refusal: the same send (its `envio`) is answered
// with what the server said the first time, so one resend settles it; still nothing, and the card stays out.
// A refusal brings the card back only as the server now deals it (verdict, gate, form), or not at all.
async function post(item) {
  let answer;
  queued.delete(item);
  if (item.fired) return true;  // the page went first and sent it itself
  onWire.add(item);
  try { answer = await once(item); } catch (e) {
    try { answer = await once(item); } catch (e2) { answer = null; }
  }
  onWire.delete(item);
  clearTimeout(item.flight);
  if (answer && answer.ok) {
    item.card.remove();
    layout();
    count(answer);
    info = {text: answer.mensaje, k: item.d === 'aplicar' ? item.card.dataset.k : ''};
    if (answer.aviso) warn = {text: answer.mensaje, k: item.card.dataset.k};
    return true;
  }
  item.card.remove();
  if (!answer) {
    warn = {text: 'No pude confirmar que Hunter registró la última decisión. Recarga la página para ver cómo quedó.', k: ''};
  } else {
    const back = await offer(item.card.dataset.k);
    if (back) note(top(), answer.mensaje);
    else warn = {text: back === false ? `${answer.mensaje} Esa vacante ya no aparece en Nuevas.`
      : `${answer.mensaje} No pude actualizar la tarjeta; recarga la página.`, k: ''};
  }
  layout();
  return false;
}
// One queue for every send, the 8 s timers and the links alike, so the server meets decisions in the order chosen
// and a result is never lost between them.
let tail = Promise.resolve();
function send(item) {
  clearTimeout(item.timer);
  const at = waiting.indexOf(item);
  if (at < 0) return Promise.resolve(true);
  waiting.splice(at, 1);
  queued.add(item);
  const job = tail = tail.then(() => post(item)).catch(() => false).finally(() => { inflight.delete(job); refreshNotice(); });
  inflight.add(job);
  refreshNotice();
  return job;
}

// The decision exists from the gesture on: it waits for its 8 s and the pagehide send from this line, and the
// card's flight is only how it looks.
function leave(card, d, extra) {
  if (going || card !== top()) return;
  const item = {card, d, extra, id: newId(), seq: seq, fired: false, timer: 0, flight: 0};
  if (lote([...waiting, ...queued, ...onWire, item]).toString().length > room()) {
    spring(card);  // what would wait could no longer all go out when the page closes: take it after the earlier ones are in
    return note(card, 'Hay muchas decisiones esperando. Espera un momento y vuelve a intentarlo.');
  }
  seq++;
  card.dataset.leaving = d;
  item.timer = setTimeout(() => send(item), Number(deck.dataset.wait));
  waiting.push(item);
  const hadGate = !gate.hidden;
  closeGate(); clearNote(card);
  if (hadGate) deck.focus({preventScroll: true});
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
      if (motivo && !motivo.value.trim()) { msg.textContent = 'Escribe la razón de una línea para postular con tu referencia.'; motivo.focus(); return; }
      if (again && !again.checked) { msg.textContent = 'Marca «Sí, postular también a esta» para seguir.'; again.focus(); return; }
      leave(card, 'aplicar', {motivo: motivo ? motivo.value : '', misma_empresa: again ? '1' : ''});
    });
    actions.append(post);
  }
  actions.append(cancel);
  if (waiting.length) {
    const undo = document.createElement('button'); undo.type = 'button'; undo.textContent = 'Deshacer';
    undo.dataset.gateUndo = ''; undo.addEventListener('click', undoLast); actions.append(undo);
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
  info = waiting.length ? info : {text: 'Deshecho.', k: ''};
  refreshNotice();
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
// The page is going: nothing can wait for an answer, so what waits goes out now, in the order it was chosen.
addEventListener('pagehide', () => {
  // What is not yet decided on the server goes out now as ONE request in the order it was chosen, so the server
  // applies each gate in that order (the first of two roles of a company is prepared first): what waits, what is
  // behind a send in flight, and what is on its way but unanswered, which may not have arrived yet; the server
  // answers a send it already registered from its receipt (the same `envio`), so that one is never decided twice.
  const items = [...waiting.splice(0), ...queued, ...onWire].sort((x, y) => x.seq - y.seq);
  items.forEach(item => { clearTimeout(item.timer); queued.delete(item); item.fired = true; });
  if (items.length) {
    fetch('/disposicion', {method: 'POST', keepalive: true, credentials: 'same-origin',
      headers: {Accept: 'application/json', 'Content-Type': 'application/x-www-form-urlencoded'}, body: lote(items)}).catch(() => {});
  }
});
// A page kept by the browser's back button has a stale deck and a navigation flag left over: start from the server's.
addEventListener('pageshow', e => { if (e.persisted) location.reload(); });
// Going to another page of Hunter first lets what waits (and what is on its way) reach the server, so the next
// page never offers again what was just decided.
document.addEventListener('click', e => {
  const a = e.target.closest && e.target.closest('a[href]');
  if (!a || e.defaultPrevented || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || a.target
      || a.origin !== location.origin || !(waiting.length || inflight.size)) return;
  // Only a jump to a place in this same page keeps the page; a link to its own address is a reload.
  if (a.hash && a.pathname + a.search === location.pathname + location.search) return;
  e.preventDefault();
  if (going) return;  // one navigation at a time: a second click waits for the first to settle, never races it
  // The place clicked is read now, and no decision is taken while the answers are awaited: the page that follows
  // must be the one the person asked for, after exactly what was shown.
  const href = a.href;
  going = true;
  cancelDrag();  // a card being dragged goes back where it was: nothing is decided while the answers are awaited
  const jobs = [...inflight, ...waiting.slice().map(send)];
  Promise.all(jobs).then(done => { if (done.every(Boolean)) location.href = href; else going = false; });
});

let drag = null;
function cancelDrag() { if (drag) { spring(drag.card); drag = null; } }
stage.addEventListener('pointerdown', e => {
  if (going) return;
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
})();
"""
