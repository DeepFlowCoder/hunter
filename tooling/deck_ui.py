"""Nuevas as a deck: one role at a time, right to apply, left to set aside, up to see it again in 7 days.

Every decision is the existing /disposicion form (`cards_html._gate` is each card's own form, which a page without
JavaScript shows for the top card); the script only sends it as a fetch and the server keeps every gate.
`Views` in decidir_ui draws this inside Decidir.
"""
import urllib.parse
try:
    import grouping
    import workflow
    from cards_html import criteria_html, adjustments_html, gate_sentence, _gate, same_badge, short_why, verdict_head_html
    from ui_base import _e
except ImportError:  # pragma: no cover - exercised when imported as a package
    from tooling import grouping, workflow
    from tooling.cards_html import criteria_html, adjustments_html, gate_sentence, _gate, same_badge, short_why, verdict_head_html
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
    chips = []
    people = r.get("contacts") or []
    if people:
        chips.append(f"Conoces a {len(people)} · {people[0]['name']}"
                     + (f" ({people[0]['position']})" if people[0].get("position") else ""))
    chips.append({"confirmed": "Referencia confirmada", "sent": "Referencia pedida"}.get(r.get("ref_state"), ""))
    return "".join(f"<span class=chip>{_e(c)}</span>" for c in chips if c) + same_badge(r)


