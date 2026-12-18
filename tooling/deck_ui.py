"""Nuevas as a deck: one role at a time, right to apply, left to set aside, up to see it again in 7 days.

Every decision goes to the existing /disposicion route (`cards_html._gate` is each card's own form, which a page
without JavaScript shows for the top card); the script sends the decisions as one list in the order chosen (`lote`),
which the server decides in that order with every gate. `Views` in decidir_ui draws this inside Decidir. The same
notice and the same `lote` also decide in place in Todas' case and on the role page (`CASE_SCRIPT`).
"""
import urllib.parse
try:
    import grouping
    from cards_html import (adjustments_html, criteria_html, notice_html, posting_meta, posting_text, role_ref,
                            same_badge, score_html, score_ruler_html, short_why, verdict_badge_html, _gate)
    from ui_base import _e
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import grouping
    from tooling.cards_html import (adjustments_html, criteria_html, notice_html, posting_meta, posting_text, role_ref,
                                    same_badge, score_html, score_ruler_html, short_why, verdict_badge_html, _gate)
    from tooling.ui_base import _e

# More than this many roles at once is more than anyone decides in one sitting; the rest wait behind the link.
MAX_CARDS = 60
WAIT_MS = 8000


def ref(key):
    """A role's short name in each request: keys can be long and a closing page's request must fit 64 KiB.
    The server finds the role again by the same digest (`decidir_ui.Views._ref_keys`)."""
    return role_ref(key)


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
    """One role as a card: its title and score, then where and what it pays, what the role does in its own words,
    the reason with its caution and the chips; the ruler and the criteria wait behind «Ver por qué». The decision
    form is `_gate`'s: the script asks from what that form holds and the server asks again whatever the script does."""
    res = r["result"]
    k = urllib.parse.quote(r["key"], safe="")
    title = r.get("title") or "(sin título)"
    meta, what = posting_meta(r, posting_text(r))
    name = " — ".join(x for x in (r.get("company"), r.get("title")) if x)
    stamps = ("<span class=\"deck-stamp go\" aria-hidden=true>Postular</span>"
              "<span class=\"deck-stamp no\" aria-hidden=true>Descartar</span>"
              "<span class=\"deck-stamp up\" aria-hidden=true>En 7 días</span>")
    meta_html = f"<p class=deck-meta>{_e(meta)}</p>" if meta else ""
    what_html = f"<p class=deck-what>{_e(what)}</p>" if what else ""
    return (f"<article class=deck-card data-k=\"{_e(r['key'])}\" data-ref=\"{ref(r['key'])}\" data-name=\"{_e(name)}\" "
            f"aria-label=\"{_e(title)}\">{stamps}"
            f"<div class=deck-head><h2 class=deck-title>{_e(title)}</h2>{score_html(res)}</div>"
            f"{meta_html}{what_html}{short_why(res)}"
            f"<div class=chips>{verdict_badge_html(res)}{_chips(r)}</div>"
            f"<details class=deck-more><summary>Ver por qué</summary>{score_ruler_html(res, profiles)}"
            f"{criteria_html(res)}{adjustments_html(res)}"
            f"<p><a href=\"/vacante?k={k}\">Abrir la vacante completa</a></p></details>"
            f"<div class=deck-form>{_gate(r, csrf, back)}</div></article>")


