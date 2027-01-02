"""Preparando in Panorama, in groups by the next step: «Abiertas», «Listas para abrir», «Por aprobar», «Sin preparar» and
«Sin página oficial».

The person ticks roles in «Listas para abrir» and «Abrir y llenar N» starts the work-ahead run (tooling/adelanto.py): Hunter
fills their forms one at a time in a window behind, up to `adelanto.MAX` windows at once, and stops on Review (Workday) or says «lista» once a single-page form is filled. «Abiertas»
says which one is filling, how many are done and how long each takes; a row whose send button the person pressed asks
«¿La enviaste?». «Sin preparar» roles are written by the existing reviewed batch («Preparar N»). A role is ready only when its
CV and note come from the model chosen today (`modelo_borrador`); otherwise it goes back to «Sin preparar» to be redone.
Nothing here sends, presses Submit, calls a model or reads a key: a page view only reads what Hunter already saved.
"""
import re
import time
import urllib.parse
from typing import Any

from tooling import (adelanto, caso, modelo_borrador, panorama, por_enviar_ui, portales, pregunta_envio, prefill, providers, rutas,
                     second_reader, ui_text)
from tooling.decision_cards_html import UNDO_MS
from tooling.ui_base import _e, _hidden, fill_here_html

BACK = "/?carril=panorama&etapa=1"
# What happens to a role whose saved CV or note came from another model than today's choice: «rehacer» sends it back to
# «Sin preparar» (the earlier draft stays until the new one is approved); «avisar» leaves it ready with its line.
MODELO_MENOR = "rehacer"
GROUPS = (("abiertas", "Abiertas"), ("lista", "Listas para abrir"), ("aprobar", "Por aprobar"), ("sin_preparar", "Sin preparar"),
          ("sin_pagina", "Sin página oficial"))
NO_PAGE_LINE = "Hunter no adivina su dirección: ábrela tú desde su caso."
MAC_LINE = "Sus formularios se abren en la ventana de Hunter, en tu Mac."
MAC_PREPARE_LINE = "Para elegir cuáles preparar, abre Hunter en tu Mac."
START = "Hunter llena {n} detrás, una a la vez. Sigue con lo tuyo: aquí ves cuál va y cuánto lleva."
# (chip, tone) of a role in «Abiertas» by the word its window gave (`adelanto.WORDS`); None takes the sentence of
# `por_enviar_ui.AHEAD_LINES` as a warning chip.
CHIPS = {"cola": ("En fila", "ok"), "trabajando": ("Hunter la llena detrás", "ok"),
         "revision": ("En Revisión: falta tu Submit", "ok"), "lista": ("Llena: falta tu Submit", "ok")}
FILLING, WAITING = ("trabajando",), ("revision", "lista", "preguntas", "entrar", "detenida", "sin_noticias", "tuya")


