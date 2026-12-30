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
  // A field the page itself says is a trap for robots (not a question that names robots): a person never sees it, so it is never
  // filled and never listed as theirs. The same words as `ROBOTS` in tooling/respuestas_datos.py (a test ties the two).
  const ROBOTS = /\bfor\s+robots?\s+only\b|\brobots?\s+only\b|\b(?:this|the)\s+(?:input|field)\s+is\s+for\s+robots?\b|\bif\s+you(?:'|\u2019)?re\s+(?:a\s+)?human\b/i;
  // Workday's own lists, recognised only on a Workday tenant's page: a button that opens a role=listbox, and a prompt whose search box
  // takes typed text before it offers options. Only the page's top frame counts.
  const PROMPT = "[data-automation-id=multiSelectContainer]";
  const inWorkday = () => window === window.top && /^[a-z0-9-]+\.(?:wd\d+\.)?myworkdayjobs\.com$/i.test(location.hostname);
  const isDropdown = (n) => n instanceof HTMLButtonElement && inWorkday() && (n.getAttribute("aria-haspopup") || "").toLowerCase() === "listbox";
  const promptOf = (n) => (n instanceof HTMLInputElement && inWorkday() && n.getAttribute("data-automation-id") === "searchBox" ? n.closest(PROMPT) : null);
  // Only a whole «nothing chosen» text counts as empty: an answer that merely starts with «Select» is the person's.
  const EMPTY_MENU = /^(?:select one|select|choose one|choose|seleccionar|selecciona una opci[oó]n|seleccione una opci[oó]n)?$/i;
  // A month, year or calendar picker belongs to its date, which stays the person's.
  // An automation id names a date only by whole words (dateSectionMonth), so «candidate» is no date.
  const dateWord = (id) => id.replace(/([a-z])([A-Z])/g, "$1 $2").split(/[^a-z0-9]+/i).some((w) => /^(?:date|calendar)$/i.test(w));
  function isDate(button, label) {
    const bare = label.replace(/\s*\*$|\s+required$/gi, "").trim();
    if (/^(?:month|year|day|mes|a[nñ]o|d[ií]a)$/i.test(bare) || /\b(?:date|calendar|fecha|calendario)\b/i.test(label)) return true;
    for (let node = button; node && node !== document.body; node = node.parentElement) {
      if (dateWord(node.getAttribute("data-automation-id") || "")) return true;
    }
    return false;
  }
  // Question and option equality, as `_N` of tooling/respuestas_datos.py judges it: whole text, NFKC, lower-cased, accents dropped only from
  // Latin letters, a dash between letters read as a space, the right quote as an apostrophe, edge punctuation ignored. The one difference
  // is case folding (toLowerCase keeps ß where Python folds it to ss), which can only make two equal texts unequal, never the reverse.
  const same = (a, b) => {
    const form = (t) => clean(t).normalize("NFKC").toLowerCase().replace(/\u2019/g, "'").normalize("NFD").replace(/(\p{Script=Latin})\p{M}+/gu, "$1").normalize("NFC")
      .replace(/(?<=[\p{L}\p{N}_])[\u2010-\u2015-](?=[\p{L}\p{N}_])/gu, " ").replace(/\s+/g, " ").replace(/^[\s.,:;!?\u00bf\u00a1*"']+|[\s.,:;!?\u00bf\u00a1*"']+$/g, "");
    return form(a) === form(b) && form(a) !== "";
  };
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
  let appForm, appAction;  // the one form that holds every described control (null: none or several) and its destination then
  let writingNow = [], guards = 0, watching = false;  // writingNow: the real controls of the question this script is writing: only their events are its own
  // One state per question, by its identity (text, field name, destination: a replaced node keeps it): the rule answer this script put
  // there as "action\nvalue" (null once it no longer stands), whether a rule's answer ever stood, who changed the answer last (null,
  // "person" for a real user action, "page" for any other event) and the answer last read, which tells a change of selection from a notification.
  const states = new Map();
  const of = (key) => states.get(key) || states.set(key, { rule: null, ruled: false, by: null, last: null }).get(key);
  const whose = (key) => { const s = of(key); return s.by === "person" ? `Lo cambiaste tú: ${s.ruled ? "ya no es tu regla." : "revísala."}` : "La página cambió esta respuesta: revísala tú."; };
  // The CV field the window's prefill filled is the one positive sign of the application's form; "many" is sticky (a later partial fill cannot tell which of two is the vacancy's).
  let application, applicationForm;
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
  let vacancy; // {destinations}: the application addresses the app recognises for the chosen vacancy, sent with the answer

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

  // A Workday menu button's own name reads «<question> <answer> Required», so it carries the person's answer: the question comes only
  // from a real label, the name of a group that holds this one question, or the text beside it. The button's own name serves only
  // when the visible answer is exactly its tail; otherwise the question is unknown and the menu is left alone.
  function dropdownLabel(button, strict) {
    if (button.labels && button.labels.length) {
      const text = clean([...button.labels].map(ownText).join(" "));
      if (text) return text;
    }
    const group = button.closest("[role=group]");
    const ids = group ? String(group.getAttribute("aria-labelledby") || "").split(/\s+/).filter((id) => {
      const node = id && document.getElementById(id);
      return node && !node.contains(button) && !button.contains(node);
    }).join(" ") : "";
    const named = group && alone(group, [button]) && (byIds(ids) || clean(group.getAttribute("aria-label")));
    const near = named || nearby(button.parentElement, [button], strict);
    if (near) return near;
    const [name, answer] = [clean(button.getAttribute("aria-label")).replace(/\s*\brequired$/i, ""), clean(button.textContent)];
    return answer && name.length > answer.length && name.endsWith(` ${answer}`) ? clean(name.slice(0, -answer.length)) : "";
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
    if (promptOf(el)) return "menu";
    if (el.getAttribute("role") === "combobox" && (popup === "listbox" || popup === "true")) return "menu";
    if (el.getAttribute("role") === "combobox" || auto === "list" || auto === "both") return "combobox";
    return "text";
  }

  // windowOnly: the form window's reading, which also records what the standing answers are judged on and watches the
  // person's edits; the extension's reading is the one it always was.
  function describe({ windowOnly = false } = {}) {
    [controls, labels, readings, appForm] = [new Map(), new Map(), new Map(), null];
    if (windowOnly) { wholeOptions = true; watchEdits(); }
    const [out, groups] = [[], new Map()];
    for (const el of document.querySelectorAll("input, select, textarea")) {
      const type = (el.type || "").toLowerCase();
      const name = el.getAttribute("name") || el.getAttribute("data-automation-id") || el.id || "";
      if (SKIP.has(type) || el.disabled || IGNORE.test(name) || IGNORE.test(el.className || "")) continue;
      if (type !== "file" && (el.readOnly || !visible(el))) continue;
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
      const entry = { id: `f${out.length}`, kind: kindOf(el, type), type, name, label: labelOf(el, windowOnly), options: [] };
      if (promptOf(el)) entry.type = "prompt";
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
    // Workday's menus are buttons, not fields: each is one question whose options exist only while its list is open, so none is offered here.
    for (const button of document.querySelectorAll("button[aria-haspopup]")) {
      if (!isDropdown(button) || button.disabled || !visible(button) || button.closest("select")) continue;
      const label = dropdownLabel(button, windowOnly);
      if (!label || isDate(button, label)) continue;
      const entry = { id: `f${out.length}`, kind: "menu", type: "listbox", name: button.getAttribute("data-automation-id") || button.id || "", label, options: [] };
      if (windowOnly && win.ownRequired([button], label)) entry.required = true;
      controls.set(entry.id, button);
      out.push(entry);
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
    // Whatever the control's kind, a field the page marks as for robots is dropped before anything reads or fills it.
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
    const forms = new Set(out.flatMap((entry) => realControls(controls.get(entry.id)).map((el) => el.form)));
    appForm = forms.size === 1 && !forms.has(null) ? [...forms][0] : null;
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
    const label = Array.isArray(target) ? groupLabel(target, true) : isDropdown(target) ? dropdownLabel(target, true) : first === target ? labelOf(target, true) : nearby(target, items);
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

  const sameList = (a, b) => a.length === b.length && a.every((el, i) => el === b[i]);

  // Every radio or checkbox the page has under the group's name and type, in any form: the group as the browser sees it.
  const peersOf = (first) => (first.name ? [...document.getElementsByName(first.name)].filter((el) => el.type === first.type) : [first]);

  // The real controls behind a question: its radios, its Yes/No buttons, or the control itself.
  function realControls(target) {
    if (Array.isArray(target)) return target;
    if (isDropdown(target)) return [target];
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
    if (isDropdown(target)) return [];
    return target instanceof HTMLElement && !(target instanceof HTMLInputElement) ? [...target.querySelectorAll("button")].map((b) => clean(b.textContent)) : [];
  }

  // A control the person touched, even if they put it back as it was, is theirs; this script's own writes are not edits.
  function edited(event) {
    const hit = event.target;
    if (!(hit instanceof Element) || writingNow.some((el) => el === hit || el.contains(hit))) return;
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

  function notify(el) {
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
    el.dispatchEvent(new FocusEvent("focusout", { bubbles: true }));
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
    if (!appForm || now.form !== appForm || now.action !== appAction || !now.sends || !items.every((el) => el.form === appForm)) return false;
    if (d.category === "consent_required" && !now.required) return false;
    // The form hid the question, or the very option the rule would choose, while Hunter waited: nothing is written or marked.
    if (!now.shown || now.shown !== was.shown || (d.action === "fill" && !optionSeen(d, target))) return false;
    // The vacancy as this reading's answer named it, never one remembered from an earlier pass.
    return Boolean(given) && win.isApplicationRoute(appAction, appForm, given);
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
    if (d.action !== "fill") return true;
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

  // The one option of a Workday list whose whole text is the wanted one, by the equality the standing answers use.
  function exactOption(box, value) {
    const found = [...box.querySelectorAll("[role=option]")].filter((o) => same(o.textContent, value));
    return found.length === 1 && pressable(found[0]) ? found[0] : null;
  }

  const listboxes = () => new Set([...document.querySelectorAll("[role=listbox]")].filter(visible));
  const SELECTED = "[data-automation-id=selectedItem]";

  // The list this control opened: the one its aria-controls or aria-owns names, else the one list that was not on the page before the
  // control was pressed and that is tied to the question: named by the control's id (aria-labelledby) or drawn inside the question's own
  // container. A list that was already open, two new ones or a new one tied to nothing belong to no one in particular: none is chosen.
  function listFor(control, before, owner) {
    const ids = `${control.getAttribute("aria-controls") || ""} ${control.getAttribute("aria-owns") || ""}`.split(/\s+/).filter(Boolean);
    if (ids.length) {
      const named = ids.map((id) => document.getElementById(id)).filter((n) => n && n.getAttribute("role") === "listbox" && visible(n));
      return named.length === 1 ? named[0] : null;
    }
    const tied = (n) => owner.contains(n) || (control.id && String(n.getAttribute("aria-labelledby") || "").split(/\s+/).includes(control.id));
    const fresh = [...listboxes()].filter((n) => !before.has(n));
    return fresh.length === 1 && tied(fresh[0]) ? fresh[0] : null;
  }

  // Waits up to a second and a half for the option, and gives up early only on a list that already shows options without the wanted one.
  async function awaitOption(find, value, stop) {
    let [box, wanted] = [null, null];
    for (let tries = 0; tries < 15 && !wanted; tries += 1) {
      await pause(100);
      box = find();
      wanted = box && exactOption(box, value);
      if (box && !wanted && tries >= 3 && box.querySelector("[role=option]")) break;
    }
    return stop() ? { box, wanted: null } : { box, wanted };
  }

  // Workday's menu button: open it and choose the one option whose text is the wanted one. A button that already shows an answer is
  // the person's, and the button, its answer and its question are checked again before the option is pressed: a page may reuse the
  // button for another question while the list opens.
  async function chooseDropdown(button, value, label, stop = () => false) {
    const free = () => usable(button) && EMPTY_MENU.test(clean(button.textContent)) && same(dropdownLabel(button, true), label);
    if (!free()) return false;
    const [owner, before] = [button.parentElement || button, listboxes()];
    if (!press(button, { kind: "open", owner, label })) return false;
    const { box, wanted } = await awaitOption(() => (button.isConnected ? listFor(button, before, owner) : null), value, stop);
    if (!wanted || !free() || !press(wanted, { kind: "option", owner, listbox: box, label })) {
      button.blur();
      return false;
    }
    await pause(50);
    return same(button.textContent, value);
  }

  // Workday's multiselect prompt: type exactly the wanted text in an empty search box, then choose the one new option that shows
  // it. The text goes nowhere else. Anything the person does meanwhile (a key of their own in the box, an option chosen, the question
  // replaced) ends the attempt without choosing, and the text is taken back out only while it is still the one Hunter typed.
  async function choosePrompt(input, value, label, stop = () => false) {
    const owner = promptOf(input);
    if (!owner || !usable(input) || input.readOnly || input.value !== "" || owner.querySelector(SELECTED)) return false;
    const before = listboxes();
    let theirs = false;
    const watch = (e) => { if (e.isTrusted) theirs = true; };  // Hunter's own events are untrusted, a person's are not
    input.addEventListener("input", watch, true);
    input.focus();
    native.input.call(input, value);
    notify(input);
    try {
      const { box, wanted } = await awaitOption(() => (input.isConnected ? listFor(input, before, owner) : null), value, stop);
      const mine = () => !theirs && input.isConnected && input.value === value && usable(input) && !input.readOnly && !owner.querySelector(SELECTED)
        && same(labelOf(input, true), label);
      if (!wanted || !mine() || !press(wanted, { kind: "option", owner, listbox: box, label })) {
        if (!theirs && input.isConnected && input.value === value) {
          native.input.call(input, "");
          notify(input);
        }
        input.blur();
        return false;
      }
    } finally {
      input.removeEventListener("input", watch, true);
    }
    await pause(50);
    return [...owner.querySelectorAll(SELECTED)].some((n) => same(n.textContent, value));
  }

  // Whether the person (or an earlier fill) already answered this control.
  function answered(target) {
    if (isDropdown(target)) return !EMPTY_MENU.test(clean(target.textContent));
    if (promptOf(target)) return Boolean(promptOf(target).querySelector(SELECTED)) || target.value !== "";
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

  async function fill(target, value, label, stop = () => false, strict = false, rule = false) {
    if (Array.isArray(target)) return chooseRadio(target, value, label);
    if (!target || !target.isConnected) return false;
    if (isDropdown(target)) return chooseDropdown(target, value, label, stop);
    if (promptOf(target)) return choosePrompt(target, value, label, stop);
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
  async function attach(input, file, which, handOff) {  // handOff(input, file, which, noted): `noted` takes the File the window's delivery put in the field
    if (!(input instanceof HTMLInputElement) || input.type !== "file" || !input.isConnected || !file) return false;
    let delivered = null;  // the first File the window's own picker put in; kept only once the window confirms the delivery
    const handed = handOff ? await handOff(input, file, which, (first) => { delivered = delivered || first; }) : false;
    if (handed === true) { written = { file: delivered }; return true; }
    if (handed === "held") return false;  // the person acted on the field and no file arrived: nothing is written over it, and it stays for them
    if (handed === "manual") return "manual";  // the person chose another file in that field: it stays, and is reported apart
    const bytes = Uint8Array.from(atob(file.data), (c) => c.charCodeAt(0));
    const transfer = new DataTransfer();
    transfer.items.add(new File([bytes], file.name, { type: "application/pdf", lastModified: Date.now() }));
    input.files = transfer.files;
    written = { file: input.files[0] || null };
    const ok = input.files.length === 1 && input.files[0].name === file.name;
    notify(input);  // Lever uploads on change; dropzones read the files then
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
    if (isDropdown(target)) return clean(target.textContent);
    if (promptOf(target)) return [...promptOf(target).querySelectorAll(SELECTED)].map((n) => clean(n.textContent)).join(", ");
    if (target instanceof HTMLInputElement || target instanceof HTMLTextAreaElement) return clean(target.value);
    // Two buttons pressed at once is no answer: the first one in the page is not the one that is chosen.
    const on = target ? target.querySelectorAll("button[aria-pressed=true], button[aria-checked=true]") : [];
    return on.length === 1 ? clean(on[0].textContent) : "";
  }

  // A menu drawn by script or a button pair without a pressed state has no value to read back: it is judged as before, by being answered.
  const stateful = (target) => target instanceof HTMLElement && !(target instanceof HTMLInputElement || target instanceof HTMLSelectElement
    || target instanceof HTMLTextAreaElement) && Boolean(target.querySelector("button[aria-pressed], button[aria-checked]"));
  const readable = (target) => target instanceof HTMLSelectElement || Array.isArray(target) || stateful(target)
    || (target instanceof HTMLInputElement && kindOf(target, "text") === "text");
  // The rule's answer still stands: a control the browser would send, the same question by the check made before the write, and
  // the chosen option still offered (an option in a disabled group counts as disabled).
  const stillApplied = (d, target, page, given) => Boolean(target && realControls(target).every((el) => el.isConnected && !el.matches(":disabled")))
    && sameQuestion(d, target, page, given)
    && !(target instanceof HTMLSelectElement && target.selectedOptions[0] && target.selectedOptions[0].matches(":disabled"))
    && (d.action === "tick" ? target.checked : d.action === "off" ? !target.checked : d.action === "fill" && readable(target) && shownAnswer(target) === d.value);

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
  async function apply(decisions, files, { onlyEmpty = false, track = false, vacancy: given, page = location.href, windowOnly = false, stop = () => false, strict = false, handOff } = {}) {
    const results = [];
    const attached = new Map();
    guard(true);
    try {
      for (const d of decisions) {
        if (stop(d)) break; // the person took the page back, or the control is no longer the one asked about: not one more write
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
          if (answered(target)) continue;
        }
        // A menu or prompt the person already answered is theirs: it is neither written nor listed as left undone.
        if ((isDropdown(target) || promptOf(target)) && answered(target)) continue;
        const candidate = track && d.action === "file" && d.which === "resume";
        const owner = candidate && target ? target.form : null; // before the page hears of the file: its handlers may move it
        written = null;
        const nameBefore = target && !Array.isArray(target) ? target.name || "" : "";
        const typeBefore = target && !Array.isArray(target) ? (target.type || "").toLowerCase() : "";
        const stale = rule && !(windowOnly && current(d, target, page, given));  // a rule never writes into a question that changed
        writingNow = target ? realControls(target) : [];  // this script's own events for this question are not the person's edits
        let done;
        try {
          done = stale ? false : d.action === "fill" ? await fill(target, d.value, labels.get(d.id), () => stop(d), strict, rule)
            : d.action === "tick" ? windowOnly && tick(d.id, target)
            : d.action === "off" ? windowOnly && boxIsUsable(d.id, target) && !target.checked  // «keep it off»: a box the page already ticked is the person's to settle
            : d.action === "file" ? await attach(target, (files || {})[d.which], d.which, handOff) : false;
        } finally {
          writingNow = [];
          if (windowOnly && target) of(key).last = stateOf(target);  // the answer after this script's own write, so a person's change back to the earlier state still counts
        }
        if (done && target && track) decided.set(target, remember(target, d, labels.get(d.id), written, nameBefore, typeBefore));
        results.push({ ...d, key, done });
        if (candidate && done === true && owner) attached.set(target, owner);
      }
    } finally {
      setTimeout(() => guard(false), 1500); // first: nothing below may keep the person's send blocked
      if (attached.size) {
        const known = application instanceof WeakRef ? application.deref() : undefined;
        const other = known && known.isConnected && !attached.has(known);
        const [[file, owner]] = [...attached];
        const unsure = application === "many" || attached.size > 1 || other;
        application = unsure ? "many" : new WeakRef(file);
        applicationForm = unsure ? undefined : new WeakRef(owner);
        vacancy = unsure ? undefined : given;
        applicationPage = unsure ? undefined : page;
      }
    }
    // Only an answer that still shows the rule's option, after every write of this pass, is listed as done and kept as the rule's.
    for (const r of results) {
      const target = controls.get(r.id);
      if (!(windowOnly && r.origin === "regla" && r.done)) continue;
      const key = (readings.get(r.id) || {}).key;
      // A person's edit while Hunter waited on another field stays theirs even if they chose the saved value again.
      if (!of(key).by && stillApplied(r, target, page, given)) { Object.assign(of(key), { rule: `${r.action}\n${r.value}`, ruled: true }); if (stateful(target)) followPair(key, target, r.value); }
      else { r.done = false; unmark(target); }
    }
    return results;
  }

  // A button pair's selection changed by the page itself after Hunter's write (the person's own press reaches edited first) leaves the rule's mark and row; this only reads the selection and never answers again.
  function followPair(key, target, value) {
    const watcher = new MutationObserver(() => setTimeout(() => {
      if (!of(key).rule) return watcher.disconnect();
      if (shownAnswer(target) === value) return;
      watcher.disconnect(); Object.assign(of(key), { by: "page", last: stateOf(target), rule: null }); correct(key, target, true);
    }, 0));
    for (const button of realControls(target)) watcher.observe(button, { attributes: true, attributeFilter: ["aria-pressed", "aria-checked", "class"] });
  }

  // Multi-step forms (Workday): when the page swaps in another step, call back
  // so it fills too. Watching never presses Save and Continue; the person does.
  function watchSteps(callback) {
    // A Workday menu is told apart by its question, the identity describe() gives it, never by an id the page renumbers.
    const signature = () => [...document.querySelectorAll("input, select, textarea, button[aria-haspopup=listbox]")]
      .filter((el) => el.type !== "hidden" && visible(el) && (!(el instanceof HTMLButtonElement) || isDropdown(el)))
      .map((el) => (el instanceof HTMLButtonElement ? dropdownLabel(el) : promptOf(el) ? labelOf(el) : el.getAttribute("data-automation-id") || el.name || el.id)).join("|");
    let last = signature();
    let timer = 0;
    let runs = 0;
    const observer = new MutationObserver(() => {
      clearTimeout(timer);
      timer = setTimeout(async () => {
        const now = signature();
        if (now === last || !hasForm() || runs >= 20) return;
        runs += 1;
        last = now;
        try {
          await callback();
        } finally {
          last = signature();
        }
      }, 600);
    });
    // A step may be swapped by adding nodes or by showing hidden ones.
    observer.observe(document.body, { childList: true, subtree: true, attributes: true,
                                      attributeFilter: ["hidden", "style", "class", "aria-hidden"] });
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

  function describeReading(r) {
    const list = (items) => items.slice(0, 5).join(", ") + (items.length > 5 ? ` y ${items.length - 5} más` : "");
    if (r.state === "filling") return "Hunter aún está llenando: espera y vuelve a comprobar.";
    if (r.state === "help") return `Necesito tu ayuda. ${REASONS[r.reason] || ""}`;
    if (r.state === "ready") return "Lista para tu clic: todo lo obligatorio está contestado y veo un solo botón que envía. Pulsa Enviar tú.";
    if (r.state === "step") {
      const todo = [r.missing.length ? `falta: ${list(r.missing)}` : "", r.flagged.length ? `revisa: ${list(r.flagged)}` : ""].filter(Boolean);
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
    const rowOf = (item) => ({ id: item.id, key: item.key || (readings.get(item.id) || {}).key, label: item.label, origin: item.origin, note: item.note });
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









  function hasForm() {
    return document.querySelectorAll("input:not([type=hidden]), textarea, select").length >= 2
      || (inWorkday() && [...document.querySelectorAll("button[aria-haspopup=listbox], [data-automation-id=searchBox]")].some(visible));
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

  // The window's reading and the form agent's scope (form_window.js, injected by the window only): what the extension's own
  // script never needs. The getters give it the live state of this script, never a copy.
  const win = typeof globalThis.MiBusquedaWindow === "function" ? globalThis.MiBusquedaWindow({
    get controls() { return controls; }, get labels() { return labels; }, get application() { return application; }, get entries() { return entries; }, get guards() { return guards; },
    get applicationForm() { return applicationForm; }, get applicationPage() { return applicationPage; }, get vacancy() { return vacancy; },
    get decided() { return decided; }, typedIn, digests, labelOf, EDITABLE, IGNORE, PAGE_ERRORS, SKIP, YES_NO, agentSafe, alone, answered, clean, common, nearby, norm, optionLabel, ownLabelText, quietText, seen, usable, visible }) : { expose: {} };

  globalThis.MiBusquedaForm = Object.freeze({ ...win.expose, describe, apply, mark, panel, panelOpen, hasForm, press, watchSteps, update, targetOf: (id) => controls.get(id) });
})();