def deck_html(roles, csrf, back, profiles, nonce):
    """The deck, its three buttons with their keys, the one-time touch hint, the shared notice and the script."""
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
    return (f"<div class=deck id=deck data-wait={WAIT_MS}>"
            f"<div class=deck-stage>{cards}</div>"
            f"<div class=\"deck-end{'' if roles else ' on'}\">"
            f"{f'<p class=done><span aria-hidden=true>✓</span> {end}</p>' if end else ''}{more}{all_link}</div>"
            "<div class=deck-gate role=group aria-label=\"Antes de postular\" hidden></div>"
            "<div class=deck-bar>"
            "<button type=button data-act=descartar aria-keyshortcuts=ArrowLeft><kbd aria-hidden=true>←</kbd> Descartar</button>"
            "<button type=button data-act=despues aria-keyshortcuts=ArrowUp><kbd aria-hidden=true>↑</kbd> En 7 días</button>"
            "<button type=button class=p data-act=aplicar aria-keyshortcuts=ArrowRight><kbd aria-hidden=true>→</kbd> Postular</button></div>"
            f"{notice_html()}"
            "<p class=\"hint deck-touch\" hidden>Desliza a la derecha para postular, a la izquierda para descartar.</p>"
            f"<script nonce=\"{nonce}\">{SCRIPT}</script></div>")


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
const touchHint = deck.querySelector('.deck-touch');
const VERB = {aplicar: 'Postular', descartar: 'Descartada', despues: 'En 7 días'};
const reduced = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
const HINT_KEY = 'deck-touch-hint';
let hinted = false;
try { hinted = localStorage.getItem(HINT_KEY) === '1'; } catch (e) { hinted = false; }
// Every decision the server has not answered yet, in the order chosen. Once its 8 s are over a decision is `due`;
// each request takes the due ones from the front, up to the first still waiting, so the order chosen is the order sent
// and nothing goes out twice from here. `wire` is that one request on its way; `going` is a link that waits for all of
// them; `closed` is a page that has gone, after its last request.
const pending = [];
let wire = null, going = null, closed = false;
const newId = () => (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random());
// A card in flight is already decided: it is no longer the top one, whatever is left of its animation.
const top = () => stage.querySelector('.deck-card:not([data-leaving])');
const formOf = card => card.querySelector('.deck-form form');
// The newest decision, while it still waits for its 8 s: the one Deshacer brings back.
const last = () => { const item = pending[pending.length - 1]; return item && !item.due ? item : null; };

function updateHint() { if (touchHint) touchHint.hidden = hinted || !top(); }
function layout() {
  [...stage.querySelectorAll('.deck-card:not([data-leaving])')].forEach((card, i) => { card.dataset.depth = i < 3 ? i : 'far'; });
  const first = top();
  bar.hidden = !first;
  end.classList.toggle('on', !first);
  if (!gate.hidden && (!first || first.dataset.k !== gate.dataset.k)) closeGate();
  updateHint();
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
  const newest = last();
  const parts = [];
  if (warn) parts.push(warn.text);
  if (newest) parts.push(`${VERB[newest.d]}: ${newest.card.dataset.name}.`);
  else if (pending.length) parts.push('Registrando…');
  else if (info && !warn) parts.push(info.text);
  say.textContent = parts.join(' ') + ' ';
  undoBtn.hidden = !newest;
  gate.querySelectorAll('[data-gate-undo]').forEach(b => { b.hidden = !newest; });
  why.hidden = !newest || newest.d !== 'descartar';
  if (newest) whySel.value = newest.extra.razon || '';
  // «Abrir ahora» opens the role: while Postular waits, and after a warning whose preparation failed.
  const k = newest ? (newest.d === 'aplicar' ? newest.card.dataset.k : '') : (info && info.k) || '';
  openLink.hidden = !k;
  if (k) openLink.href = '/vacante?k=' + encodeURIComponent(k);
}
// The frame's numbers follow what the server accepted: the role left Decidir, and an application is under way.
function bump(href, delta) {
  document.querySelectorAll(`a[href="${href}"] .n`).forEach(n => { n.textContent = String(Math.max(0, Number(n.textContent) + delta)); });
}
function count(answer, accepted) {
  ['/decidir?vista=nuevas', '/decidir?vista=todas', '/decidir'].forEach(h => bump(h, -accepted));
  document.querySelectorAll('a[href="/proceso"] .n').forEach(n => { n.textContent = String(answer.en_marcha); });
}

