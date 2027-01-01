// form.js: reads a job-application form and fills the values the app decided.
// It never submits: no submit() or requestSubmit(), no simulated keys. The only clicks anywhere in the extension
// go through press(), which accepts an option of a labelled question (or a question's own menu) and refuses Submit,
// Apply, Next, Continue, Save and every button outside a question. While it fills, a capture listener cancels any
// submit event. Page and app text is always set with textContent, never parsed as HTML.
(() => {
  "use strict";
  if (globalThis.MiBusquedaForm) return;

  const SKIP = new Set(["hidden", "submit", "button", "image", "reset", "password"]);
  const IGNORE = /captcha|linkedindata|honeypot/i;
  const YES_NO = /^(yes|no|s[ií])$/i;
  // A trap field for robots (not a question that names them) is never filled nor listed as the person's; the words of `ROBOTS` in tooling/respuestas_datos.py (a test ties them).
  const ROBOTS = /\bfor\s+robots?\s+only\b|\brobots?\s+only\b|\b(?:this|the)\s+(?:input|field)\s+is\s+for\s+robots?\b|\bif\s+you(?:'|\u2019)?re\s+(?:a\s+)?human\b/i;
  // Words of the buttons that move or send an application. A refused target is
  // never pressed, whatever the page calls it.
  const REFUSED = /\b(submit|apply|next|continue|save|send|finish|review|add|agregar|enviar|postular|aplicar|siguiente|continuar|guardar|finalizar)\b/i;
  const LABELISH = "label, legend, [class*='label'], [class*='Label'], [class*='question'], [class*='title']";
  const native = {
    input: Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set,
    textarea: Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set,
    select: Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set,
  };
  let [controls, labels, readings] = [new Map(), new Map(), new Map()];  // readings: id -> the window's reading of the question (see read())
  let appForm, appAction, appPage;  // the one form that holds every described control (null: none or several) and its destination then; appPage: those controls sit in no form at all (a Workday step)
  let writingNow = [], guards = 0, watching = false;  // writingNow: the real controls of the question this script is writing: only their events are its own
  // One state per question, by its identity (text, field name, destination: a replaced node keeps it): the rule answer this script put
  // there as "action\nvalue" (null once it no longer stands), whether a rule's answer ever stood, who changed the answer last (null,
  // "person" for a real user action, "page" for any other event) and the answer last read, which tells a change of selection from a notification.
  const states = new Map();
  const of = (key) => states.get(key) || states.set(key, { rule: null, ruled: false, by: null, last: null }).get(key);
  const whose = (key) => { const s = of(key); return s.by === "person" ? `Lo cambiaste tú: ${s.ruled ? "ya no es tu regla." : "revísala."}` : "La página cambió esta respuesta: revísala tú."; };
  // The CV field the window's prefill filled is the one positive sign of the application's form; "many" is sticky (a later partial fill cannot tell which of two is the vacancy's).
  let application, applicationForm;
  const askedOf = new WeakMap();  // a control -> the question it answered at the window's last describe() (`questionOf`)
  const reworded = new WeakSet();  // a control the page kept for another question: its field name belongs to the earlier one and never picks a value again
  const owed = new Map();  // a control the page reused for another question while it held an answer -> that question: the answer is the earlier one's and stays the person's to settle
  let entries = new Map();  // the last describe(): what scopeIds judges only when the form agent asks
  const decided = new Map(); // control -> the value it read right after the fill wrote it (only for the window, `track`)
  // What the fill decided for one control, bound to where it goes: the name it is sent under, the option value it chose and
  // (for the CV) the very File it attached.
  // `written` and `nameBefore` are taken before the page is notified, so a page that renames the control, swaps the option or
  // replaces the file in its own handler is seen as having changed it, never taken as what Hunter wrote.
  let written = null;
  const remember = (el, d, question, was, nameBefore, typeBefore) => ({
    kind: typeBefore ?? (el.type || "").toLowerCase(),
    question: clean(question || ""),
    wrote: d.action === "file" ? null : String(d.value ?? ""), name: nameBefore ?? (el.name || ""),
    option: el instanceof HTMLSelectElement ? (was && was.option !== undefined ? [was.option] : [...el.selectedOptions].map((o) => o.value)) : null,
    text: el instanceof HTMLSelectElement ? (was && was.text !== undefined ? [was.text] : [...el.selectedOptions].map((o) => clean(o.text))) : null,
    menu: el instanceof HTMLSelectElement ? [...el.options].map((o) => `${o.value}\u0000${clean(o.text)}`) : null, // value and meaning of every option when it was filled
    file: d.action === "file" ? (was && was.file) || null : null });
  const typedIn = new Set();  // decided controls the person typed in afterwards, even if they put the old value back
  const digests = new WeakMap(); // File -> SHA-256 of its bytes, read by `hashFiles`
  addEventListener("input", (event) => { if (event.isTrusted && decided.has(event.target)) typedIn.add(event.target); }, true);
  addEventListener("change", (event) => { if (event.isTrusted && decided.has(event.target)) typedIn.add(event.target); }, true);
  let applicationPage; // the document address when the application was identified: a same-document navigation ends the reading
  let vacancy, pageVacancy, pagePage; // {destinations}: the application addresses the app recognises for the chosen vacancy, sent with the answer; pageVacancy {page} and its address: the Workday step it named

  const clean = (text) => String(text || "").replace(/\s+/g, " ").trim();
  const norm = (text) => clean(text).normalize("NFD").replace(/[\u0300-\u036f]/g, "").toLowerCase();

  const EDITABLE = "[contenteditable]:not([contenteditable=false]), [role=textbox]";

  // A node's text with notices, typed values and controls removed at the source, so it can never carry what the person
  // typed or what the page said about it.
  function quietText(node) {
    // A label that is itself the page's notice, or inside an editor, carries what the person typed.
    if (node.closest(`${PAGE_ERRORS}, ${EDITABLE}`)) return "";
    const copy = node.cloneNode(true);
    copy.querySelectorAll(`${PAGE_ERRORS}, input, select, textarea, option, button, script, style, ${EDITABLE}`).forEach((n) => n.remove());
    return clean(copy.textContent);
  }

  // Every label the page's own words give goes through quietText: a label the agent is shown never carries a notice or typed text.
  const ownText = quietText;

  function visible(el) {
    const style = getComputedStyle(el);
    return el.getClientRects().length > 0 && style.visibility !== "hidden" && style.display !== "none";
  }

  function byIds(ids) {
    return clean(String(ids || "").split(/\s+/).map((id) => {
      const node = id && document.getElementById(id);
      return node ? ownText(node) : "";
    }).join(" "));
  }

  function common(items) {
    let node = items[0].parentElement;
    while (node && !items.every((el) => node.contains(el))) node = node.parentElement;
    return node || document.body;
  }

  function nearby(start, inside, quiet = false) {
    // The first label-like text inside the field's own container: climbing stops
    // before the container holds another visible control, so it never borrows
    // the label of a neighbouring question.
    for (let node = start, depth = 0; node && node !== document.body && depth < 5; node = node.parentElement, depth += 1) {
      const others = [...node.querySelectorAll("input, select, textarea, button[aria-haspopup=listbox]")]
        .some((el) => !inside.includes(el) && el.type !== "hidden" && visible(el));
      if (others) return "";
      for (const candidate of node.querySelectorAll(LABELISH)) {
        if (inside.some((el) => candidate.contains(el))) continue;
        if (quiet && candidate.closest(PAGE_ERRORS)) continue;
        const text = quiet ? quietText(candidate) : ownText(candidate);
        if (text) return text;
      }
    }
    return "";
  }

  // strict: the window's reading, which takes every label of a control as one statement, since a second label may add a
  // consent the first does not state.
  function labelOf(el, strict = false) {
    if (el.labels && el.labels.length) {
      const text = strict ? clean([...el.labels].map(ownText).join(" ")) : ownText(el.labels[0]);
      if (text) return text;
    }
    return byIds(el.getAttribute("aria-labelledby")) || clean(el.getAttribute("aria-label"))
      || nearby(el.parentElement, [el]) || clean(el.getAttribute("placeholder")) || clean(el.getAttribute("title"));
  }

  // Whether a container holds exactly the question's controls: a legend or group name over several questions names none.
  const alone = (box, items) => Boolean(box) && items.every((n) => box.contains(n))
    && [...box.querySelectorAll("input:not([type=hidden]), select, textarea, button[aria-haspopup=listbox]")].every((n) => items.includes(n));

  // strict: the window's reading, which takes a legend or group name only from a container holding just this question.
  function groupLabel(items, strict = false) {
    const fieldset = items[0].closest("fieldset");
    const legend = fieldset && (strict ? alone(fieldset, items) : items.every((el) => fieldset.contains(el))) && fieldset.querySelector("legend");
    if (legend && ownText(legend)) return ownText(legend);
    const group = items[0].closest("[role=radiogroup], [role=group]");
    const named = group && (!strict || alone(group, items)) && (byIds(group.getAttribute("aria-labelledby")) || clean(group.getAttribute("aria-label")));
    return named || nearby(common(items), items);
  }

  // Set once the window describes a page: a radio's option is then all of its labels, as a checkbox's statement is.
  let wholeOptions = false;

  // The label a question's own <label>, aria-label or legend gives, or "" when it has none: only such a label is surely the
  // question's own, never text around it, a placeholder or a title, and the form agent is shown no other.
  function ownLabelText(items) {
    const el = items[0];
    if (items.length === 1 && el.labels && el.labels.length && ownText(el.labels[0])) return ownText(el.labels[0]);
    if (items.length === 1 && clean(el.getAttribute("aria-label"))) return clean(el.getAttribute("aria-label"));
    const fieldset = el.closest("fieldset");
    const legend = fieldset && items.every((n) => fieldset.contains(n)) && fieldset.querySelector("legend");
    if (legend && ownText(legend)) return ownText(legend);
    const group = el.closest("[role=radiogroup], [role=group]");
    return (group && items.every((n) => group.contains(n)) && clean(group.getAttribute("aria-label"))) || "";
  }

  // Whether the agent may be shown this question: the text it would see is its own label, and every option is its own text.
  function agentSafe(entry, items, typed) {
    if (!entry.label || ownLabelText(items) !== entry.label) return false;
    // A label that repeats something typed on the page (a notice that echoes a city) is the person's text, not the question.
    if (typed.some((text) => entry.label.toLowerCase().includes(text) || entry.options.some((o) => o.toLowerCase().includes(text)))) return false;
    if (entry.kind === "radio" || entry.kind === "checkbox") {
      return items.every((n) => n.labels && n.labels.length && ownText(n.labels[0]) && ownText(n.labels[0]) === clean(n.labels[0].textContent));
    }
    return true;
  }

  function optionLabel(el) {
    const text = el.labels && el.labels.length && (wholeOptions ? clean([...el.labels].map(ownText).join(" ")) : ownText(el.labels[0]));
    return text || clean(el.value);
  }

  // A menu option as shown: the window reads its label attribute, Chrome keeps the text.
  const optionText = (o) => clean(wholeOptions ? o.label : o.text);
  function kindOf(el, type) {
    if (el instanceof HTMLSelectElement) return el.multiple ? "other" : "select";
    if (el instanceof HTMLTextAreaElement) return "textarea";
    if (type === "file" || type === "checkbox") return type;
    const auto = (el.getAttribute("aria-autocomplete") || "").toLowerCase();
    const popup = (el.getAttribute("aria-haspopup") || "").toLowerCase();
    if (wd.isPrompt(el)) return "menu";
    if (el.getAttribute("role") === "combobox" && (popup === "listbox" || popup === "true")) return "menu";
    if (el.getAttribute("role") === "combobox" || auto === "list" || auto === "both") return "combobox";
    return "text";
  }

  // windowOnly: the form window's reading, which also records what the standing answers are judged on and watches the
  // person's edits; the extension's reading is the one it always was.
  let reading = 0; // which describe() the numbers belong to: each one renumbers the controls
  // reword: the window's fill of the page the server confirmed as the chosen application's step, the only reading that tells a control the page kept for another question.
  function describe({ windowOnly = false, reword = false } = {}) {
    reading += 1;
    [controls, labels, readings, appForm] = [new Map(), new Map(), new Map(), null];
    if (windowOnly) { wholeOptions = true; watchEdits(); }
    const [out, groups] = [[], new Map()];
    for (const el of document.querySelectorAll("input, select, textarea")) {
      const type = (el.type || "").toLowerCase();
      const name = el.getAttribute("name") || el.getAttribute("data-automation-id") || el.id || "";
      if (SKIP.has(type) || el.disabled || IGNORE.test(name) || IGNORE.test(el.className || "")) continue;
      if (type !== "file" && (el.readOnly || !visible(el) || wd.left(el))) continue;
      const grouped = type === "radio" || (type === "checkbox" && name && document.getElementsByName(name).length > 1);
      if (grouped) {
        const key = `${type}:${name}`;
        if (!groups.has(key)) {
          const entry = { id: `f${out.length}`, kind: type, type, name, label: "", options: [] };
          groups.set(key, entry);
          out.push(entry);
          controls.set(entry.id, []);
        }
        controls.get(groups.get(key).id).push(el);
        continue;
      }
      const entry = { id: `f${out.length}`, kind: kindOf(el, type), type: wd.isPrompt(el) ? "prompt" : type, name, label: labelOf(el, windowOnly), options: [] };
      if (windowOnly && win.ownRequired([el], entry.label)) entry.required = true;
      if (el instanceof HTMLSelectElement) {
        entry.options = [...el.options].filter((o) => o.value !== "" && (windowOnly ? offered(o, true) : !o.disabled)).map(optionText);
      }
      controls.set(entry.id, el);
      out.push(entry);
    }
    for (const entry of groups.values()) {
      const items = controls.get(entry.id);
      entry.label = groupLabel(items, windowOnly);
      entry.options = items.map(optionLabel);
      if (windowOnly && win.ownRequired(items, entry.label)) entry.required = true;
    }
    for (const { button, ...found } of wd.dropdowns(windowOnly, windowOnly ? { has: (b) => owed.has(b) || (askedOf.has(b) && askedOf.get(b) !== questionOf(b)) } : null)) {
      const entry = { id: `f${out.length}`, ...found };
      if (windowOnly && win.ownRequired([button], entry.label)) entry.required = true;
      controls.set(entry.id, button); out.push(entry);
    }
    // Yes/No questions built from plain buttons (Ashby): chosen only through
    // press(), and only when the app has a saved answer for that same question.
    const seen = new Set();
    for (const button of document.querySelectorAll("button")) {
      const parent = button.parentElement;
      if (!parent || seen.has(parent) || !YES_NO.test(clean(button.textContent)) || !visible(button)) continue;
      const buttons = [...parent.querySelectorAll("button")];
      const options = buttons.map((b) => clean(b.textContent));
      if (options.length < 2 || !options.every((o) => YES_NO.test(o))) continue;
      seen.add(parent);
      const entry = { id: `f${out.length}`, kind: "buttons", type: "", name: "", label: nearby(parent, buttons), options };
      controls.set(entry.id, parent);
      out.push(entry);
    }
    for (const entry of out.filter((e) => ROBOTS.test(e.label))) controls.delete(entry.id);
    out.splice(0, out.length, ...out.filter((e) => controls.has(e.id)));
    entries = new Map();
    for (const entry of out) {
      labels.set(entry.id, entry.label);
      entries.set(entry.id, entry);
    }
    if (!windowOnly) return out;
    for (const entry of out) {
      const seen = read(controls.get(entry.id));
      readings.set(entry.id, seen);
      of(seen.key).last = stateOf(controls.get(entry.id));
      // A named group is offered as the page has it, wherever its members sit: hidden and other-form members count for «exactly one».
      if (Array.isArray(controls.get(entry.id)) && seen.peers.length > 1 && seen.peers[0].name) entry.options = seen.usable;
    }
    // A rule needs the page's application form to be certain: every described control sits in one and the same form, so the
    // address the door checked is that form's. Two forms (an alerts form beside it) or controls in none: nothing is written.
    // Menus that keep their selection are not described, but a reworded one still holds the earlier question's answer.
    // A control the page kept but reworded is chosen for by what it asks now, on this reading and every later one: the name stays for the reserved-question
    // checks (salary, demographics), and the door never matches it to a value.
    for (const entry of out) {
      const first = realControls(controls.get(entry.id))[0];
      if (reword && first && askedOf.has(first) && askedOf.get(first) !== questionOf(first)) reworded.add(first);
      if (reword && first && reworded.has(first)) entry.reworded = true;
    }
    const held = [...out.flatMap((entry) => realControls(controls.get(entry.id)).map((el) => [el, answered(controls.get(entry.id))])), ...wd.buttons().map((b) => [b, true])];
    for (const [el, has] of held) {
      if (!el) continue;
      const [now, was] = [questionOf(el), askedOf.get(el)];
      askedOf.set(el, now);
      if (was !== undefined && was !== now && has) owed.set(el, now);
    }
    const forms = new Set(out.flatMap((entry) => realControls(controls.get(entry.id)).map((el) => el.form)));
    [appForm, appPage] = [forms.size === 1 && !forms.has(null) ? [...forms][0] : null, forms.size === 1 && forms.has(null)];
    appAction = appForm && appForm.getAttribute("action");
    return out;
  }

  // The window's one reading of a question, taken by describe() to decide on and again by current() to check before any
  // write, and the source of the question's identity across steps: its text, field name and form's destination, never the
  // form's position on the page (an inserted form must not make it another question).
  function read(target, given) {
    const items = realControls(target);
    const first = items[0];
    const form = (first && first.form) || null;
    const label = Array.isArray(target) ? groupLabel(target, true) : wd.isDropdown(target) ? wd.label(target) : first === target ? labelOf(target, true) : nearby(target, items);
    const input = first instanceof HTMLInputElement && (first.type === "radio" || first.type === "checkbox");
    const group = input ? peersOf(first) : [];
    const action = form && form.getAttribute("action");
    const name = first ? first.getAttribute("name") || first.getAttribute("data-automation-id") || first.id || "" : "";
    return { items, form, action, label, key: `${label}\n${name}\n${action}`, options: optionsOf(target), peers: group,
      // The usable options of the group as the page offers it now, wherever its members sit.
      usable: group.filter((el) => !el.matches(":disabled")).map(optionLabel),
      owner: first && first.type === "checkbox" ? first.closest("label") || first.parentElement : null,
      required: win.ownRequired(items, label),
      // What the person sees of the question: the first visible node at or above it, so hiding the question changes it.
      shown: shown(target, true),
      // Whether no button of the form sends it elsewhere than the vacancy's route, as «Comprobar» judges it; asked only with the
      // vacancy of the answer being applied, because the description alone never uses it.
      sends: given ? Boolean(form) && !win.buttonsOf(form, given).some((b) => b.elsewhere) : null };
  }

  // The question a visible control answers, read as describe() reads it (a menu, a radio group, a Yes/No pair of buttons or a field),
  // for avanzar_ventana.js to compare a step's questions between the fill and its press.
  function questionOf(el) {
    if (wd.isDropdown(el)) return wd.label(el);
    // A group is its question and the options it offers (another meaning for the same boxes is another question).
    if (el instanceof HTMLInputElement && (el.type === "radio" || (el.type === "checkbox" && el.name && document.getElementsByName(el.name).length > 1))) {
      const peers = peersOf(el);
      return `${groupLabel(peers, true)}\n${peers.map(optionLabel).join("|")}`;
    }
    if (el instanceof HTMLSelectElement) return `${labelOf(el, true)}\n${[...el.options].map(optionText).join("|")}`;
    if (el instanceof HTMLButtonElement && el.parentElement && YES_NO.test(clean(el.textContent))) return nearby(el.parentElement, [...el.parentElement.querySelectorAll("button")]);
    return labelOf(el, true);
  }

  // The questions the page reused for another while they held an answer, as rows for «Te tocan» (those apply() already listed are left out).
  // One entry per owed question: a group is one, two controls with the same words are two.
  function owedList() {
    const seen = new Set();
    const out = [];
    for (const [el, now] of owed) {
      if (!el.isConnected || !visible(el) || seen.has(el)) continue;
      for (const member of groupOf(el)) seen.add(member);
      out.push({ el, now });
    }
    return out;
  }
  const groupOf = (el) => (el instanceof HTMLInputElement && el.name && (el.type === "radio" || el.type === "checkbox") ? peersOf(el) : [el]);
  function owedRows(results) {
    const listed = new Set(results.flatMap((r) => (controls.has(r.id) ? realControls(controls.get(r.id)) : [])));
    return owedList().filter(({ el }) => !groupOf(el).some((member) => listed.has(member)))
      .map(({ el, now }) => ({ id: "", action: "leave", label: now.split("\n")[0], target: el, owed: true, note: "La pregunta cambió y el campo conserva una respuesta: revísala tú." }));
  }

  const sameList = (a, b) => a.length === b.length && a.every((el, i) => el === b[i]);

  // Every radio or checkbox the page has under the group's name and type, in any form: the group as the browser sees it.
  const peersOf = (first) => (first.name ? [...document.getElementsByName(first.name)].filter((el) => el.type === first.type) : [first]);

  // The real controls behind a question: its radios, its Yes/No buttons, or the control itself.
  function realControls(target) {
    if (Array.isArray(target)) return target;
    if (wd.isDropdown(target)) return [target];
    if (target instanceof HTMLElement && !(target instanceof HTMLInputElement || target instanceof HTMLSelectElement
        || target instanceof HTMLTextAreaElement)) return [...target.querySelectorAll("button")];
    return [target];
  }

  // A menu's option the page offers: enabled and, for the window's rules, not hidden by the page (the menu does not show it).
  const offered = (o, strict) => !o.matches(":disabled")
    && !(strict && [o, o.closest("optgroup")].some((n) => n && (n.hidden || getComputedStyle(n).display === "none")));

  // The options a choice offers: a menu's enabled ones, all of a radio group's, a Yes/No pair's buttons.
  function optionsOf(target) {
    if (target instanceof HTMLSelectElement) return [...target.options].filter((o) => o.value !== "" && offered(o, wholeOptions)).map(optionText);
    if (Array.isArray(target)) return target.map(optionLabel);
    if (wd.isDropdown(target)) return [];
    return target instanceof HTMLElement && !(target instanceof HTMLInputElement) ? [...target.querySelectorAll("button")].map((b) => clean(b.textContent)) : [];
  }

  // A control the person touched, even if they put it back as it was, is theirs; this script's own writes are not edits.
  function edited(event) {
    const hit = event.target;
    if (!(hit instanceof Element) || writingNow.some((el) => el === hit || el.contains(hit))) return;
    // The person's own input on a control that holds an earlier question's answer settles it (a click only on a button, which sends no input).
    if (event.isTrusted) {
      let settled = false;
      for (const el of [...owed.keys()]) if ((el === hit || el.contains(hit)) && (event.type !== "click" || el instanceof HTMLButtonElement)) { groupOf(el).forEach((member) => owed.delete(member)); settled = true; }
      if (settled && drawn && document.getElementById("mi-busqueda-panel")) panel({ ...drawn, left: drawn.left.filter((item) => !item.owed || owedList().some(({ el }) => groupOf(el).includes(item.target))) });
    }
    for (const [id, target] of controls) {
      for (const el of realControls(target)) {
        if (el === hit || el.contains(hit)) {
          // Native controls say by input or change that the value changed (reopening a menu or re-pressing a radio does not); only a button pair, which sends neither, counts by its click.
          if (event.type === "click" && (el instanceof HTMLSelectElement || el instanceof HTMLTextAreaElement || el instanceof HTMLInputElement)) continue;
          const key = readings.get(id).key, now = stateOf(target), st = of(key);
          // A pair that shows no choice is judged as the click arrives (a button that stops the event never reaches the bubbling phase); one that shows a choice, after the page handled it.
          if (event.type === "click" && event.eventPhase === Event.CAPTURING_PHASE && now !== "") continue;
          // A pair's click is judged after the page handled it (bubbling): the answer it shows now against the one last read, so a press that toggled the chosen button off is an edit and one the page ignored is not. A pair that shows no choice either time cannot prove the press changed nothing.
          if (now !== null && now === st.last && (event.type !== "click" || now !== "")) continue;
          st.last = now; st.by = event.isTrusted ? "person" : "page";  // the last known change tells who: a script's event shows the answer moved, not who moved it
          const retire = Boolean(st.rule);  // only an applied rule has a mark to take off; any other pending row keeps its reason
          st.rule = null;
          if (retire || drawn?.left.some((item) => item.key === key && (st.ruled || /^(?:Lo cambiaste tú|La página cambió)/.test(item.note || "")))) correct(key, target, retire);
        }
      }
    }
  }

  // What the window's panel shows, kept (rows and names only, never values or files) so a correction can move a row from
  // «Con tu regla» to what is left; rows are matched by the question's identity, since ids change with each reading.
  let drawn = null;
  function correct(key, target, retire) {
    if (retire) unmark(target);
    if (!drawn || !document.getElementById("mi-busqueda-panel")) return;
    const row = drawn.filled.find((item) => item.key === key);
    if (!row && !drawn.left.some((item) => item.key === key)) return;
    panel({ ...drawn, filled: drawn.filled.filter((item) => item !== row), left: [...drawn.left.filter((item) => item.key !== key), { ...(row || drawn.left.find((item) => item.key === key)), note: whose(key) }] });
  }

  function watchEdits() {
    if (!watching) for (const [type, capture] of [["input", true], ["change", true], ["click", true], ["click", false]]) document.addEventListener(type, edited, capture);
    watching = true;
  }

  // `stale`: asked between the events, because the page's handler of one may change the question the next would announce an answer to.
  function notify(el, leaving = true, stale = () => false) {
    el.dispatchEvent(new Event("input", { bubbles: true }));
    if (stale()) return;
    el.dispatchEvent(new Event("change", { bubbles: true }));
    if (leaving && !stale()) el.dispatchEvent(new FocusEvent("focusout", { bubbles: true }));
  }

  // The one place the extension clicks. ctx: {kind: "option" | "open", owner: the question's own element, listbox: its menu
  // when drawn elsewhere, label: its question}. It presses an option of a labelled question, or opens that question's own
  // menu, and nothing else: never a submit button or anything outside the question.
  function press(target, ctx) {
    if (!(target instanceof Element) || !ctx || !(ctx.owner instanceof Element) || !clean(ctx.label)) return false;
    // A button's type property, not its attribute: a typeless button in a form is a submit button.
    const control = target.closest("button, input");
    if (!target.isConnected || (control && ["submit", "reset", "image"].includes(control.type)) || target.disabled
        || target.closest("a[href]")) return false;
    if (REFUSED.test(`${target.textContent || ""} ${target.getAttribute("aria-label") || ""}`)) return false;
    if (!ctx.owner.contains(target) && !(ctx.listbox && ctx.listbox.contains(target))) return false;
    const option = target.matches("[role=option], input[type=radio]")
      || (target.matches("button") && YES_NO.test(clean(target.textContent)));
    const opener = target.matches("input[role=combobox], button[aria-haspopup=listbox]") || Boolean(target.querySelector("input[role=combobox]"));
    if (ctx.kind === "option" ? !option : !(opener && !option)) return false;
    for (const type of ["mousedown", "mouseup", "click"]) target.dispatchEvent(new MouseEvent(type, { bubbles: true, cancelable: true, view: window }));
    return true;
  }

  function chooseRadio(radios, value, label) {
    const radio = radios.find((el) => optionLabel(el) === value);
    if (!radio || radio.type !== "radio" || !radio.isConnected) return false;
    // React listens to click for radios; clicking a radio input never submits.
    press(radio, { kind: "option", owner: common(radios), label });
    return radio.checked;
  }

  // A lone checkbox the window's standing answers say to tick or keep off (the extension never reaches it): it must still sit in
  // the label describe() read, with the same text, be connected and effectively enabled, and not be a link or refused.
  function boxIsUsable(id, box) {
    const seen = readings.get(id);
    if (!seen || !seen.owner || !(box instanceof HTMLInputElement) || box.type !== "checkbox" || !box.isConnected || box.matches(":disabled")) return false;
    const owner = box.closest("label") || box.parentElement;
    return owner === seen.owner && owner.contains(box) && labelOf(box, true) === seen.label && Boolean(clean(seen.label))
      && !box.closest("a[href]") && !REFUSED.test(box.getAttribute("aria-label") || "");
  }

  // Ticks only an unticked box; a box already on is the person's or the page's, and a click would turn it off.
  function tick(id, box) {
    if (!boxIsUsable(id, box)) return false;
    if (box.checked) return true;
    for (const type of ["mousedown", "mouseup", "click"]) box.dispatchEvent(new MouseEvent(type, { bubbles: true, cancelable: true, view: window }));
    return box.checked;
  }

  // A rule's write and mark are only for the question describe() read: read() again must give the same question and options,
  // in the vacancy's own application form by the rule «Comprobar» uses, with no button sending elsewhere; else the person's.
  function sameQuestion(d, target, page, given) {
    const was = readings.get(d.id);
    const items = realControls(target);
    if (!was || page !== location.href || !items.length || !items.every((el) => el && el.isConnected)) return false;
    const now = read(target, given);
    if (now.label !== d.label || now.key !== was.key || !sameList(now.items, was.items) || !sameList(now.peers, was.peers)) return false;
    if (JSON.stringify(now.usable) !== JSON.stringify(was.usable) || JSON.stringify(now.options) !== JSON.stringify(was.options)) return false;
    if (appPage ? !win.onPage(items, given, page) : !appForm || now.form !== appForm || now.action !== appAction || !now.sends || !items.every((el) => el.form === appForm)) return false;
    if (d.category === "consent_required" && !now.required) return false;
    // The form hid the question, or the very option the rule would choose, while Hunter waited: nothing is written or marked.
    if (!now.shown || now.shown !== was.shown || (d.action === "fill" && !optionSeen(d, target))) return false;
    // The vacancy as this reading's answer named it, never one remembered from an earlier pass.
    return Boolean(given) && (appPage || win.isApplicationRoute(appAction, appForm, given));
  }

  // Whether the option a rule would choose is on screen: a radio or button, or the label of a radio the page styles away.
  function optionSeen(d, target) {
    if (target instanceof HTMLSelectElement) return [...target.options].some((o) => optionText(o) === d.value && offered(o, true));
    const options = Array.isArray(target) ? target : realControls(target).filter((el) => el instanceof HTMLButtonElement);
    const one = options.find((el) => (Array.isArray(target) ? optionLabel(el) : clean(el.textContent)) === d.value);
    return !one || visible(one) || Boolean(one.labels && [...one.labels].some(visible));
  }

  function current(d, target, page, given) {
    if (!target || !sameQuestion(d, target, page, given)) return false;
    const items = realControls(target);
    // Chrome also counts the options of a disabled menu as :disabled; the spec, and so WebKit, may not.
    if (target instanceof HTMLSelectElement && target.matches(":disabled")) return false;
    if (of(readings.get(d.id).key).by || (d.action === "fill" && answered(target))) return false;
    if (d.action !== "fill" || wd.isDropdown(target)) return true;  // a Workday list's option is looked for when it opens
    // A Yes/No pair that shows its choice only by a class has no answer to read back, so what stands cannot be confirmed: it stays with the person.
    if (target instanceof HTMLElement && !(target instanceof HTMLInputElement || target instanceof HTMLSelectElement
        || target instanceof HTMLTextAreaElement) && !stateful(target)) return false;
    const chosen = Array.isArray(target) ? target.find((el) => optionLabel(el) === d.value) : null;
    return (!chosen || !chosen.matches(":disabled"))
      && (target instanceof HTMLSelectElement || Array.isArray(target) || items.some((b) => clean(b.textContent) === d.value && !b.matches(":disabled")));
  }

  function pressedState(button) {
    return `${button.getAttribute("aria-pressed")}|${button.getAttribute("aria-checked")}|${button.className}`;
  }

  function chooseButton(group, value, label) {
    const button = [...group.querySelectorAll("button")].find((b) => norm(b.textContent) === norm(value));
    if (!button) return false;
    const before = pressedState(button);
    return press(button, { kind: "option", owner: group, label }) && pressedState(button) !== before;
  }

  const pause = (ms) => new Promise((resolve) => setTimeout(resolve, ms));

  // The rules' reading of the menu, unchanged: the first list the control points to, else the owner's own.
  function firstListbox(input, owner) {
    const ids = `${input.getAttribute("aria-controls") || ""} ${input.getAttribute("aria-owns") || ""}`.split(/\s+/);
    for (const id of ids) {
      const node = id && document.getElementById(id);
      if (node) return node;
    }
    return owner.querySelector("[role=listbox]");
  }

  // The agent's stricter reading: one identified list, never the first of several; two different lists named by
  // aria-controls and aria-owns, or none found, give none, so the menu is left to the person rather than guessed.
  function uniqueListbox(input, owner) {
    const ids = [input.getAttribute("aria-controls"), input.getAttribute("aria-owns")].flatMap((v) => (v || "").split(/\s+/)).filter(Boolean);
    const nodes = [...new Set(ids.map((id) => document.getElementById(id)).filter(Boolean))];
    if (nodes.length > 1) return null;
    if (ids.length) return nodes[0] && nodes[0].getAttribute("role") === "listbox" ? nodes[0] : null;
    const local = owner.querySelectorAll("[role=listbox]");
    return local.length === 1 ? local[0] : null;
  }

  // Whether the person could see and press this option: not disabled, hidden, inert or drawn away by the page's styles,
  // its own or any ancestor's (a fully transparent ancestor hides everything inside it).
  function pressable(option) {
    if (option.getAttribute("aria-disabled") === "true" || option.closest("[hidden], [aria-hidden=true], [inert], [aria-disabled=true]")) return false;
    for (let node = option; node instanceof Element; node = node.parentElement) {
      const style = getComputedStyle(node);
      if (style.display === "none" || style.visibility === "hidden" || Number(style.opacity) === 0) return false;
      if (node === option && style.pointerEvents === "none") return false;
    }
    const box = option.getBoundingClientRect();
    return box.width > 0 && box.height > 0;
  }

  // The one option of the list that shows exactly this text and can be chosen; a duplicate or an unusable twin is no match.
  function usableOption(box, value) {
    const found = [...box.querySelectorAll("[role=option]")].filter((o) => norm(o.textContent) === norm(value));
    return found.length === 1 && pressable(found[0]) ? found[0] : null;
  }

  // react-select style menus: open the question's own menu, pick the option
  // whose text is exactly the wanted one, never type or guess.
  async function chooseMenu(input, value, label, stop = () => false, strict = false) {
    // The control holds the value and the input; the question's own element is the
    // control's parent, which also holds a menu drawn beside it.
    const control = input.closest("[class*='control' i]") || input;
    const owner = control.parentElement || control;
    if (!press(control, { kind: "open", owner, label })) return false;
    input.focus();  // a person's press focuses the control; losing focus later closes the menu
    let box = null;
    let wanted = null;
    for (let tries = 0; tries < 15 && !wanted; tries += 1) {
      await pause(100);
      box = strict ? uniqueListbox(input, owner) : firstListbox(input, owner);
      wanted = box && (strict ? usableOption(box, value)
        : [...box.querySelectorAll("[role=option]")].find((o) => norm(o.textContent) === norm(value)));
      if (box && !wanted && tries >= 3) break;
    }
    if (stop() || !wanted || !press(wanted, { kind: "option", owner, listbox: box, label })) {  // the person may have taken the page while the menu opened
      input.blur();
      return false;
    }
    await pause(50);
    return norm(ownText(control)) === norm(value);
  }

  // Whether the person (or an earlier fill) already answered this control.
  function answered(target) {
    if (wd.isMenu(target)) return wd.answered(target);
    if (Array.isArray(target)) return target.some((el) => el.checked);
    if (target instanceof HTMLInputElement && target.type === "file") return target.files.length > 0;
    if (target instanceof HTMLInputElement && target.type === "checkbox") return target.checked;
    if (target instanceof HTMLInputElement && target.getAttribute("role") === "combobox" && kindOf(target, "text") === "menu") {
      const control = target.closest("[class*='control' i]");
      const value = control && control.querySelector("[class*='single-value' i]");
      return Boolean(value && clean(value.textContent));
    }
    if (target instanceof HTMLInputElement || target instanceof HTMLTextAreaElement || target instanceof HTMLSelectElement) {
      return target.value !== "";
    }
    return Boolean(target && target.querySelector("button[aria-pressed=true], button[aria-checked=true]"));
  }

  async function fill(target, value, label, stop = () => false, strict = false, rule = false, asked = label, pass = {}) {
    if (Array.isArray(target)) return chooseRadio(target, value, label);
    if (!target || !target.isConnected) return false;
    if (wd.isMenu(target)) return wd.choose(target, value, label, stop, asked, pass);
    if (target instanceof HTMLInputElement && target.getAttribute("role") === "combobox" && kindOf(target, "text") === "menu") {
      return chooseMenu(target, value, label, stop, strict);
    }
    if (target instanceof HTMLElement && !(target instanceof HTMLInputElement) && !(target instanceof HTMLSelectElement)
        && !(target instanceof HTMLTextAreaElement)) return chooseButton(target, value, label);
    if (target instanceof HTMLSelectElement) {
      const option = [...target.options].find((o) => o.value !== "" && !((rule || strict) ? !offered(o, true) : o.disabled) && optionText(o) === value);
      if (!option) return false;
      // A rule's choice must be that very option: another one sharing its value would be taken instead.
      if ((rule || strict) && [...target.options].filter((o) => o.value === option.value).length > 1) return false;
      native.select.call(target, option.value);
      written = { option: option.value, text: clean(option.text) };
      notify(target);
      return (rule || strict) ? target.selectedOptions[0] === option : target.value === option.value;
    }
    if (target instanceof HTMLTextAreaElement) {
      native.textarea.call(target, value);
    } else if (target instanceof HTMLInputElement && !["checkbox", "radio", "file"].includes(target.type)) {
      // The prototype's setter, not el.value =: React keeps its own copy of the
      // value and only sees the change this way, followed by an input event.
      native.input.call(target, value);
    } else {
      return false;
    }
    notify(target);
    return target.value !== "";
  }

  // handOff: the form window's own way in (puente_ventana.js), which says whether the field took the PDF (or that the person chose a file there instead); WebKit then told
  // the page itself, as for a file the person picks. Without it, or when it fails, the file is made here.
  async function attach(input, file, which, handOff, stale = () => false) {  // handOff(input, file, which, noted): `noted` takes the File the window's delivery put in the field
    if (!(input instanceof HTMLInputElement) || input.type !== "file" || !input.isConnected || !file) return false;
    if (stale()) return false;
    let delivered = null;  // the first File the window's own picker put in; kept only once the window confirms the delivery
    const handed = handOff ? await handOff(input, file, which, (first) => { delivered = delivered || first; }) : false;
    if (handed === true) { written = { file: delivered }; return true; }
    if (handed === "held") return false;  // the person acted on the field and no file arrived: nothing is written over it, and it stays for them
    if (handed === "manual") return "manual";  // the person chose another file in that field: it stays, and is reported apart
    if (stale()) return false;  // the fill or the question moved on while the window worked: no copy of Hunter's own is made
    const bytes = Uint8Array.from(atob(file.data), (c) => c.charCodeAt(0));
    const transfer = new DataTransfer();
    transfer.items.add(new File([bytes], file.name, { type: "application/pdf", lastModified: Date.now() }));
    input.files = transfer.files;
    written = { file: input.files[0] || null };
    const ok = input.files.length === 1 && input.files[0].name === file.name;
    notify(input, true, stale);  // Lever uploads on change; dropzones read the files then
    return ok;
  }

  function block(event) {
    event.preventDefault();
    event.stopImmediatePropagation();
  }

  function guard(on) {
    guards += on ? 1 : -1;
    if (on && guards === 1) window.addEventListener("submit", block, true);
    if (!on && guards === 0) window.removeEventListener("submit", block, true);
  }

  // Only a choice (the option, the box's state) is remembered, never typed text or a file's name: those give null.
  const stateOf = (target) => (target instanceof HTMLInputElement && target.type === "checkbox" ? String(target.checked)
    : target instanceof HTMLTextAreaElement || target instanceof HTMLInputElement ? null : shownAnswer(target));
  // What a question shows as chosen, for judging that a rule's answer is still the one standing.
  function shownAnswer(target) {
    if (target instanceof HTMLSelectElement) return target.selectedOptions[0] ? optionText(target.selectedOptions[0]) : "";
    if (Array.isArray(target)) {
      const on = target.find((el) => el.checked);
      return on ? optionLabel(on) : "";
    }
    if (wd.isMenu(target)) return wd.shown(target);
    if (target instanceof HTMLInputElement || target instanceof HTMLTextAreaElement) return clean(target.value);
    // Two buttons pressed at once is no answer: the first one in the page is not the one that is chosen.
    const on = target ? target.querySelectorAll("button[aria-pressed=true], button[aria-checked=true]") : [];
    return on.length === 1 ? clean(on[0].textContent) : "";
  }

  // A menu drawn by script or a button pair without a pressed state has no value to read back: it is judged as before, by being answered.
  const stateful = (target) => target instanceof HTMLElement && !(target instanceof HTMLInputElement || target instanceof HTMLSelectElement
    || target instanceof HTMLTextAreaElement) && Boolean(target.querySelector("button[aria-pressed], button[aria-checked]"));
  const readable = (target) => target instanceof HTMLSelectElement || Array.isArray(target) || stateful(target) || wd.isDropdown(target)
    || (target instanceof HTMLInputElement && kindOf(target, "text") === "text");
  // The rule's answer still stands: a control the browser would send, the same question by the check made before the write, and
  // the chosen option still offered (an option in a disabled group counts as disabled).
  const stillApplied = (d, target, page, given) => Boolean(target && realControls(target).every((el) => el.isConnected && !el.matches(":disabled")))
    && sameQuestion(d, target, page, given)
    && !(target instanceof HTMLSelectElement && target.selectedOptions[0] && target.selectedOptions[0].matches(":disabled"))
    && (d.action === "tick" ? target.checked : d.action === "off" ? !target.checked : d.action === "fill" && readable(target) && (wd.isDropdown(target) ? wd.chosen(target, d.choices || d.value) : shownAnswer(target) === d.value));

  // The window's marks are an attribute drawn by one style rule of this script, never an inline style: taking it off removes the
  // attribute and touches nothing the page drew. A rebuilt copy may carry the attribute, so it shows the mark until the next pass; an inline !important outline of the page wins over it.
  const [MARK, markedAt] = ["data-mi-busqueda-regla", new WeakMap()];
  function unmark(target) {
    for (const node of new Set([markedAt.get(target), shown(target, true), Array.isArray(target) ? common(target) : target])) node?.removeAttribute(MARK);
  }

  // files: {resume, note}, the PDFs the app sent. track: the window's main document only; the CV field filled there is the
  // candidate for the application form (a cover letter never is). vacancy: the application addresses the app knows for the
  // chosen vacancy. page: the address the plan was asked for; navigating while pending ends the reading. onlyEmpty (a
  // step that appeared later): controls already answered are skipped.
  async function apply(decisions, files, { onlyEmpty = false, track = false, current: live = () => true, vacancy: given, page = location.href, windowOnly = false, stop = () => false, strict = false, handOff, reading: at } = {}) {
    const replaced = () => at !== undefined && at !== reading;  // a plan belongs to the reading that asked for it
    const results = [];
    const [attached, pass] = [new Map(), {}];  // pass.taken: the person took a Workday box over during this pass
    guard(true);
    try {
      for (const d of decisions) {
        if (stop(d) || replaced()) break; // the person took the page back, or the control is no longer the one asked about: not one more write
        const target = controls.get(d.id);
        const key = (readings.get(d.id) || {}).key;
        const rule = d.origin === "regla";
        // A question the rule marked and that is no longer the rule's answer (revoked, or the door now leaves it) loses its mark.
        if (windowOnly && !rule && of(key).rule) {
          of(key).rule = null;
          if (target) unmark(target);
        }
        if (onlyEmpty && d.action !== "off") {
          // A question a rule already settled is never written again: if the person corrected it, or it no longer holds what
          // the rule put there, it is theirs now. One that still stands stays in the panel, so the next step does not drop it.
          if (d.origin === "regla" && (of(key).by || of(key).rule)) {
            if (!of(key).by && of(key).rule === `${d.action}\n${d.value}` && stillApplied(d, target, page, given)) results.push({ ...d, key, done: true });
            else {
              if (target) unmark(target);
              results.push({ ...d, key, done: false, note: of(key).by ? whose(key) : "La página cambió esta respuesta: revísala tú." });
            }
            continue;
          }
          const members = target ? (wd.isDropdown(target) ? [target] : realControls(target)) : [];  // any member of a group may be the one the page changed
          if (answered(target)) {
            // A control the page reused for another question: the answer it holds is the earlier question's unless it is what this one's saved answer says, so it stays with the person, on every later reading too.
            if (members.some((el) => owed.has(el))) {
              if (d.action === "fill" && (wd.isDropdown(target) ? wd.chosen(target, d.choices || d.value) : shownAnswer(target) === d.value)) members.forEach((el) => owed.delete(el));
              else results.push({ ...d, key, done: false, owed: true, target: members.find((el) => owed.has(el)), note: "La pregunta cambió y el campo conserva una respuesta: revísala tú." });
            }
            continue;
          }
          members.forEach((el) => owed.delete(el));
        }
        // The question is the one described: a control the page changed to another while Hunter waited is never written.
        const asked = windowOnly && d.action !== "leave" && target ? realControls(target) : [];
        const moved = () => asked.some((el) => askedOf.has(el) && questionOf(el) !== askedOf.get(el));  // the control now asks another question than the one described
        if (moved()) {
          if (target) unmark(target);  // an earlier reading's mark no longer describes this question
          results.push({ ...d, key, done: false, note: "La pregunta cambió mientras Hunter trabajaba: revísala tú." });
          continue;
        }
        if (wd.type(target) !== (["listbox", "prompt"].find((t) => t === (entries.get(d.id) || {}).type) || "")) { results.push({ ...d, key, done: false }); continue; }  // the page reused the control for another kind
        if (wd.isMenu(target) && answered(target)) continue;
        if (pass.taken && (d.action === "fill" || d.action === "tick")) { results.push({ ...d, key, done: false }); continue; }  // the person has a Workday box: nothing opens or focuses another; a question already answered was skipped above
        const candidate = track && d.action === "file" && d.which === "resume";
        const owner = candidate && target ? target.form : null; // before the page hears of the file: its handlers may move it
        written = null;
        const nameBefore = target && !Array.isArray(target) ? target.name || "" : "";
        const typeBefore = target && !Array.isArray(target) ? (target.type || "").toLowerCase() : "";
        const stale = rule && !(windowOnly && current(d, target, page, given));  // a rule never writes into a question that changed
        writingNow = target ? realControls(target) : [];  // this script's own events for this question are not the person's edits
        let done;
        try {
          done = stale ? false : d.action === "fill" ? await fill(target, rule && d.choices ? d.choices : d.value, labels.get(d.id), () => stop(d) || replaced() || moved(), strict, rule, d.label || labels.get(d.id), pass)
            : d.action === "tick" ? windowOnly && tick(d.id, target)
            : d.action === "off" ? windowOnly && boxIsUsable(d.id, target) && !target.checked  // «keep it off»: a box the page already ticked is the person's to settle
            : d.action === "file" ? await attach(target, (files || {})[d.which], d.which, handOff, () => windowOnly && (stop(d) || moved())) : false;
        } finally {
          writingNow = [];
          if (windowOnly && target) of(key).last = stateOf(target);  // the answer after this script's own write, so a person's change back to the earlier state still counts
        }
        if (done && windowOnly && moved()) {  // the question changed while the write was under way: nothing of it is kept as the application's
          if (target) unmark(target);  // an earlier reading's mark no longer describes this question
          results.push({ ...d, key, done: false, note: "La pregunta cambió mientras Hunter trabajaba: revísala tú." });
          continue;
        }
        if (done && target && track) decided.set(target, remember(target, d, labels.get(d.id), written, nameBefore, typeBefore));
        if (done === null) continue;  // the person answered this menu themself while Hunter waited, before any option was pressed: nothing was left undone
        results.push({ ...d, key, done });
        if (candidate && done === true && owner) attached.set(target, owner);
      }
    } finally {
      setTimeout(() => guard(false), 1500); // first: nothing below may keep the person's send blocked
      // A newer fill's, a finished journey's, or a reworded field's file identity is never put back.
      const sound = !windowOnly || (live() && !stop() && [...attached.keys()].every((el) => !askedOf.has(el) || questionOf(el) === askedOf.get(el)));
      if (attached.size && sound) {
        const known = application instanceof WeakRef ? application.deref() : undefined;
        const other = known && known.isConnected && !attached.has(known);
        const [[file, owner]] = [...attached];
        const unsure = application === "many" || attached.size > 1 || other;
        application = unsure ? "many" : new WeakRef(file);
        applicationForm = unsure ? undefined : new WeakRef(owner);
        vacancy = unsure ? undefined : given;
        applicationPage = unsure ? undefined : page;
      }
      if (track && windowOnly && live() && !stop()) identify(given, page);  // a newer fill's identity is never put back
    }
    // Only an answer that still shows the rule's option, after every write of this pass, is listed as done and kept as the rule's.
    for (const r of results) {
      const target = controls.get(r.id);
      if (!(windowOnly && r.origin === "regla" && r.done)) continue;
      const key = (readings.get(r.id) || {}).key;
      // A person's edit while Hunter waited on another field stays theirs even if they chose the saved value again.
      if (!of(key).by && stillApplied(r, target, page, given)) { Object.assign(of(key), { rule: `${r.action}\n${r.value}`, ruled: true }); if (stateful(target) || wd.isDropdown(target)) followPair(key, target, r.choices || r.value); }
      else { r.done = false; unmark(target); }
    }
    return results;
  }

  // The step's page and vacancy the manual check reads: nothing is written or counted by this.
  function identify(given, page) {
    [pageVacancy, pagePage] = win.onPage([], given, page) ? [given, page] : [undefined, undefined];
  }

  // A button pair's selection changed by the page itself after Hunter's write (the person's own press reaches edited first), or a Workday list's answer changed from its list (drawn outside the button, so edited() never sees it: the person's when they opened the list themself), leaves the rule's mark and row; this only reads the selection and never answers again.
  function followPair(key, target, value) {
    const [menu, opened] = [wd.isDropdown(target), wd.opened(target)];
    const watcher = new MutationObserver(() => setTimeout(() => {
      if (!of(key).rule) return watcher.disconnect();
      if (menu ? wd.chosen(target, value) : shownAnswer(target) === value) return;
      watcher.disconnect(); Object.assign(of(key), { by: opened() ? "person" : "page", last: stateOf(target), rule: null }); correct(key, target, true);
    }, 0));
    for (const button of realControls(target)) watcher.observe(button, menu ? { childList: true, subtree: true, characterData: true } : { attributes: true, attributeFilter: ["aria-pressed", "aria-checked", "class"] });
  }

  // Multi-step forms (Workday): when the page swaps in another step, call back
  // so it fills too. Watching never presses: in the form window only avanzar_ventana.js presses a Workday step; the extension leaves it to the person.
  function watchSteps(callback, { titled = () => false, questions = null, baseline = null } = {}) {
    const fields = () => [...document.querySelectorAll("input, select, textarea, button[aria-haspopup=listbox]")]
      .filter((el) => el.type !== "hidden" && visible(el) && (!(el instanceof HTMLButtonElement) || wd.isDropdown(el)))
      .map((el) => wd.signature(el) ?? (el.getAttribute("data-automation-id") || el.name || el.id)).join("|");
    // The window only: a step that reuses the same controls has its own title, compared between two readings made while the confirmed page lasts.
    const titles = () => (titled() ? [...document.querySelectorAll("h1, h2")].filter(visible).map((n) => n.textContent.trim()).join("/") : null);
    // The window only: the questions' own text as the fill reads it (`questions`), so a reworded question in the same step is read again.
    const signature = () => ({ fields: fields(), titles: titles(), questions: questions ? questions() : null });
    const differs = (a, b) => a.fields !== b.fields || (a.titles !== null && b.titles !== null && a.titles !== b.titles)
      || (a.questions !== null && b.questions !== null && a.questions !== b.questions);
    // The window has already confirmed the role's own Workday page, so a step with a single question is a form too.
    const present = () => hasForm() || (titled() && [...document.querySelectorAll("input:not([type=hidden]), textarea, select")].some(visible));
    let last = signature();
    // What the first fill read is the baseline: a question that changed while that fill ran is read again.
    if (baseline !== null && questions) last.questions = baseline;
    let timer = 0;
    let runs = 0;
    const recheck = () => {
      // The window's reading is scheduled, not debounced: a page that keeps changing some other text still gets its questions read.
      if (questions && timer) return;
      clearTimeout(timer);
      timer = setTimeout(async () => {
        timer = 0;
        const now = signature();
        if (!differs(now, last) || !present() || runs >= 20) return;
        runs += 1;
        last = now;
        let done = null;
        try {
          done = await callback();
        } finally {
          last = signature();
          // The window's fill says which questions it read: one reworded while it ran is read again.
          if (done && questions && typeof done.readKey === "string") last.questions = done.readKey;
          if (differs(signature(), last)) recheck();
        }
      }, 600);
    };
    const observer = new MutationObserver(recheck);
    // A step may be swapped by adding nodes or by showing hidden ones.
    // The window also watches the signals a question is read from: a text node's content and the attributes that name a control.
    observer.observe(document.body, { childList: true, subtree: true, attributes: true, characterData: Boolean(questions),
                                      attributeFilter: ["hidden", "style", "class", "aria-hidden", ...(questions ? ["aria-label", "aria-labelledby", "title", "placeholder", "label"] : [])] });
    if (differs(signature(), last)) recheck();
    return () => observer.disconnect();
  }

  function shown(target, strict = false) {
    // A rule's mark stays on the question itself or its own visible label: a hidden menu, group or box has nothing to
    // outline, and its visible ancestor (up to the whole form) holds other questions.
    if (strict) {
      const own = Array.isArray(target) ? common(target) : target;
      if (own && own !== document.body && visible(own)) return own;
      return own instanceof HTMLInputElement ? [...(own.labels || [])].find(visible) || null : null;
    }
    let node = Array.isArray(target) ? common(target) : target;
    while (node && node !== document.body && !visible(node)) node = node.parentElement;
    return node && node !== document.body ? node : null;
  }

  // A field Hunter filled from one of the person's own standing answers is outlined in dashed green, to review apart.
  // The form window draws all its marks (green, amber) with the attribute, so none can hide another or erase a page's outline.
  function mark(id, ok, origin, inWindow = false) {
    const target = controls.get(id);
    const node = shown(target, origin === "regla" || inWindow);
    if (!node) return;
    if (origin === "regla" || inWindow) {
      if (!document.getElementById("mi-busqueda-marca")) {
        const style = el("style", `[${MARK}] { outline-offset: 2px !important; } [${MARK}=verde] { outline: 3px dashed #1a7f37 !important; } [${MARK}=ambar] { outline: 3px solid #c47f00 !important; } [${MARK}=lista] { outline: 3px solid #1a7f37 !important; }`);
        style.id = "mi-busqueda-marca";
        document.head.append(style);
      }
      node.setAttribute(MARK, !ok ? "ambar" : origin === "regla" ? "verde" : "lista"); markedAt.set(controls.get(id), node);
      return;
    }
    node.style.setProperty("outline", `3px solid ${ok ? "#1a7f37" : "#c47f00"}`, "important");
    node.style.setProperty("outline-offset", "2px", "important");
  }

  // A field whose file the person chose is theirs: it loses the pending outline Hunter gave it. Only a row that keeps its own
  // control (target) is cleared, since an id may name another control once describe() has run again.
  function unmarkChosen(summary) {
    for (const item of summary.chosen || []) if (item.target) unmark(item.target);
  }

  function el(tag, text, css) {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    if (css) node.style.cssText = css;
    return node;
  }

  const REASONS = { password: "Hay una contraseña: ponla tú.", captcha: "Hay un captcha: resuélvelo tú.",
    forms: "No distingo cuál es el formulario de la solicitud: revísala tú.", custom: "Hay una pregunta que no sé leer: revísala tú.",
    buttons: "No distingo cuál es el botón que envía la solicitud: envíala tú cuando estés seguro.",
    upload: "No puedo comprobar que el CV salga con la solicitud: revísala tú.",
    "no-send": "No veo el botón que envía la solicitud: revísala tú." };

  // What is left for the person: the listed questions and the owed ones, each counted once (the panel's rows and the click read this same number).
  const pendingCount = () => (drawn ? drawn.left.filter((item) => !item.owed).length + owedList().length : Infinity);  // an owed row of apply() is one of owedList(), never counted twice
  function describeReading(r) {
    const list = (items) => items.slice(0, 5).join(", ") + (items.length > 5 ? ` y ${items.length - 5} más` : "");
    if (r.state === "filling") return "Hunter aún está llenando: espera y vuelve a comprobar.";
    if (r.state === "help") return `Necesito tu ayuda. ${REASONS[r.reason] || ""}`;
    if (r.state === "ready") return "Lista para tu clic: todo lo obligatorio está contestado y veo un solo botón que envía. Pulsa Enviar tú.";
    if (r.state === "step") {
      const waiting = !r.missing.length && !r.flagged.length && pendingCount() > 0 && pendingCount() !== Infinity;
      const todo = [waiting ? "quedan preguntas en «Te tocan»" : "", r.missing.length ? `falta: ${list(r.missing)}` : "", r.flagged.length ? `revisa: ${list(r.flagged)}` : ""].filter(Boolean);
      if (advances()) return `Es un paso intermedio${todo.length ? ` y ${todo.join("; ")}` : ""}. ${todo.length ? "Resuélvelo tú; " : ""}Hunter solo pulsa «Save and Continue» si el paso queda completo y no lo has tocado${todo.length ? "" : "; si no lo hace, púlsalo tú"}.`;
      return todo.length ? `Es un paso intermedio y ${todo.join("; ")}. Pulsa Siguiente tú cuando esté listo.`
        : "Es un paso intermedio y no veo nada obligatorio sin contestar. Pulsa Siguiente tú.";
    }
    if (r.state === "missing") return `Falta contestar: ${list(r.missing)}.`;
    return `La página marca algo para revisar: ${list(r.flagged)}.`;
  }

  // The parts of the open panel that change when the person chooses a file in a field left pending.
  let chosenBox = null, leftList = null, countLine = null, readingOut = null;
  function fillChosen(summary) {
    chosenBox.replaceChildren(...(summary.chosen || []).map((item) =>
      el("p", `Elegiste tú el archivo de «${item.label || "(sin etiqueta)"}»: Hunter no lo reemplazó.`, "margin:4px 0")));
  }
  function fillLeft(summary) {
    leftList.replaceChildren(...summary.left.map((item) => {
      const li = el("li", "", "margin:4px 0;cursor:pointer");
      li.append(el("b", item.label || "(sin etiqueta)"), el("span", ` · ${item.note || ""}`, "color:#6d6c66"));
      li.addEventListener("click", () => {
        const node = shown(item.target || controls.get(item.id));
        if (node) node.scrollIntoView({ block: "center", behavior: "smooth" });
      });
      return li;
    }));
  }
  // Changes the open panel in place (its rows, its mark and its count) so focus, scroll and the last reading stay; a reading
  // made before the change is marked as no longer current, never replaced by a new one. The page's outlines follow the summary
  // even when the person closed the panel.
  function update(summary) {
    summary = settle(summary);
    unmarkChosen(summary);
    if (!panelOpen() || !chosenBox || !leftList || !countLine) return false;
    countLine.textContent = `✓ Llené ${summary.filled.length} · ⚠ Te tocan ${summary.left.length}`;
    fillChosen(summary);
    fillLeft(summary);
    if (readingOut && readingOut.textContent && !readingOut.textContent.includes("Cambió algo")) {
      readingOut.textContent = `${readingOut.textContent.replace(/ Si cambias algo, vuelve a comprobar\.$/, "")} Cambió algo después: vuelve a comprobar.`;
    }
    return true;
  }

  // The window's panel is drawn from the bridge's own summary, which knows nothing of what the person or the page changed since: the
  // state per question does. A rule's answer that no longer stands is listed with what is left, and a row that names who changed
  // an answer names the last one to, whoever draws.
  function settle(summary) {
    if (summary.error || !summary.filled) return summary;
    const st = (item) => (item.key ? states.get(item.key) : undefined);
    const gone = (item) => item.origin === "regla" && st(item)?.ruled && st(item).rule === null;
    const renote = (item) => (st(item)?.by && /^(?:Lo cambiaste tú|La página cambió)/.test(item.note || "") ? { ...item, note: whose(item.key) } : item);
    return { ...summary, filled: summary.filled.filter((item) => !gone(item)),
      left: [...summary.left.map(renote), ...summary.filled.filter(gone).map((item) => ({ ...item, note: whose(item.key) }))] };
  }

  function panel(summary) {
    summary = settle(summary);
    const rowOf = (item) => ({ id: item.id, key: item.key || (readings.get(item.id) || {}).key, label: item.label, origin: item.origin, note: item.note, owed: item.owed, target: item.owed ? item.target : undefined });
    drawn = summary.error || typeof summary.check !== "function" ? null : { ...summary, filled: summary.filled.map(rowOf), left: summary.left.map(rowOf),
      agent: summary.agent && { ...summary.agent, filled: summary.agent.filled.map(({ label, note }) => ({ label, note })) },
      upload: summary.upload && { name: summary.upload.name, source: summary.upload.source },
      noteUpload: summary.noteUpload && { name: summary.noteUpload.name } };
    document.getElementById("mi-busqueda-panel")?.remove();
    chosenBox = leftList = countLine = readingOut = null;
    const host = el("div");
    host.id = "mi-busqueda-panel";
    const root = host.attachShadow({ mode: "closed" });
    // The panel paints its own light colours, so a page that declares light and dark must not recolour its controls.
    const box = el("div", "", "color-scheme:light;position:fixed;right:16px;bottom:16px;z-index:2147483647;width:340px;"
      + "max-width:calc(100vw - 32px);max-height:70vh;overflow:auto;background:#fff;color:#1c1c1a;border:2px solid #1f5f8b;border-radius:10px;padding:12px 14px;"
      + "font:13px/1.45 -apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif;box-shadow:0 6px 24px rgba(0,0,0,.2)");
    const close = el("button", "×", "float:right;border:0;background:none;font-size:18px;cursor:pointer;color:#6d6c66");
    close.setAttribute("aria-label", "Cerrar");
    close.addEventListener("click", () => { drawn = null; host.remove(); });
    box.append(close, el("div", "Hunter · Prellenado", "font-weight:700;font-size:14px"));
    if (summary.error) {
      box.append(el("p", summary.error, "color:#a33a2a"));
    } else {
      unmarkChosen(summary);
      // A page that only says thanks has no fill behind it: the lists are then empty and the line about them is left out.
      summary = { ...summary, filled: summary.filled || [], left: summary.left || [], warnings: summary.warnings || [] };
      if (summary.company) box.append(el("div", `${summary.company} · ${summary.title}`, "color:#6d6c66;margin-bottom:6px"));
      if (summary.company || summary.filled.length || summary.left.length) {
        countLine = el("p", `✓ Llené ${summary.filled.length} · ⚠ Te tocan ${summary.left.length}`, "font-weight:600;margin:6px 0");
        box.append(countLine);
      }
      const rules = summary.filled.filter((item) => item.origin === "regla");
      if (rules.length) {
        const own = el("details", "", "margin:4px 0");
        own.append(el("summary", `Con tu regla (${rules.length})`, "cursor:pointer;color:#1a7f37;font-weight:600"));
        const rows = el("ul", "", "padding-left:16px;margin:4px 0");
        for (const item of rules) rows.append(el("li", item.label || "(sin etiqueta)", "margin:2px 0"));
        own.append(rows);
        box.append(own);
      }
      if (summary.upload) box.append(el("p", `CV subido: ${summary.upload.name} (${summary.upload.source})`, "margin:4px 0"));
      chosenBox = el("div");
      box.append(chosenBox);
      fillChosen(summary);
      if (summary.noteUpload) box.append(el("p", `Nota subida como archivo: ${summary.noteUpload.name}`, "margin:4px 0"));
      if (summary.working) box.append(el("p", summary.working, "color:#1f5f8b;margin:4px 0"));
      if (summary.agent) {
        box.append(el("p", `Agente: llenó ${summary.agent.filled.length} más (revísalo)`, "font-weight:600;margin:6px 0 2px"));
        for (const item of summary.agent.filled) box.append(el("p", `✓ ${item.label} · ${item.note || ""}`, "margin:2px 0;color:#1a7f37"));
        for (const text of summary.agent.helps) box.append(el("p", `⚠ ${text}`, "color:#a35f00;margin:4px 0"));
        if (summary.agent.error) box.append(el("p", summary.agent.error, "color:#a33a2a;margin:4px 0"));
      }
      for (const warning of summary.warnings) box.append(el("p", `⚠ ${warning}`, "color:#a35f00;margin:4px 0"));
      if (summary.notice) box.append(el("p", summary.notice, "font-weight:600;margin:6px 0"));
      leftList = el("ul", "", "padding-left:16px;margin:6px 0");
      fillLeft(summary);
      box.append(leftList);
    }
    const note = el("p", summary.after || (summary.sending ? "Hunter está enviando esta vacante con el permiso que le diste."
      : advances() ? "Si «Te tocan» tiene preguntas, resuélvelas tú primero. Si el paso queda completo, Hunter puede pulsar «Save and Continue»; si no lo hace, púlsalo tú. En Revisión, revisa todo y pulsa Enviar tú: Hunter no envió la solicitud."
        : "Revisa todo, resuelve el captcha si lo hay y pulsa Enviar tú. Hunter no envió la solicitud."),
      "font-weight:600;color:#1f5f8b;margin:8px 0 0");
    // Only the form window passes `check`: a reading on the person's own press, never on a timer, that presses nothing.
    if (typeof summary.check === "function") {
      const out = el("p", "", "margin:6px 0;font-weight:600");
      out.setAttribute("aria-live", "polite");
      readingOut = out;
      const again = el("button", "Comprobar ahora", "margin:8px 0 0;padding:8px 12px;min-height:44px;cursor:pointer;"
        + "background:#fff;color:#1c1c1a;border:1px solid #1f5f8b;border-radius:6px;font:inherit");
      again.addEventListener("click", () => {
        // A reading that cannot be made replaces the old answer: a stale «Lista» must never stand.
        note.textContent = "Hunter no envió la solicitud al comprobarla: el clic es tuyo.";
        try {
          out.textContent = `Última comprobación: ${describeReading(summary.check())} Si cambias algo, vuelve a comprobar.`;
        } catch (error) {
          out.textContent = "No pude comprobar esta página: revísala tú.";
        }
      });
      box.append(again, out);
    }
    if (!summary.notice && !summary.error) box.append(note); // the normal fill instructions must not read like a retry
    root.append(box);
    document.documentElement.append(host);
  }

  const PAGE_ERRORS = "[role=alert], [aria-live=assertive], [class*='error' i], [id*='error' i]";

  // What the person could press: shown, enabled and not inert or fully transparent.
  const faded = (n) => { for (let node = n; node; node = node.parentElement) if (getComputedStyle(node).opacity === "0") return true; return false; };
  // A control the mouse cannot reach (no box, or pointer-events off for it and everything inside it) is not pressable either.
  const reachable = (b) => [...b.getClientRects()].some((r) => r.width > 0 && r.height > 0)
    && (getComputedStyle(b).pointerEvents !== "none"
      || [...b.querySelectorAll("*")].some((c) => getComputedStyle(c).pointerEvents !== "none" && getComputedStyle(c).visibility !== "hidden"
        && [...c.getClientRects()].some((r) => r.width > 0 && r.height > 0)));
  const usable = (b) => visible(b) && !b.matches(":disabled") && !b.closest("[inert], [aria-disabled=true]") && !faded(b) && reachable(b);

  // The form window on a Workday tenant's own page, where avanzar_ventana.js presses «Save and Continue» for the person.
  const advances = () => window === window.top && typeof globalThis.HunterAvanzar === "object";

  function hasForm() {
    return document.querySelectorAll("input:not([type=hidden]), textarea, select").length >= 2 || wd.present();
  }

  // Whether the person can see this control or, for a radio or checkbox the page draws its own way, its label: nothing
  // from the control up is display none, hidden, or fully transparent, and it takes up room. A file input is exempt (pages
  // hide it behind a button).
  function seen(node) {
    const clear = (n) => {
      for (let e = n; e instanceof Element; e = e.parentElement) {
        const style = getComputedStyle(e);
        if (style.display === "none" || style.visibility === "hidden" || Number(style.opacity) === 0) return false;
      }
      const box = n.getBoundingClientRect();
      return box.width > 0 && box.height > 0;
    };
    if (node.type === "file") return true;
    if (node.type === "radio" || node.type === "checkbox") return clear(node) || [...(node.labels || [])].some(clear);
    return visible(node) && clear(node);
  }


  const panelOpen = () => Boolean(document.getElementById("mi-busqueda-panel"));

  const wd = globalThis.MiBusquedaWorkday({ alone, byIds, clean, labelOf, nearby, native, notify, ownText, pause, press, pressable, usable, visible });

  // The window's reading and the form agent's scope (form_window.js, injected by the window only): what the extension's own
  // script never needs. The getters give it the live state of this script, never a copy.
  const win = typeof globalThis.MiBusquedaWindow === "function" ? globalThis.MiBusquedaWindow({
    get controls() { return controls; }, get labels() { return labels; }, get application() { return application; }, get entries() { return entries; }, get guards() { return guards; },
    get applicationForm() { return applicationForm; }, get applicationPage() { return applicationPage; }, get vacancy() { return vacancy; }, get pageVacancy() { return pageVacancy; }, get pagePage() { return pagePage; }, wd,
    get decided() { return decided; }, typedIn, digests, labelOf, EDITABLE, IGNORE, PAGE_ERRORS, SKIP, YES_NO, agentSafe, alone, answered, clean, common, nearby, norm, optionLabel, ownLabelText, quietText, seen, usable, visible }) : { expose: {} };

  globalThis.MiBusquedaForm = Object.freeze({ ...win.expose, pending: pendingCount, describe, reading: () => reading, apply, mark, panel, panelOpen, hasForm, press, watchSteps, questionOf, identify, owedRows, owedCount: () => owedList().length, update, targetOf: (id) => controls.get(id) });
})();