def _minutes(seconds, near=False):
    n = round(seconds / 60) if near else int(seconds // 60)
    return "menos de 1 min" if n < 1 and not near else f"{max(n, 1)} min"


def ending_line(ended):
    """«Hunter terminó de llenar: 4 esperan tu Submit y 1 tiene preguntas para ti.» from `Adelanto.ending`."""
    parts = []
    if ended["revision"]:
        parts.append(f'{ended["revision"]} {"espera" if ended["revision"] == 1 else "esperan"} tu Submit')
    if ended["preguntas"]:
        parts.append(f'{ended["preguntas"]} {"tiene" if ended["preguntas"] == 1 else "tienen"} preguntas para ti')
    return "Hunter terminó de llenar" + (": " + " y ".join(parts) + "." if parts else ".")


class Views:
    form: Any = None  # formulario_ui.Views, set by app.make_handler: its `visits` say which windows the person opened by hand

    def routes(self):
        return [rutas.Route("POST", "/por-enviar/elegidas", self.choose)]

    def __init__(self, app, por_enviar, clock=time.monotonic):
        self.app, self.pe, self.clock = app, por_enviar, clock

    # ---------- what each role needs ----------
    def _host_saved(self, row):
        try:
            return bool(portales.saved(portales.company_host(prefill.apply_url(row) or "")))
        except (ValueError, OSError):
            return False

    def _asks(self, h, row):
        return (row["key"] not in (h.sess.get("todavia") or ())
                and pregunta_envio.asks(row, getattr(self.form, "visits", None), h.sid))

    def _opened(self, h, rows, quiet=False):
        """The session's roles whose window Hunter opened, still in Preparando, in the order chosen. A role whose window is gone
        (closed, or never opened) leaves them unless it asks «¿La enviaste?»; the status line names it once."""
        by_key = {r["key"]: r for r in rows}
        kept, say = [], []
        for key in h.sess.get("elegidas") or []:
            row = by_key.get(key)
            state = self.app.adelanto.state(key)
            if row is None:
                continue
            if quiet:
                kept.append(key)
            elif state and state[0] in adelanto.GONE and not self._asks(h, row):
                say.append(f'{state[0] == "no_abrio" and "Hunter no pudo abrir la página de" or "La ventana de"} '
                           f'{row.get("company")}{"" if state[0] == "no_abrio" else " ya no está abierta"}: volvió a «Listas para abrir».')
                continue
            kept.append(key)
        if not quiet:
            h.sess["elegidas"] = kept
        return kept, say

    def panel(self, h, keys, quiet=False):
        """What Preparando's list needs for the roles `keys` (the points of the stage), read once per page:
        {"rows": {key: info}, "groups": {group: [keys]}, "mac", "run", "say", "live", "batch"}. `info` has the group, its
        chip, the lines under the row and its one control. A role no longer in Preparando gets no entry."""
        pe, run = self.pe, self.app.adelanto
        rows = [r for r in (pe.find_row(k) for k in keys) if r and r.get("status") in prefill.PREPARING]
        mac = h.sess.get("via") != "phone"
        opened, say = self._opened(h, rows, quiet)
        lote = h.sess.get("lote") or {}
        writing = bool(lote.get("running"))
        current = (lote.get("current") or (None, 0))
        infos, live = {}, False
        for row, kind, label, draft in pe.split_states(h, rows):
            key = row["key"]
            info = {"group": "", "chip": "", "tone": "warn", "lines": [], "control": "", "pick": False, "state": "", "time": "",
                    "status": row["status"], "system": ""}
            infos[key] = info
            systems = pe.form_systems(row)
            info["system"] = por_enviar_ui.SYSTEMS.get(systems[0], systems[0].capitalize()) if systems else ""
            if key in opened and kind == "ready":
                live |= self._open_row(h, row, info)
            elif key in (lote.get("order") or ()) and writing and key not in (lote.get("results") or {}):
                first = next(iter(lote["snapshots"].get(key) or {}), "nota")
                info.update(group="sin_preparar", state="escribiendo")
                if current[0] == key:
                    info.update(chip=f'{second_reader.credit(caso.USE[first])} la está redactando', tone="ok",
                                time=f'lleva {_minutes(self.clock() - current[1])}')
                else:
                    info.update(chip="En fila para escribirse", tone="ok", state="fila-escribir")
                live = True
            elif kind == "nopage":
                info.update(group="sin_pagina", chip="Sin página oficial", lines=[NO_PAGE_LINE])
            elif kind == "draft":
                if draft == "review":
                    info.update(group="aprobar", chip="Falta aprobar", control="review", href=f"/borrador?k={urllib.parse.quote(key, safe='')}")
                else:
                    failed = pe.run_state(h, row, "nota") or pe.run_state(h, row, "cv")
                    info.update(group="sin_preparar", chip="No se pudo redactar" if failed and failed[1] == "failed" else "Falta tu nota y tu CV",
                                lines=[failed[0]] if failed and failed[1] == "failed" else [], pick=mac)
            else:
                lines = modelo_borrador.check(row, pe.score)
                if pe.cv_state(h, row)[1] == "review":
                    info.update(group="aprobar", chip="Falta aprobar el CV", control="review", href=f"/cv?k={urllib.parse.quote(key, safe='')}")
                elif lines and MODELO_MENOR == "rehacer":
                    info.update(group="sin_preparar", chip="Falta rehacerla", lines=list(lines.values()), pick=mac)
                else:
                    info.update(group="lista", chip="Lista para abrir", tone="ok", lines=list(lines.values()), pick=mac)
        opened = [k for k in opened if infos.get(k, {}).get("group") == "abiertas"]
        if not quiet:
            end = run.ending(h.sid)
            if end:
                say.append(ending_line(end))
            if lote and not writing and lote.get("results") and not lote.get("told"):
                lote["told"] = True
                say.append("Hunter terminó de escribir: los borradores están en «Por aprobar».")
            say += h.sess.pop("prep_say", [])
        return {"rows": infos, "opened": opened, "mac": mac, "say": say, "live": live, "batch": writing,
                "ahead": mac and run.waiting(), "run": self._run_line(run.summary()), "models": self._models(),
                "stop": any(infos[k]["state"] in ("cola", "al_abrir") for k in opened)}

    def _open_row(self, h, row, info):
        """Fills `info` of a chosen role by its window's word. -> whether Hunter is still working on it."""
        key, run = row["key"], self.app.adelanto
        state = run.state(key)
        age = run.age(key)
        word, n = state if state else ("al_abrir", 0)
        info.update(group="abiertas", state=word)
        window = "window"
        if self._asks(h, row):
            info.update(chip="¿La enviaste?", control="ask", state="vista")
            return False
        if word == "al_abrir":
            info.update(chip="En fila: se llena cuando la abras", tone="ok", control="open")
            return False
        if word in CHIPS:
            info["chip"], info["tone"] = CHIPS[word]
        else:
            info["chip"] = por_enviar_ui.ahead_text(row, word, n)
            if word == "preguntas":
                info["chip"] = f'{ui_text.n(n, "pregunta", "preguntas")} por contestar'
        info["control"] = "" if word == "cola" else window
        if word == "trabajando" and age:
            info["time"] = f"lleva {_minutes(age[0])}"
        elif word in WAITING and age:
            info["time"] = f"hace {_minutes(age[1])}"
        if word in ("cola", "trabajando") and self._host_saved(row):
            info["lines"].append("puede pedir tu Touch ID")
        return word in ("cola", "trabajando")

    def _run_line(self, summary):
        if not summary or not (summary["queued"] or summary["working"]):
            return None
        working = self.pe.find_row(summary["working"]) if summary["working"] else None
        text = f'Hunter llenó {summary["done"]} de {summary["total"]}.'
        if working:
            queued = summary["queued"]
            text += f' Llena ahora {working.get("company")}' + (f'; {queued} {"espera" if queued == 1 else "esperan"} en fila.' if queued else ".")
        if summary["took"] is not None and summary["done"]:
            text += f' Las anteriores tardaron cerca de {_minutes(summary["took"], near=True)} cada una.'
        return {"text": text, "done": summary["done"], "total": summary["total"]}

    @staticmethod
    def _models():
        cv, note = (second_reader.selection(use)["model"] for use in ("cv", "borradores"))
        return providers.model_name(cv), providers.model_name(note)

    # ---------- the press ----------
    def choose(self, h, form):
        """Each group's button: `accion` is abrir (Hunter's window on the Mac only), preparar, detener or todavia."""
        back = h._back(form, BACK)
        back = back if back.startswith("/?carril=panorama") else BACK
        accion, pe, run = form.get("accion", ""), self.pe, self.app.adelanto
        numbered = [(re.fullmatch(r"k(\d{1,4})", n), v) for n, v in form.items()]
        picked = [v for _, v in sorted((int(m[1]), v) for m, v in numbered if m and v)]
        prep = self.panel(h, [r["key"] for r in pe.roles()], quiet=True)
        if accion == "detener":
            run.stop()
            h.sess["elegidas"] = [k for k in h.sess.get("elegidas") or [] if run.state(k) is not None]
            h._flash("ok", "Detuve la fila: las ventanas que ya están abiertas siguen como están.")
        elif accion == "todavia":
            asked = h.sess.setdefault("todavia", [])
            asked += [k for k in picked if k not in asked]
        elif accion == "abrir":
            if h.sess.get("via") == "phone":
                h._flash("err", MAC_LINE)
                return h._redirect(back)
            keys = [k for k in picked if prep["rows"].get(k, {}).get("group") == "lista"]
            if not keys:
                h._flash("err", "Marca la casilla de las que quieres abrir.")
                return h._redirect(back)
            h.sess["elegidas"] = [*(h.sess.get("elegidas") or []), *(k for k in keys if k not in (h.sess.get("elegidas") or []))]
            taken = run.start([k for k in keys if adelanto.takes(pe.find_row(k))], h.sid)
            h._flash("ok", START.format(n=taken) if taken else
                     "Hunter abrirá cada formulario cuando lo abras tú: quedan en «Abiertas».")
        elif accion == "preparar":
            if h.sess.get("via") == "phone":
                h._flash("err", MAC_PREPARE_LINE)
                return h._redirect(back)
            keys = [k for k in picked if prep["rows"].get(k, {}).get("pick") and prep["rows"][k]["group"] == "sin_preparar"]
            if not keys:
                h._flash("err", "Marca la casilla de las que quieres preparar.")
                return h._redirect(back)
            h.sess["preparadas"] = keys
            return pe.review(h, {"preparadas": "1"})
        h._redirect(back)

    def closed(self, h, key):
        """Hunter's window closed the form window of `key` (it loads the role's case at step 3): a chosen role that asks
        «¿La enviaste?» keeps asking; any other returns to «Listas para abrir». -> the address to go to, or None."""
        row = self.pe.find_row(key)
        if row is None or key not in (h.sess.get("elegidas") or ()):
            return None
        if not self._asks(h, row):
            self.app.adelanto.close(key)
            h.sess["elegidas"] = [k for k in h.sess["elegidas"] if k != key]
            h.sess.setdefault("prep_say", []).append(
                f'Cerraste la ventana de {row.get("company")} sin pulsar Submit: volvió a «Listas para abrir».')
        return BACK + "&foco=" + urllib.parse.quote(key, safe="")


# ---------- drawing ----------
def _pick(i, p, info, ticked=False):
    name = f'{p["company"]} · {p["title"]}'
    if not info["pick"]:
        return "<span class=pn-pick aria-hidden=true></span>"
    return (f'<label class=pn-pick><input type=checkbox name="k{i}" value="{_e(p["key"])}"{" checked" if ticked else ""}>'
            f'<span class=pn-pick-t>Elegir {_e(name)}</span></label>')


def _control(p, info, csrf, back):
    key = p["key"]
    kind = info["control"]
    if kind == "review":
        return f'<a class="btn t" href="{_e(info["href"])}">Revisar</a>'
    if kind == "window":
        return fill_here_html(key, "", compact=True, label="Ver su ventana")
    if kind == "open":
        return fill_here_html(key, "", compact=True, label="Abrir y llenar")
    if kind == "ask":
        say = f'Marcada como enviada: {p["company"]}.'
        yes = (f'<form method=post action=/etapa data-undo={UNDO_MS} data-say="{_e(say)}">'
               f'{_hidden(csrf, k=key, etapa="Applied", actual=info["status"], volver=back)}<button class=t>Sí, la envié</button></form>')
        no = (f'<form method=post action=/por-enviar/elegidas>{_hidden(csrf, k0=key, accion="todavia", volver=back)}'
              '<button class=t>Todavía no</button></form>')
        return f'<div class="acts pn-ask">{yes}{no}</div>'
    return ""


def _row(p, i, info, csrf, back, link, ticked):
    sub_system = info["system"]
    acts = [f'<span class="chip is-{info["tone"]}">{_e(info["chip"])}</span>'] if info["chip"] else []
    acts += [f'<span class=pn-line>{_e(x)}</span>' for x in info["lines"]]
    if info["time"]:
        acts.append(f'<span class=pn-line data-time>{_e(info["time"])}</span>')
    acts.append(_control(p, info, csrf, back))
    return (f'<li class=pn-prep data-k="{_e(p["key"])}" data-state="{_e(info["state"] or info["group"])}">{_pick(i, p, info, ticked)}'
            f'{link(p, sub_system)}<div class=pn-acts>{"".join(acts)}</div></li>')


def _section(group, title, items, prep, csrf, back, mac):
    """One group: its heading with the count, its one action and its rows (a fold past `panorama.LISTED`)."""
    if group == "abiertas":
        line = prep["run"]
        head_extra = (f'<p class=pn-run>{_e(line["text"])}</p><progress value={line["done"]} max={line["total"]}></progress>'
                      if line else "")
        stop = (f'<form method=post action=/por-enviar/elegidas>{_hidden(csrf, accion="detener", volver=back)}'
                '<button class="btn t">Detener la fila</button></form>' if prep["stop"] else "")
        return _wrap(group, title, len(items), stop, head_extra, items, wrapform=False)
    if group == "lista":
        cv, note = prep["models"]
        other = any("hoy usas" in x or "variante" in x for _, _, info in items for x in info["lines"])
        text = f"CV con {cv} y nota con {note}, los modelos que tienes elegidos" + (", salvo donde la fila dice otra cosa." if other else ".")
        button = ('<button class="btn p" name=accion value=abrir data-solo-ventana data-base="Abrir y llenar">Abrir y llenar</button>'
                  if mac else "")
        head = f'<p class=hint>{_e(text)}</p>' + ("" if mac else f'<p class=hint>{_e(MAC_LINE)}</p>')
        return _wrap(group, title, len(items), button, head, items, wrapform=mac, csrf=csrf, back=back, selectall=mac)
    if group == "sin_preparar":
        cv, note = prep["models"]
        head = f'<p class=hint>{_e(cv)} escribe el CV y {_e(note)} la nota. Antes de gastar ves el texto, quién lo recibe y el costo.</p>'
        button = '<button class=t name=accion value=preparar data-base="Preparar">Preparar</button>' if mac else ""
        head += "" if mac else f'<p class=hint>{_e(MAC_PREPARE_LINE)}</p>'
        return _wrap(group, title, len(items), button, head, items, wrapform=mac, csrf=csrf, back=back, selectall=mac)
    head = f'<p class=hint>{_e(NO_PAGE_LINE)}</p>' if group == "sin_pagina" else ""
    return _wrap(group, title, len(items), "", head, items, wrapform=False)


def _wrap(group, title, count, action, head, items, wrapform, csrf="", back="", selectall=False):
    shown, rest = items[:panorama.LISTED], items[panorama.LISTED:]
    body = "".join(x[1] for x in shown)
    if rest:
        body += (f'<li class=fold><details><summary>Ver {len(rest)} más</summary><ul class=plist>'
                 f'{"".join(x[1] for x in rest)}</ul></details></li>')
    every = ('<label class=pn-all data-all hidden><input type=checkbox> <span>Elegir todas</span></label>' if selectall else "")
    top = (f'<div class=pn-ghead><h3 id="pn-g-{group}">{_e(title)} <span class=pn-count>· {count}</span></h3>{every}{action}</div>{head}')
    inner = f'{top}<ul class=plist>{body}</ul>'
    if wrapform:
        inner = f'<form method=post action=/por-enviar/elegidas>{_hidden(csrf, volver=back)}{inner}</form>'
    return (f'<section class=pn-group data-group={group} aria-labelledby="pn-g-{group}">{inner}</section>')


def groups_html(found, prep, csrf, back, link):
    """The five groups for the points `found` (search already applied), or "" when none of them is a role of Preparando.
    `link(p, system)` draws the row's link to its case."""
    if not any(p["key"] in prep["rows"] for p in found):
        return ""
    number = {p["key"]: i for i, p in enumerate(found)}
    by = {p["key"]: p for p in found}
    out = []
    for group, title in GROUPS:
        keys = prep["opened"] if group == "abiertas" else [p["key"] for p in found if prep["rows"].get(p["key"], {}).get("group") == group]
        items = [(by[k], _row(by[k], number[k], prep["rows"][k], csrf, back, link, False), prep["rows"][k]) for k in keys if k in by]
        if not items:
            continue
        out.append(_section(group, title, items, prep, csrf, back, prep["mac"]))
    say = "".join(f'<span>{_e(x)}</span>' for x in prep["say"])
    live = " data-live" if prep["live"] or prep["batch"] else ""
    live += " data-ahead" if prep.get("ahead") else ""
    return (f'<div class=pn-groups{live}{" data-batch" if prep["batch"] else ""} data-refresh="/?carril=panorama&amp;etapa=1&amp;parcial=1">'
            f'<p class="hint pn-say" role=status data-say>{say}</p>{"".join(out)}'
            '<p class=hint><a href="/?carril=panorama&amp;etapa=1">Actualizar</a></p></div>')


SCRIPT = r"""
(() => {
const root = document.querySelector('.pn-groups');
if (!root) return;
const say = root.querySelector('[data-say]');
const press = root.closest('.pano-side') || root;
const nameOf = li => (li.querySelector('.pn-row-t b') || {}).textContent || '';
const update = group => {
  const boxes = [...group.querySelectorAll('input[type=checkbox][name]')];
  const ticked = boxes.filter(b => b.checked).length;
  for (const b of group.querySelectorAll('button[data-base]')) b.textContent = b.dataset.base + (ticked ? ' ' + ticked : '');
  const all = group.querySelector('[data-all] input');
  if (all) { all.checked = ticked > 0 && ticked === boxes.length; all.indeterminate = ticked > 0 && ticked < boxes.length; }
};
const wire = scope => {
  for (const group of scope.querySelectorAll('.pn-group')) {
    const all = group.querySelector('[data-all]');
    if (all) { all.hidden = false; all.querySelector('input').addEventListener('change', ev => {
      for (const b of group.querySelectorAll('input[type=checkbox][name]')) b.checked = ev.target.checked;
      update(group); }); }
    group.addEventListener('change', () => update(group));
    const form = group.querySelector('form');
    if (form) form.addEventListener('submit', ev => {
      const button = ev.submitter;
      if (!button || !button.dataset.base || group.querySelector('input[type=checkbox][name]:checked')) return;
      ev.preventDefault();
      const first = group.querySelector('input[type=checkbox][name]');
      say.textContent = button.value === 'abrir' ? 'Marca la casilla de las que quieres abrir.' : 'Marca la casilla de las que quieres preparar.';
      if (first) first.focus();
    });
    update(group);
  }
};
wire(root);
const ask = () => { const w = window.webkit && window.webkit.messageHandlers && window.webkit.messageHandlers.llenar;
  if (w && root.hasAttribute('data-ahead')) w.postMessage({adelantar: true}); };
ask();
let down = false;
addEventListener('pointerdown', ev => { down = press.contains(ev.target); });
addEventListener('pointerup', () => { down = false; });
addEventListener('pointercancel', () => { down = false; });
const states = () => new Map([...root.querySelectorAll('li[data-k]')].map(li => [li.dataset.k, li.dataset.state]));
let last = states();
const SWAP = new Set(['abiertas', 'aprobar']);
const tick = async () => {
  if (document.hidden || down || !root.hasAttribute('data-live') || root.querySelector('[data-waiting]')) return;
  const focused = document.activeElement && document.activeElement.closest('li[data-k]');
  const mark = focused ? focused.dataset.k : '';
  const kind = focused && document.activeElement.tagName.toLowerCase();
  let text;
  try { const r = await fetch(root.dataset.refresh + (document.hasFocus() ? '&foco=1' : ''), {credentials: 'same-origin', headers: {Accept: 'text/html'}}); if (!r.ok) return; text = await r.text(); }
  catch (e) { return; }
  const next = new DOMParser().parseFromString(text, 'text/html').querySelector('.pn-groups');
  if (!next) return;
  const batch = next.hasAttribute('data-batch');
  const order = [...next.querySelectorAll('.pn-group')];
  const present = new Set(order.map(g => g.dataset.group));
  for (const fresh of order) {
    const id = fresh.dataset.group;
    if (!SWAP.has(id) && !(batch && id === 'sin_preparar')) continue;
    const old = root.querySelector('.pn-group[data-group="' + id + '"]');
    if (old && old.innerHTML === fresh.innerHTML) continue;
    if (old) old.replaceWith(fresh);
    else { const after = order.slice(order.indexOf(fresh) + 1).map(g => root.querySelector('.pn-group[data-group="' + g.dataset.group + '"]')).find(Boolean);
      (after ? after.before(fresh) : say.parentNode.insertBefore(fresh, root.lastElementChild)); }
    wire(fresh);
  }
  for (const old of root.querySelectorAll('.pn-group')) {
    if ((SWAP.has(old.dataset.group) || (batch && old.dataset.group === 'sin_preparar')) && !present.has(old.dataset.group)) old.remove();
  }
  if (next.hasAttribute('data-live')) root.setAttribute('data-live', ''); else root.removeAttribute('data-live');
  if (batch) root.setAttribute('data-batch', ''); else root.removeAttribute('data-batch');
  if (next.hasAttribute('data-ahead')) root.setAttribute('data-ahead', ''); else root.removeAttribute('data-ahead');
  ask();
  const fresh = next.querySelector('[data-say]').textContent.trim();
  const now = states();
  const changed = [...now].filter(([k, s]) => last.has(k) && last.get(k) !== s).map(([k]) => root.querySelector('li[data-k="' + CSS.escape(k) + '"]'));
  say.textContent = fresh || (changed.length ? nameOf(changed[0]) + ': ' + (changed[0].querySelector('.chip') || {}).textContent : say.textContent);
  last = now;
  if (mark) { const back = root.querySelector('li[data-k="' + CSS.escape(mark) + '"]'); const el = back && back.querySelector(kind || 'button'); if (el) el.focus(); }
};
setInterval(tick, 3000);
document.addEventListener('visibilitychange', () => { if (!document.hidden) tick(); });
})();
"""