// Undo reverses the exit: the card comes back from the side it left by, over the card that was underneath.
function bring(card, text, d) {
  reset(card);
  delete card.dataset.leaving;
  stage.insertBefore(card, stage.firstElementChild);
  if (d && !reduced()) {
    const dx = {aplicar: 1, descartar: -1, despues: 0}[d], dy = d === 'despues' ? -1 : 0;
    card.classList.add('dragging');
    card.style.transform = `translate(${dx * innerWidth}px, ${dy * innerHeight}px)`;
    card.style.opacity = '0';
    card.getBoundingClientRect();
    card.classList.remove('dragging');
    requestAnimationFrame(() => { card.style.transform = ''; card.style.opacity = ''; });
  }
  if (text) note(card, text);
  layout();
}
// Decisions as one form: each names its role by the card's short ref, so no request grows with a long key, and the
// list keeps the order chosen, which is the order the server decides them in. Past JSON only % & + ; are escaped (a
// form parser reads them as syntax); the rest stays raw UTF-8, which the parser reads as it is. Percent-encoding it
// would triple a reason's bytes: this way sixty decisions with the longest reason the gate takes (140 units, at most
// 6 bytes each once JSON-escaped) stay inside the 64 KiB a page may have on its way as it closes.
function request(items, keepalive) {
  const lote = JSON.stringify(items.map(item => {
    const entry = {r: item.card.dataset.ref, d: item.d, envio: item.id};
    Object.entries(item.extra).forEach(([k, v]) => { if (v) entry[k] = v; });
    return entry;
  })).replace(/[%&+;]/g, c => '%' + c.charCodeAt(0).toString(16).toUpperCase());
  return fetch('/disposicion', {method: 'POST', keepalive, credentials: 'same-origin',
    headers: {Accept: 'application/json', 'Content-Type': 'application/x-www-form-urlencoded;charset=UTF-8'},
    body: 'csrf=' + encodeURIComponent(formOf(items[0].card).elements.csrf.value) + '&lote=' + lote});
}
// The server's answer, one result per decision, or null when it was lost.
async function ask(items) {
  try {
    const answer = await (await request(items, false)).json();
    return Array.isArray(answer.resultados) && answer.resultados.length === items.length ? answer : null;
  } catch (e) { return null; }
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
// A lost answer is not a refusal: the same sends (their `envio`) are answered with what the server said the first
// time, so one resend settles them; still nothing, and their cards stay out. A refusal brings the card back only as
// the server now deals it (verdict, gate, form), or not at all; either keeps a waiting link from leaving.
async function deliver(items) {
  const answer = await ask(items) || await ask(items);
  items.forEach(item => { pending.splice(pending.indexOf(item), 1); clearTimeout(item.flight); item.card.remove(); });
  let accepted = 0, refused = !answer;
  if (!answer) {
    warn = {text: items.length > 1 ? 'No pude confirmar que Hunter registró tus últimas decisiones. Recarga la página para ver cómo quedaron.'
      : 'No pude confirmar que Hunter registró la última decisión. Recarga la página para ver cómo quedó.', k: ''};
  } else {
    for (const [i, item] of items.entries()) {
      const said = answer.resultados[i];
      if (said.ok) {
        accepted++;
        info = {text: said.mensaje, k: item.d === 'aplicar' ? item.card.dataset.k : ''};
        warn = said.aviso ? {text: said.mensaje, k: item.card.dataset.k} : null;
        continue;
      }
      refused = true;
      const back = await offer(item.card.dataset.k);
      if (back) note(top(), said.mensaje);
      else warn = {text: back === false ? `${said.mensaje} Esa vacante ya no aparece en Nuevas.`
        : `${said.mensaje} No pude actualizar la tarjeta; recarga la página.`, k: ''};
    }
    count(answer, accepted);
  }
  if (refused && going) going.ok = false;
  layout();
}
// Sends the due decisions when no request is on its way, and lets a waiting link go once all are answered yes.
function pump() {
  if (wire || closed) return;
  const due = [];
  for (const item of pending) { if (!item.due) break; due.push(item); }
  if (due.length) {
    wire = due;
    refreshNotice();
    deliver(due).finally(() => { wire = null; refreshNotice(); pump(); });
  } else if (going && !pending.length) {
    if (going.ok) location.href = going.href;
    else going = null;
  }
}

// The decision exists from the gesture on: it waits for its 8 s and the pagehide send from this line, and the
// card's flight is only how it looks.
function leave(card, d, extra) {
  if (going || closed || card !== top()) return;
  card.dataset.leaving = d;
  hinted = true;
  try { localStorage.setItem(HINT_KEY, '1'); } catch (e) { /* private mode: the hint just shows again */ }
  const item = {card, d, extra, id: newId(), due: false, timer: 0, flight: 0};
  item.timer = setTimeout(() => { item.due = true; refreshNotice(); pump(); }, Number(deck.dataset.wait));
  pending.push(item);
  const hadGate = !gate.hidden;
  closeGate(); clearNote(card);
  if (hadGate) deck.focus({preventScroll: true});
  if (reduced()) card.remove();
  else {
    const dx = {aplicar: 1, descartar: -1, despues: 0}[d], dy = d === 'despues' ? -1 : 0;
    card.classList.remove('dragging');
    card.style.transform = `translate(${dx * innerWidth}px, ${dy * innerHeight}px)`;
    card.style.opacity = '0';
    item.flight = setTimeout(() => card.remove(), 250);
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
  if (last()) {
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
  const item = last();
  if (!item) return;
  pending.pop();
  clearTimeout(item.timer); clearTimeout(item.flight);
  bring(item.card, '', item.d);
  clearNote(item.card);
  info = last() ? info : {text: 'Deshecho.', k: ''};
  refreshNotice();
}

deck.querySelectorAll('[data-act]').forEach(b => b.addEventListener('click', () => decide(b.dataset.act)));
undoBtn.addEventListener('click', undoLast);
whySel.addEventListener('change', () => { const newest = last(); if (newest) newest.extra.razon = whySel.value; });
// The keys work at page level while no field has focus, never from the menu, a dialog or an open question, and one
// press is one decision. A field keeps its arrows for the cursor.
document.addEventListener('keydown', e => {
  if (e.defaultPrevented || e.repeat || e.metaKey || e.ctrlKey || e.altKey || e.shiftKey) return;
  const t = e.target;
  if (t instanceof Element && t.closest('input,select,textarea,[contenteditable]')) return;
  if (!gate.hidden || document.querySelector('dialog[open]')) return;
  const act = {ArrowRight: 'aplicar', ArrowLeft: 'descartar', ArrowUp: 'despues'}[e.key];
  if (act) { e.preventDefault(); decide(act); }
  else if (e.key === 'z' || e.key === 'Z') { e.preventDefault(); undoLast(); }
});
// A trackpad's sideways scroll is how WebKit goes back a page: here it decides nothing and goes nowhere.
deck.addEventListener('wheel', e => { if (Math.abs(e.deltaX) > Math.abs(e.deltaY)) e.preventDefault(); }, {passive: false});
// The page is going and can wait for no answer: every decision not yet answered, the ones on their way included, goes
// out now as one keepalive request in the order chosen, which the server decides in that order. One on its way that
// arrives as well, before or after, is answered from its receipt (the same `envio`), so none is decided twice.
addEventListener('pagehide', () => {
  if (closed) return;
  closed = true;
  pending.forEach(item => clearTimeout(item.timer));
  if (pending.length) request(pending, true).catch(() => {});
});
// Hunter's own window takes no page away when it quits, so pagehide never runs, and whatever the app still has on its
// way ends with it. Before it quits, or stops the server for an update, it calls this and waits for the server's
// answer: as at pagehide, every decision not yet answered goes now as one request in the order chosen, the ones on
// their way included, and the deck takes no decision after it.
window.hunterBeforeQuit = async () => {
  if (closed) return;
  closed = true;
  cancelDrag();
  pending.forEach(item => clearTimeout(item.timer));
  if (pending.length) await request(pending, false).catch(() => {});
};
// A page kept by the browser's back button has a stale deck and a navigation flag left over: start from the server's.
addEventListener('pageshow', e => { if (e.persisted) location.reload(); });
// Going to another page of Hunter first lets what waits (and what is on its way) reach the server, so the next
// page never offers again what was just decided.
document.addEventListener('click', e => {
  const a = e.target.closest && e.target.closest('a[href]');
  if (!a || e.defaultPrevented || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey || a.target
      || a.origin !== location.origin || !pending.length) return;
  // Only a jump to a place in this same page keeps the page; a link to its own address is a reload.
  if (a.hash && a.pathname + a.search === location.pathname + location.search) return;
  e.preventDefault();
  if (going) return;  // one navigation at a time: a second click waits for the first to settle, never races it
  // The place clicked is read now, and no decision is taken while the answers are awaited: the page that follows
  // must be the one the person asked for, after exactly what was shown.
  going = {href: a.href, ok: true};
  cancelDrag();  // a card being dragged goes back where it was: nothing is decided while the answers are awaited
  pending.forEach(item => { clearTimeout(item.timer); item.due = true; });
  refreshNotice();
  pump();
});

let drag = null;
function cancelDrag() { if (drag) { spring(drag.card); drag = null; } }
stage.addEventListener('pointerdown', e => {
  if (going) return;
  if (drag) { if (e.pointerId !== drag.id) cancelDrag(); return; }  // a second finger ends the drag of the first
  const card = e.target.closest('.deck-card');
  if (!card || card !== top() || e.button > 0 || e.target.closest('summary,a,button,input,select,label,.deck-form,.criteria')) return;
  drag = {id: e.pointerId, card, x: e.clientX, y: e.clientY, dx: 0, dy: 0, path: [{x: e.clientX, y: e.clientY, t: e.timeStamp}]};
  card.setPointerCapture(e.pointerId);
  card.classList.add('dragging');
});
stage.addEventListener('pointermove', e => {
  if (!drag || e.pointerId !== drag.id) return;
  if (drag.card !== top()) return cancelDrag();
  drag.dx = e.clientX - drag.x; drag.dy = e.clientY - drag.y;
  drag.path.push({x: e.clientX, y: e.clientY, t: e.timeStamp});
  if (drag.path.length > 10) drag.path.shift();
  const side = Math.abs(drag.dx) >= Math.abs(drag.dy);
  drag.card.style.transform = `translate(${drag.dx}px, ${Math.min(drag.dy, 0)}px) rotate(${drag.dx / 25}deg)`;
  const lit = (name, v) => { drag.card.querySelector('.deck-stamp.' + name).style.opacity = String(Math.max(0, Math.min(1, v / 100))); };
  lit('go', side ? drag.dx : 0); lit('no', side ? -drag.dx : 0); lit('up', side ? 0 : -drag.dy);
});
stage.addEventListener('pointerup', e => {
  if (!drag || e.pointerId !== drag.id) return;
  const {card, x, y, path} = drag;
  const dx = e.clientX - x, dy = e.clientY - y;
  drag = null;
  if (card !== top()) return spring(card);
  const now = e.timeStamp;
  const samples = path.concat([{x: e.clientX, y: e.clientY, t: now}]).filter(p => now - p.t <= 150);
  const first = samples[0], lastPoint = samples[samples.length - 1];
  const dt = lastPoint.t - first.t;
  const vx = dt > 0 ? (lastPoint.x - first.x) / dt : 0, vy = dt > 0 ? (lastPoint.y - first.y) / dt : 0;
  const far = Math.min(120, card.offsetWidth / 3), side = Math.abs(dx) >= Math.abs(dy);
  const MIN_FLICK = 24, SPEED = 0.5;
  let d = '';
  if (side) {
    const fast = vx * Math.sign(dx) >= SPEED;
    if (dx > far || (dx > MIN_FLICK && fast)) d = 'aplicar';
    else if (dx < -far || (dx < -MIN_FLICK && fast)) d = 'descartar';
  } else if (dy < -far || (dy < -MIN_FLICK && -vy >= SPEED)) {
    d = 'despues';
  }
  if (!d) return spring(card);
  if (d === 'aplicar' && gated(card)) { spring(card); return askBefore(card); }
  leave(card, d, {});
});
stage.addEventListener('pointercancel', e => { if (drag && e.pointerId === drag.id) cancelDrag(); });
layout();
})();
"""

CASE_SCRIPT = r"""
(() => {
// The case in Todas and the role page decide in place with the deck's notice and the same ordered `lote`: the form
// is still `_gate`'s, the script hides it for the 8 s wait, removes the row with a short exit, and restores both on
// undo or refusal. A server refusal is the only gate that matters; the checks here only spare a round trip.
const roots = [...document.querySelectorAll('[data-disp]')];
if (!roots.length) return;
const VERB = {aplicar: 'Postular', descartar: 'Descartada', despues: 'En 7 días'};
const reduced = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
const newId = () => (crypto.randomUUID ? crypto.randomUUID() : String(Date.now()) + Math.random());
const states = [];
const pending = [];
let wire = null, going = null, closed = false;

function bump(href, delta) {
  document.querySelectorAll(`a[href="${href}"] .n`).forEach(n => { n.textContent = String(Math.max(0, Number(n.textContent) + delta)); });
}
function count(answer, accepted) {
  ['/decidir?vista=nuevas', '/decidir?vista=todas', '/decidir'].forEach(h => bump(h, -accepted));
  document.querySelectorAll('a[href="/proceso"] .n').forEach(n => { n.textContent = String(answer.en_marcha); });
}
const newest = st => { const item = pending.filter(p => p.st === st).pop(); return item && !item.due ? item : null; };

function nota(st, text) {
  if (!st.msg) {
    st.msg = document.createElement('p'); st.msg.className = 'warn deck-msg'; st.msg.setAttribute('role', 'alert');
    st.notice.parentElement.append(st.msg);
  }
  st.msg.textContent = text;
}
function clearMsg(st) { if (st.msg) { st.msg.remove(); st.msg = null; } }

function refresh() {
  for (const st of states) {
    const top = newest(st), parts = [];
    if (st.warn) parts.push(st.warn.text);
    if (top) parts.push(`${VERB[top.d]}: ${st.name}.`);
    else if (pending.some(p => p.st === st)) parts.push('Registrando…');
    else if (st.info && !st.warn) parts.push(st.info.text);
    st.say.textContent = parts.join(' ') + ' ';
    st.undo.hidden = !top;
    st.why.hidden = !top || top.d !== 'descartar';
    if (top) st.whySel.value = top.extra.razon || '';
    const k = top ? (top.d === 'aplicar' ? st.key : '') : (st.info && st.info.k) || '';
    st.open.hidden = !k;
    if (k) st.open.href = '/vacante?k=' + encodeURIComponent(k);
  }
}
function setRow(item) {
  const row = item.row;
  if (!row) return;
  if (reduced()) { row.hidden = true; return; }
  row.dataset.leaving = item.d;
  item.rowTimer = setTimeout(() => { if (row.dataset.leaving) row.hidden = true; }, 160);
}
function backRow(item) {
  clearTimeout(item.rowTimer);
  if (!item.row) return;
  delete item.row.dataset.leaving;
  item.row.hidden = false;
}
function hideGate(item) {
  item.hiddenBefore = [...item.st.notice.parentElement.children].filter(el => el !== item.st.notice && el.tagName !== 'H2'
    && (el.compareDocumentPosition(item.st.notice) & Node.DOCUMENT_POSITION_FOLLOWING));
  item.hiddenBefore.forEach(el => { el.hidden = true; });
}
function showGate(item) { item.hiddenBefore.forEach(el => { el.hidden = false; }); }

function request(items, keepalive) {
  const lote = JSON.stringify(items.map(item => {
    const entry = {r: item.st.ref, d: item.d, envio: item.id};
    Object.entries(item.extra).forEach(([k, v]) => { if (v) entry[k] = v; });
    return entry;
  })).replace(/[%&+;]/g, c => '%' + c.charCodeAt(0).toString(16).toUpperCase());
  return fetch('/disposicion', {method: 'POST', keepalive, credentials: 'same-origin',
    headers: {Accept: 'application/json', 'Content-Type': 'application/x-www-form-urlencoded;charset=UTF-8'},
    body: 'csrf=' + encodeURIComponent(items[0].st.csrf) + '&lote=' + lote});
}
async function ask(items) {
  try {
    const answer = await (await request(items, false)).json();
    return Array.isArray(answer.resultados) && answer.resultados.length === items.length ? answer : null;
  } catch (e) { return null; }
}
async function deliver(items) {
  const answer = await ask(items) || await ask(items);
  items.forEach(item => { pending.splice(pending.indexOf(item), 1); clearTimeout(item.timer); });
  let accepted = 0, refused = !answer;
  if (!answer) {
    items.forEach(item => { item.st.warn = {text: 'No pude confirmar que Hunter registró la última decisión. Recarga la página para ver cómo quedó.', k: ''}; });
  } else {
    for (const [i, item] of items.entries()) {
      const said = answer.resultados[i], st = item.st;
      if (said.ok) {
        accepted++;
        st.warn = null;
        st.info = {text: said.mensaje, k: item.d === 'aplicar' ? st.key : ''};
        continue;
      }
      refused = true;
      showGate(item);
      backRow(item);
      st.info = null;
      nota(st, said.mensaje);
    }
    count(answer, accepted);
  }
  if (refused && going) going.ok = false;
  refresh();
}
function pump() {
  if (wire || closed) return;
  const due = [];
  for (const item of pending) { if (!item.due) break; due.push(item); }
  if (due.length) {
    wire = due;
    refresh();
    deliver(due).finally(() => { wire = null; refresh(); pump(); });
  } else if (going && !pending.length) {
    if (going.ok) location.href = going.href;
    else going = null;
  }
}
function leave(st, d, extra) {
  if (going || closed) return;
  const item = {st, d, extra, id: newId(), due: false, timer: 0, row: st.row, hiddenBefore: [], rowTimer: 0};
  hideGate(item);
  clearMsg(st);
  pending.push(item);
  setRow(item);
  item.timer = setTimeout(() => { item.due = true; refresh(); pump(); }, Number(st.root.dataset.wait || 8000));
  refresh();
}
function undoLast(st) {
  const item = newest(st);
  if (!item) return;
  pending.splice(pending.indexOf(item), 1);
  clearTimeout(item.timer);
  showGate(item);
  backRow(item);
  clearMsg(st);
  st.info = pending.some(p => p.st === st) ? st.info : {text: 'Deshecho.', k: ''};
  refresh();
}
function decide(st, d) {
  if (going || closed) return;
  clearMsg(st);
  const f = st.form;
  const motivo = f.querySelector('input[name=motivo]');
  const same = f.querySelector('input[name=misma_empresa]');
  if (d === 'aplicar' && motivo && !motivo.value.trim()) {
    nota(st, 'Escribe la razón de una línea para postular con tu referencia.'); motivo.focus(); return;
  }
  if (d === 'aplicar' && same && !same.checked) {
    nota(st, 'Marca «Sí, postular también a esta» para seguir.'); same.focus(); return;
  }
  leave(st, d, {motivo: d === 'aplicar' && motivo ? motivo.value : '', misma_empresa: d === 'aplicar' && same ? '1' : ''});
}

for (const root of roots) {
  const form = root.querySelector('form[action="/disposicion"]');
  const notice = root.querySelector('.deck-notice');
  if (!form || !notice) continue;
  const csrf = form.elements.csrf ? form.elements.csrf.value : '';
  const st = {root, form, notice, csrf, ref: root.dataset.ref, key: root.dataset.k, name: root.dataset.name || '',
    say: notice.querySelector('.deck-say'),
    undo: notice.querySelector('[data-undo]'), why: notice.querySelector('.deck-why'),
    whySel: notice.querySelector('.deck-why select'), open: notice.querySelector('.deck-open'),
    info: null, warn: null, msg: null, row: null};
  try {
    st.row = [...document.querySelectorAll('a[data-row]')].find(a =>
      new URL(a.href, location.href).searchParams.get('caso') === st.key) || null;
  } catch (e) { st.row = null; }
  states.push(st);
  root.addEventListener('click', e => {
    const b = e.target.closest('button[name=d]');
    if (!b || !form.contains(b)) return;
    e.preventDefault();
    decide(st, b.value);
  });
  root.addEventListener('submit', e => {
    if (e.target !== form) return;
    e.preventDefault();
    const b = e.submitter;
    if (b && b.name === 'd') decide(st, b.value);
  });
  st.undo.addEventListener('click', () => undoLast(st));
  st.whySel.addEventListener('change', () => { const item = newest(st); if (item) item.extra.razon = st.whySel.value; });
}

addEventListener('pagehide', () => {
  if (closed) return;
  closed = true;
  pending.forEach(item => clearTimeout(item.timer));
  if (pending.length) request(pending, true).catch(() => {});
});
window.hunterBeforeQuit = async () => {
  if (closed) return;
  closed = true;
  pending.forEach(item => clearTimeout(item.timer));
  if (pending.length) await request(pending, false).catch(() => {});
};
addEventListener('pageshow', e => { if (e.persisted) location.reload(); });
// The page's own row links are already handled by SHEET_SCRIPT; capture runs first so a waiting decision still
// reaches the server before the next page opens, and a refusal keeps the person here.
document.addEventListener('click', e => {
  if (!pending.length || going || e.defaultPrevented || e.button || e.metaKey || e.ctrlKey || e.shiftKey || e.altKey) return;
  const a = e.target.closest && e.target.closest('a[href]');
  if (!a || a.target || a.origin !== location.origin) return;
  if (a.hash && a.pathname + a.search === location.pathname + location.search) return;
  e.preventDefault();
  e.stopPropagation();
  going = {href: a.href, ok: true};
  pending.forEach(item => { clearTimeout(item.timer); item.due = true; });
  refresh();
  pump();
}, true);
refresh();
})();
"""