def card_html(r, csrf, back, profiles=()):
    """One role as a card. `data-*` is what the script needs to ask before a swipe that a gate would refuse; the
    server asks again whatever the script does."""
    res = r["result"]
    same = r.get("same")
    k = urllib.parse.quote(r["key"], safe="")
    where = " · ".join(_e(x) for x in (r.get("company"), r.get("location")) if x)
    ask = f"/mensaje?k={k}&tipo=referral" if res["recommendation"] == "CONSIDER" and r.get("ref_state") != "sent" else ""
    attrs = (f" data-k=\"{_e(r['key'])}\" data-rec={res['recommendation']} data-ref=\"{_e(r.get('ref_state') or '')}\""
             f" data-gate=\"{_e(gate_sentence(r))}\" data-ask=\"{_e(ask)}\""
             f" data-same=\"{_e(grouping.warning(same) if same else '')}\""
             f" data-name=\"{_e(' — '.join(x for x in (r.get('company'), r.get('title')) if x))}\"")
    stamps = ("<span class=\"deck-stamp go\" aria-hidden=true>Postular</span>"
              "<span class=\"deck-stamp no\" aria-hidden=true>Descartar</span>"
              "<span class=\"deck-stamp up\" aria-hidden=true>En 7 días</span>")
    chips = _chips(r)
    return (f"<article class=deck-card{attrs} aria-label=\"{_e(r.get('title') or '(sin título)')}\">{stamps}"
            f"{verdict_head_html(res, profiles)}"
            f"<h2 class=deck-title>{_e(r.get('title') or '(sin título)')}</h2>"
            f"<p class=deck-co>{where}</p>{short_why(res)}"
            + (f"<div class=chips>{chips}</div>" if chips else "")
            + f"<details class=deck-more><summary>Ver por qué</summary>{criteria_html(res)}{adjustments_html(res)}</details>"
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
    more = (f"<a class=\"btn t\" href=\"{_e(back)}\">Seguir con las siguientes</a>" if len(roles) > len(shown) else "")
    reasons = "".join(f"<option>{_e(x)}</option>" for x in workflow.DISCARD_REASONS)
    keys = ("<p class=\"hint deck-keys\">Flechas: → postular · ← descartar · ↑ en 7 días · Z deshace. "
            "Cada decisión espera 8 segundos antes de registrarse.</p>")
    return (f"<div class=deck id=deck data-wait={WAIT_MS} data-csrf=\"{_e(csrf)}\" data-back=\"{_e(back)}\">"
            f"<div class=deck-stage>{cards}</div>"
            f"<div class=deck-end>{f'<p class=done><span aria-hidden=true>✓</span> {end}</p>' if end else ''}{more}</div>"
            "<div class=deck-gate role=group aria-label=\"Antes de postular\" hidden></div>"
            "<div class=deck-bar>"
            "<button type=button data-act=descartar aria-keyshortcuts=ArrowLeft>Descartar</button>"
            "<button type=button data-act=despues aria-keyshortcuts=ArrowUp>En 7 días</button>"
            "<button type=button class=p data-act=aplicar aria-keyshortcuts=ArrowRight>Postular</button></div>"
            "<div class=deck-notice role=status aria-live=polite><span class=deck-say></span>"
            "<label class=\"hint deck-why\" hidden>Razón (opcional)<select><option value=''>Sin indicar</option>"
            f"{reasons}</select></label>"
            "<button type=button class=t data-undo hidden aria-keyshortcuts=z>Deshacer</button></div>"
            f"{keys}<script nonce=\"{nonce}\">{SCRIPT}</script></div>")


SCRIPT = r"""
(() => {
const deck = document.getElementById('deck');
if (!deck) return;
deck.classList.add('live');
const stage = deck.querySelector('.deck-stage'), gate = deck.querySelector('.deck-gate');
const say = deck.querySelector('.deck-say'), undoBtn = deck.querySelector('[data-undo]');
const why = deck.querySelector('.deck-why'), whySel = why.querySelector('select');
const end = deck.querySelector('.deck-end'), bar = deck.querySelector('.deck-bar');
const csrf = deck.dataset.csrf, back = deck.dataset.back;
const VERB = {aplicar: 'Postular', descartar: 'Descartar', despues: 'En 7 días'};
const reduced = () => matchMedia('(prefers-reduced-motion: reduce)').matches;
const waiting = [];
const top = () => stage.querySelector('.deck-card');

function layout() {
  [...stage.children].forEach((card, i) => { card.dataset.depth = i < 3 ? i : 'far'; });
  const empty = !top();
  bar.hidden = empty;
  end.classList.toggle('on', empty);
  if (empty) closeGate();
}
function closeGate() { gate.hidden = true; gate.replaceChildren(); }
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
  undoBtn.hidden = why.hidden = !last;
  if (!last) return;
  say.textContent = `${VERB[last.d]}: ${last.card.dataset.name}. `;
  why.hidden = last.d !== 'descartar';
  whySel.value = last.extra.razon || '';
}
function show(text) { say.textContent = text; undoBtn.hidden = why.hidden = true; }

function body(item) {
  const p = new URLSearchParams({csrf, k: item.card.dataset.k, d: item.d, volver: back});
  Object.entries(item.extra).forEach(([k, v]) => { if (v) p.set(k, v); });
  return p;
}
function bring(card, text) {
  reset(card);
  stage.insertBefore(card, stage.firstElementChild);
  note(card, text);
  layout();
}
async function send(item, keepalive) {
  clearTimeout(item.timer);
  const at = waiting.indexOf(item);
  if (at >= 0) waiting.splice(at, 1);
  let answer;
  try {
    const res = await fetch('/disposicion', {method: 'POST', keepalive: !!keepalive, credentials: 'same-origin',
      headers: {Accept: 'application/json', 'Content-Type': 'application/x-www-form-urlencoded'}, body: body(item)});
    answer = await res.json();
  } catch (e) {
    answer = {ok: false, mensaje: 'No se pudo registrar. Revisa que Hunter siga abierto e inténtalo de nuevo.'};
  }
  if (keepalive) return;
  if (answer.ok) { if (!waiting.length) show(answer.mensaje); else refreshNotice(); return; }
  bring(item.card, answer.mensaje);
  waiting.length ? refreshNotice() : show('Hunter no registró esa decisión.');
}

function leave(card, d, extra) {
  const dx = {aplicar: 1, descartar: -1, despues: 0}[d], dy = d === 'despues' ? -1 : 0;
  const done = () => {
    card.remove(); reset(card);
    const item = {card, d, extra, timer: 0};
    item.timer = setTimeout(() => send(item), Number(deck.dataset.wait));
    waiting.push(item);
    layout(); refreshNotice();
  };
  closeGate(); clearNote(card);
  if (reduced()) return done();
  card.classList.remove('dragging');
  card.style.transform = `translate(${dx * innerWidth}px, ${dy * innerHeight}px)`;
  card.style.opacity = '0';
  setTimeout(done, 200);
}
function spring(card) { card.classList.remove('dragging'); reset(card); }

function labelled(text, input, first) {
  const l = document.createElement('label'); l.append(first ? input : text, first ? text : input); return l;
}
// What the server would refuse or ask for, said before the card leaves; the server asks again whatever happens here.
function gated(card) {
  const {rec, same} = card.dataset;
  return rec !== 'APPLY' || !!same;
}
function askBefore(card) {
  gate.replaceChildren(); gate.hidden = false;
  const {rec, ref, same, gate: sentence, ask} = card.dataset;
  const blocked = rec === 'SKIP' || rec === 'CONSIDER' && ref !== 'confirmed';
  const msg = document.createElement('p');
  msg.className = blocked ? 'warn' : 'hint'; msg.setAttribute('role', 'alert');
  msg.textContent = rec === 'APPLY' ? same : sentence;
  gate.append(msg);
  if (blocked) {
    if (ask) { const a = document.createElement('a'); a.className = 'btn t'; a.href = ask; a.textContent = 'Pedir referencia'; gate.append(a); }
    return;
  }
  let motivo = null, again = null;
  if (rec === 'CONSIDER') {
    motivo = document.createElement('input'); motivo.maxLength = 140;
    gate.append(labelled('Razón de una línea (obligatoria; sale en la carta del domingo)', motivo, false));
  }
  if (same) {
    if (rec === 'CONSIDER') { const w = document.createElement('p'); w.className = 'warn'; w.textContent = same; gate.append(w); }
    again = document.createElement('input'); again.type = 'checkbox';
    gate.append(labelled('Sí, postular también a esta', again, true));
  }
  const go = document.createElement('button'); go.type = 'button'; go.className = 't';
  go.textContent = rec === 'CONSIDER' ? 'Postular con referencia' : 'Postular';
  go.addEventListener('click', () => {
    if (motivo && !motivo.value.trim()) { msg.textContent = 'Escribe la razón de una línea para postular bajo el umbral.'; motivo.focus(); return; }
    if (again && !again.checked) { msg.textContent = 'Marca «Sí, postular también a esta» para seguir.'; again.focus(); return; }
    leave(card, 'aplicar', {motivo: motivo ? motivo.value : '', misma_empresa: again ? '1' : ''});
  });
  gate.append(go);
  (motivo || again).focus();
}

function decide(d) {
  const card = top();
  if (!card) return;
  if (d === 'aplicar' && gated(card)) { spring(card); return askBefore(card); }
  leave(card, d, {});
}
function undo() {
  const item = waiting.pop();
  if (!item) return;
  clearTimeout(item.timer);
  reset(item.card);
  stage.insertBefore(item.card, stage.firstElementChild);
  layout(); waiting.length ? refreshNotice() : show('Deshecho.');
}

deck.querySelectorAll('[data-act]').forEach(b => b.addEventListener('click', () => decide(b.dataset.act)));
undoBtn.addEventListener('click', undo);
whySel.addEventListener('change', () => { const last = waiting[waiting.length - 1]; if (last) last.extra.razon = whySel.value; });
document.addEventListener('keydown', e => {
  if (e.defaultPrevented || e.metaKey || e.ctrlKey || e.altKey || e.shiftKey) return;
  if (e.target.closest && e.target.closest('input,select,textarea,[contenteditable]')) return;
  if (document.querySelector('dialog[open]')) return;
  const act = {ArrowRight: 'aplicar', ArrowLeft: 'descartar', ArrowUp: 'despues'}[e.key];
  if (act) { e.preventDefault(); decide(act); }
  else if (e.key === 'z' || e.key === 'Z') { e.preventDefault(); undo(); }
  else if (e.key === 'Escape' && !gate.hidden) closeGate();
});
// A trackpad's sideways scroll is how WebKit goes back a page: here it decides nothing and goes nowhere.
deck.addEventListener('wheel', e => { if (Math.abs(e.deltaX) > Math.abs(e.deltaY)) e.preventDefault(); }, {passive: false});
addEventListener('pagehide', () => waiting.slice().forEach(item => send(item, true)));

let drag = null;
stage.addEventListener('pointerdown', e => {
  const card = e.target.closest('.deck-card');
  if (!card || card !== top() || e.button > 0 || e.target.closest('summary,a,button,input,select,label,.deck-form,.criteria')) return;
  drag = {card, x: e.clientX, y: e.clientY, dx: 0, dy: 0};
  card.setPointerCapture(e.pointerId);
  card.classList.add('dragging');
});
stage.addEventListener('pointermove', e => {
  if (!drag) return;
  drag.dx = e.clientX - drag.x; drag.dy = Math.min(e.clientY - drag.y, 0);
  const side = Math.abs(drag.dx) >= Math.abs(drag.dy);
  drag.card.style.transform = `translate(${drag.dx}px, ${drag.dy}px) rotate(${drag.dx / 25}deg)`;
  const lit = (name, v) => { drag.card.querySelector('.deck-stamp.' + name).style.opacity = String(Math.max(0, Math.min(1, v / 100))); };
  lit('go', side ? drag.dx : 0); lit('no', side ? -drag.dx : 0); lit('up', side ? 0 : -drag.dy);
});
function release() {
  if (!drag) return;
  const {card, dx, dy} = drag;
  drag = null;
  const far = Math.min(120, card.offsetWidth / 3), side = Math.abs(dx) >= Math.abs(dy);
  const d = side ? (dx > far ? 'aplicar' : dx < -far ? 'descartar' : '') : (-dy > far ? 'despues' : '');
  if (!d) return spring(card);
  if (d === 'aplicar' && gated(card)) { spring(card); return askBefore(card); }
  leave(card, d, {});
}
stage.addEventListener('pointerup', release);
stage.addEventListener('pointercancel', () => { if (drag) { const c = drag.card; drag = null; spring(c); } });
layout();
})();
"""
