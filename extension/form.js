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
  // Words of the buttons that move or send an application. A refused target is
  // never pressed, whatever the page calls it.
  const REFUSED = /\b(submit|apply|next|continue|save|send|finish|review|enviar|postular|aplicar|siguiente|continuar|guardar|finalizar)\b/i;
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
      const others = [...node.querySelectorAll("input, select, textarea")]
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
    && [...box.querySelectorAll("input:not([type=hidden]), select, textarea")].every((n) => items.includes(n));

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
      if (windowOnly && ownRequired([el], entry.label)) entry.required = true;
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
      if (windowOnly && ownRequired(items, entry.label)) entry.required = true;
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
    const label = Array.isArray(target) ? groupLabel(target, true) : first === target ? labelOf(target, true) : nearby(target, items);
    const input = first instanceof HTMLInputElement && (first.type === "radio" || first.type === "checkbox");
    const group = input ? peersOf(first) : [];
    const action = form && form.getAttribute("action");
    const name = first ? first.getAttribute("name") || first.getAttribute("data-automation-id") || first.id || "" : "";
    return { items, form, action, label, key: `${label}\n${name}\n${action}`, options: optionsOf(target), peers: group,
      // The usable options of the group as the page offers it now, wherever its members sit.
      usable: group.filter((el) => !el.matches(":disabled")).map(optionLabel),
      owner: first && first.type === "checkbox" ? first.closest("label") || first.parentElement : null,
      required: ownRequired(items, label),
      // What the person sees of the question: the first visible node at or above it, so hiding the question changes it.
      shown: shown(target, true),
      // Whether no button of the form sends it elsewhere than the vacancy's route, as «Comprobar» judges it; asked only with the
      // vacancy of the answer being applied, because the description alone never uses it.
      sends: given ? Boolean(form) && !buttonsOf(form, given).some((b) => b.elsewhere) : null };
  }

  const sameList = (a, b) => a.length === b.length && a.every((el, i) => el === b[i]);

  // Every radio or checkbox the page has under the group's name and type, in any form: the group as the browser sees it.
  const peersOf = (first) => (first.name ? [...document.getElementsByName(first.name)].filter((el) => el.type === first.type) : [first]);

  // The real controls behind a question: its radios, its Yes/No buttons, or the control itself.
  function realControls(target) {
    if (Array.isArray(target)) return target;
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
    const opener = target.matches("input[role=combobox]") || Boolean(target.querySelector("input[role=combobox]"));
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
    return Boolean(given) && isApplicationRoute(appAction, appForm, given);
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

  // Whether the person (or an earlier fill) already answered this control.
  function answered(target) {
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
  async function attach(input, file, which, handOff) {
    if (!(input instanceof HTMLInputElement) || input.type !== "file" || !input.isConnected || !file) return false;
    const handed = handOff ? await handOff(input, file, which) : false;
    if (handed === true) return true;
    if (handed === "held") return false;  // the person acted on the field and no file arrived: nothing is written over it, and it stays for them
    if (handed === "manual") return "manual";  // the person chose another file in that field: it stays, and is reported apart
    const bytes = Uint8Array.from(atob(file.data), (c) => c.charCodeAt(0));
    const transfer = new DataTransfer();
    transfer.items.add(new File([bytes], file.name, { type: "application/pdf", lastModified: Date.now() }));
    input.files = transfer.files;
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
    restoreInline(target);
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
            if (!of(key).by && of(key).rule === `${d.action}\n${d.value}` && stillApplied(d, target, page, given)) results.push({ ...d, done: true });
            else {
              if (target) unmark(target);
              results.push({ ...d, done: false, note: of(key).by ? whose(key) : "La página cambió esta respuesta: revísala tú." });
            }
            continue;
          }
          if (answered(target)) continue;
        }
        const candidate = track && d.action === "file" && d.which === "resume";
        const owner = candidate && target ? target.form : null; // before the page hears of the file: its handlers may move it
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
        results.push({ ...d, done });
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
    const signature = () => [...document.querySelectorAll("input, select, textarea")]
      .filter((el) => el.type !== "hidden" && visible(el))
      .map((el) => el.getAttribute("data-automation-id") || el.name || el.id).join("|");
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

  // The node each marked control's outline went on (the shown node may change later), and that node's own inline outline
  // before Hunter's, which a cleared mark puts back.
  const OUTLINE = ["outline", "outline-offset"];
  const markedOn = new WeakMap();
  const pageOutline = new WeakMap();
  const markKey = (target) => (Array.isArray(target) ? target[0] : target);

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
    if (!pageOutline.has(node)) pageOutline.set(node, OUTLINE.map((p) => [p, node.style.getPropertyValue(p), node.style.getPropertyPriority(p)]));
    const key = markKey(target);
    if (key) markedOn.set(key, node);
    node.style.setProperty("outline", `3px solid ${ok ? "#1a7f37" : "#c47f00"}`, "important");
    node.style.setProperty("outline-offset", "2px", "important");
  }

  function restoreInline(target) {
    const key = markKey(target);
    const node = key && markedOn.get(key);
    if (!node) return;
    markedOn.delete(key);
    for (const [property, value, priority] of pageOutline.get(node) || []) {
      if (value) node.style.setProperty(property, value, priority); else node.style.removeProperty(property);
    }
    pageOutline.delete(node);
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

  function panel(summary) {
    const rowOf = (item) => ({ id: item.id, key: item.key || (readings.get(item.id) || {}).key, label: item.label, origin: item.origin, note: item.note });
    drawn = summary.error || typeof summary.check !== "function" ? null : { ...summary, filled: summary.filled.map(rowOf), left: summary.left.map(rowOf),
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
      box.append(el("div", `${summary.company} · ${summary.title}`, "color:#6d6c66;margin-bottom:6px"));
      countLine = el("p", `✓ Llené ${summary.filled.length} · ⚠ Te tocan ${summary.left.length}`, "font-weight:600;margin:6px 0");
      box.append(countLine);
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
      leftList = el("ul", "", "padding-left:16px;margin:6px 0");
      fillLeft(summary);
      box.append(leftList);
    }
    const note = el("p", "Revisa todo, resuelve el captcha si lo hay y pulsa Enviar tú. Hunter no envió la solicitud.",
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
    box.append(note);
    root.append(box);
    document.documentElement.append(host);
  }

  // The buttons that send the application and those that only move to the next step, by their exact text: the form window's
  // «Comprobar» counts them and never presses either. A submit-type control with any other text may still send, so it is
  // never skipped: the reading asks for help instead of guessing or pressing it to find out.
  const SENDS = /^(submit|submit application|send application|apply|apply now|enviar|enviar solicitud|enviar postulacion|postular|postularme|aplicar|finish|finalizar)$/;
  const MOVES = /^(next|continue|save and continue|save & continue|siguiente|continuar|guardar y continuar)$/;
  const BLOCKERS = "[class*='captcha' i], [class*='turnstile' i], iframe[src*='captcha' i], "
    + "iframe[src*='recaptcha' i], iframe[src*='turnstile' i], iframe[title*='captcha' i]";
  const PAGE_ERRORS = "[role=alert], [aria-live=assertive], [class*='error' i], [id*='error' i]";
  // A control named «elements» hides form.elements on the form itself: the prototype's getter is the real owner list.
  const ownerList = Object.getOwnPropertyDescriptor(HTMLFormElement.prototype, "elements").get;

  const textOf = (b) => norm((b instanceof HTMLInputElement ? (b.type === "image" ? b.alt : b.value) : b.textContent) || b.getAttribute("aria-label"))
    .replace(/^[ .:!]+|[ .:!]+$/g, "");

  // What the person could press: shown, enabled and not inert or fully transparent.
  const faded = (n) => { for (let node = n; node; node = node.parentElement) if (getComputedStyle(node).opacity === "0") return true; return false; };
  // A control the mouse cannot reach (no box, or pointer-events off for it and everything inside it) is not pressable either.
  const reachable = (b) => [...b.getClientRects()].some((r) => r.width > 0 && r.height > 0)
    && (getComputedStyle(b).pointerEvents !== "none"
      || [...b.querySelectorAll("*")].some((c) => getComputedStyle(c).pointerEvents !== "none" && getComputedStyle(c).visibility !== "hidden"
        && [...c.getClientRects()].some((r) => r.width > 0 && r.height > 0)));
  const usable = (b) => visible(b) && !b.matches(":disabled") && !b.closest("[inert], [aria-disabled=true]") && !faded(b) && reachable(b);

  // The usable buttons of a form by its own owner list (it follows the form= attribute), with whether each submits. An
  // image input is a submitter the owner list leaves out. A reset or plain button never sends, whatever its text.
  function buttonsOf(form, from = vacancy) {
    const listed = [...ownerList.call(form)];
    const own = [...listed.filter((b) => b instanceof HTMLButtonElement || (b instanceof HTMLInputElement
      && ["submit", "button", "reset"].includes(b.type))),
      ...[...document.querySelectorAll("input[type=image]")].filter((b) => b.form === form)];
    const roles = [...form.querySelectorAll("[role=button]")].filter((b) => !own.includes(b) && ownedBy(b, form));
    return [...own, ...roles].filter((b) => b.type !== "reset" && usable(b))
      .map((b) => ({ text: textOf(b), submit: own.includes(b) && (b.type === "submit" || b.type === "image"),
        // A submitter can send somewhere else than its form: only a formaction on the vacancy's own route is accepted, and
        // any other form* attribute (method, target, encoding, skipping validation) asks for help.
        elsewhere: own.includes(b) && (["formmethod", "formtarget", "formenctype", "formnovalidate"].some((a) => b.hasAttribute(a))
          || (b.hasAttribute("formaction") && !isApplicationRoute(b.getAttribute("formaction"), form, from))) }));
  }

  // The control's owner by the form attribute (non-form elements have none: their place in the tree decides).
  const ownedBy = (n, form) => !("form" in n) || n.form === form;

  // A label for the reading built only from the control's own sources, with notices and typed values left out at the source:
  // its labels, aria-label, legend and the text beside it. aria-labelledby is not followed (it can name another form's
  // notice) and a doubtful label becomes generic.
  function checkLabel(items, around) {
    const quiet = quietText;
    const el = items[0];
    const fieldset = el.closest("fieldset");
    const legend = fieldset && items.every((n) => fieldset.contains(n)) && fieldset.querySelector("legend");
    const group = el.closest("[role=radiogroup], [role=group]");
    const found = [...(items.length === 1 && el.labels ? el.labels : [])].map(quiet).find(Boolean)
      || (legend && quiet(legend)) || clean(el.getAttribute("aria-label")) || (group && clean(group.getAttribute("aria-label")))
      || nearby(around, items, true) || clean(el.getAttribute("placeholder")) || clean(el.getAttribute("title"));
    return found || "una pregunta";
  }

  // An address is a destination of the chosen vacancy only when the request the browser would make there is exactly one of
  // the application addresses the app recognises for that vacancy: a POST (the request that carries the CV, which keeps its
  // action's query), to the same scheme, host and path (letter case counts) with the same query pairs, no more and no fewer.
  // A GET or a dialog form does not present the application: the person is asked. Nothing of the form is read.
  function isApplicationRoute(address, form, from = vacancy) {
    if (!from || !Array.isArray(from.destinations) || !address || /^\s*(#|javascript:)/i.test(address)) return false;
    if ((form.getAttribute("method") || "").toLowerCase() !== "post") return false;
    const place = (url) => `${url.protocol}//${url.host}${url.pathname.replace(/\/+$/, "")}`;
    const pairs = (url) => JSON.stringify([...url.searchParams].sort((x, y) => (x[0] < y[0] ? -1 : x[0] > y[0] ? 1 : x[1] < y[1] ? -1 : x[1] > y[1] ? 1 : 0)));
    let url;
    try { url = new URL(address, document.baseURI); } catch { return false; }
    return from.destinations.some((known) => {
      let wanted;
      try { wanted = new URL(known); } catch { return false; }
      return place(wanted) === place(url) && pairs(wanted) === pairs(url);
    });
  }

  // The application is the form whose own action is that route. Its POST carries a file's bytes only as multipart/form-data
  // (otherwise the request holds the file's name alone), so any other encoding, or a site that uploads when the file is
  // chosen, is not an attached CV that leaves with the application: the person is asked, nothing is sent to find out.
  const ofThisVacancy = (form) => isApplicationRoute(form.getAttribute("action"), form);

  // A reading on request for the person's «Comprobar»: what is required and still empty, what the page flags, and which
  // buttons send or advance. Labels only, never a value or page text; it writes, presses and renumbers nothing (describe()
  // would renumber the ids the panel links to). state: filling | help | missing | check | step | ready.
  function inspect() {
    const result = (state, extra = {}) => ({ state, missing: [], flagged: [], reason: "", ...extra });
    if (guards > 0) return result("filling");
    // The application is the form Hunter attached the CV to whose own action is an application address the app
    // gave for the chosen vacancy (see ofThisVacancy), kept only while that field still sits in that form, holds the file and no other shown form has a file
    // field of its own. Without those signs nothing of the page is read, not even the file.
    const file = application instanceof WeakRef ? application.deref() : undefined;
    const form = applicationForm && applicationForm.deref();
    // The rival check comes before the file is read: with two forms asking for a file, nothing of either is touched.
    // A browser leaves out a disabled control (its fieldset too) and one with no name, so a CV there never leaves with the send.
    if (form && ofThisVacancy(form) && (form.enctype !== "multipart/form-data"
      || (file && file.form === form && (file.matches(":disabled") || !file.getAttribute("name"))))) return result("help", { reason: "upload" });
    if (!form || location.href !== applicationPage || !ofThisVacancy(form) || !file || !file.isConnected || file.form !== form || !visible(form)
      || [...document.querySelectorAll("input[type=file]")].some((f) => f !== file && f.form && f.form !== form && visible(f.form))
      || file.files.length === 0) return result("help", { reason: "forms" });
    const owned = [...ownerList.call(form)];
    if (owned.some((n) => n.type === "password")) return result("help", { reason: "password" });
    if ([...form.querySelectorAll(BLOCKERS)].some(visible)) return result("help", { reason: "captcha" });
    const missing = [];
    const flagged = [];
    const groups = new Map();
    for (const el of owned) {
      const control = el instanceof HTMLInputElement || el instanceof HTMLSelectElement || el instanceof HTMLTextAreaElement;
      const type = (el.type || "").toLowerCase();
      const name = el.getAttribute("name") || el.getAttribute("data-automation-id") || el.id || "";
      // The browser refuses a send for any control it validates, whether Hunter reads or fills it or not.
      const unseen = !control || SKIP.has(type) || IGNORE.test(name) || IGNORE.test(el.className || "")
        || !(type === "file" || (!el.readOnly && visible(el)));
      if (unseen || el.matches(":disabled")) {
        if (el.willValidate && !el.validity.valid) flagged.push(control ? "un campo que no veo" : "un botón de la página");
        continue;
      }
      if (type === "radio" || (type === "checkbox" && name && document.getElementsByName(name).length > 1)) {
        const key = `${type}:${name}`;
        groups.set(key, [...(groups.get(key) || []), el]);
        continue;
      }
      const label = checkLabel([el], el.parentElement);
      if (isRequired([el], label) && !usableAnswer(el)) missing.push(label);
      else if (!el.validity.valid || el.getAttribute("aria-invalid") === "true") flagged.push(label);
    }
    for (const items of groups.values()) {
      const label = checkLabel(items, common(items));
      // A box that carries its own mark (required, aria-required or an asterisk in its own label) must itself be checked: a
      // different box of the group never stands in for it.
      const marked = (el) => el.required || el.getAttribute("aria-required") === "true"
        || /[*\u2731]/.test([el.getAttribute("aria-label"), ...(el.labels ? [...el.labels].map(quietText) : [])].join(" "));
      const must = items.filter((el) => el.type === "checkbox" && marked(el));
      const ok = must.length ? must.every((el) => el.checked) : items.some((el) => el.checked);
      if (isRequired(items, label) && !ok) missing.push(label);
      else if (items.some((el) => !el.validity.valid || el.getAttribute("aria-invalid") === "true")
        || items.some((el) => el.closest("[aria-invalid=true]"))) flagged.push(label);
    }
    // Elements of this form by its real owner: the form attribute counts, not where the element sits in the tree.
    const inForm = (selector) => [...new Set([...form.querySelectorAll(selector), ...owned.filter((n) => n.matches(selector))])]
      .filter((n) => ownedBy(n, form) && visible(n));
    // A required question drawn with custom controls (buttons, ARIA widgets): answered only if its own state says so;
    // with no state to read the reading cannot tell and asks for help instead of calling the form ready.
    const custom = inForm("[aria-required=true]").filter((n) => !n.matches("input, select, textarea"));
    const yesNo = new Set();
    for (const button of inForm("button")) {
      const parent = button.parentElement;
      if (!parent || yesNo.has(parent) || !YES_NO.test(clean(button.textContent))) continue;
      const group = [...parent.querySelectorAll("button")].filter((b) => ownedBy(b, form));
      if (group.length < 2 || !group.every((b) => YES_NO.test(clean(b.textContent)))) continue;
      yesNo.add(parent);
      if (!custom.includes(parent) && /[*\u2731]/.test(nearby(parent, group))) custom.push(parent);
    }
    for (const node of custom) {
      const states = (node.matches("[aria-checked], [aria-pressed], [aria-selected]") ? [node]
        : [...node.querySelectorAll("[aria-checked], [aria-pressed], [aria-selected], input[type=radio], input[type=checkbox]")])
        .filter((n) => ownedBy(n, form) && (node.getAttribute("aria-required") !== "true" || n.closest("[aria-required=true]") === node));
      const current = states.filter((n) => !n.matches(":disabled") && !n.closest("[aria-disabled=true], [inert]"));
      if (!current.length) return result("help", { reason: "custom" });
      const on = current.some((n) => n.checked === true || ["aria-checked", "aria-pressed", "aria-selected"]
        .some((a) => n.getAttribute(a) === "true"));
      const label = checkLabel([node], node);
      if (!on) missing.push(label);
      else if (node.getAttribute("aria-invalid") === "true" || node.closest("[aria-invalid=true]")) flagged.push(label);
    }
    // A custom menu (a button that opens a list) marked required cannot be read, and Hunter never opens it to find out.
    for (const menu of inForm("button[aria-haspopup], [role=combobox]:not(input):not(select)")) {
      if (isRequired([menu], checkLabel([menu], menu.parentElement))) return result("help", { reason: "custom" });
    }
    // A question the page marks invalid is flagged by its label even when it is optional or already answered.
    for (const node of inForm("[aria-invalid=true]")) {
      if (node.matches("input, select, textarea")) continue;
      const label = checkLabel([node], node);
      if (!flagged.includes(label)) flagged.push(label);
    }
    // The page's own notices are never copied: their text can hold what the person typed. A shown notice of any kind
    // (alert, assertive live region, error box) means the page rejected something this reading cannot classify.
    if (inForm(PAGE_ERRORS).some((n) => clean(n.textContent))) flagged.push("un aviso de la página");
    const buttons = buttonsOf(form);
    // A dialog form only closes its dialog: whatever its button says, it sends nothing.
    if (buttons.some((b) => b.elsewhere) || (form.getAttribute("method") || "").toLowerCase() === "dialog") {
      return result("help", { reason: "buttons" });
    }
    const sends = buttons.filter((b) => b.submit && SENDS.test(b.text)).length;
    const moves = buttons.filter((b) => MOVES.test(b.text)).length;
    const other = buttons.some((b) => b.submit && !SENDS.test(b.text) && !MOVES.test(b.text));
    const base = { missing, flagged };
    if (sends > 1 || (sends === 1 && (other || moves > 0))) return result("help", { reason: "buttons" });
    if (sends === 0) return result(moves > 0 && !other ? "step" : "help", { ...base, reason: moves > 0 && !other ? "" : "no-send" });
    if (missing.length) return result("missing", base);
    if (flagged.length) return result("check", base);
    return result("ready");
  }

  // The question's own marks count even when the label shown comes from another source (a legend over a field whose own
  // aria-label carries the asterisk): the displayed text must never hide a required mark.
  // An answer the browser would send: a chosen option that is disabled is not one.
  // A menu is answered by one option that is chosen, has a value and could be sent: the same option must satisfy all three.
  const usableAnswer = (el) => el instanceof HTMLSelectElement
    ? [...el.selectedOptions].some((o) => o.value !== "" && !o.disabled && !o.closest("optgroup[disabled]"))
    : answered(el);

  function isRequired(items, label) {
    const el = items[0];
    const fieldset = el.closest("fieldset");
    const legend = fieldset && items.every((n) => fieldset.contains(n)) && fieldset.querySelector("legend");
    const group = el.closest("[role=radiogroup], [role=group]");
    const own = [label, ...items.map((n) => n.getAttribute("aria-label")), ...items.flatMap((n) => (n.labels ? [...n.labels].map(quietText) : [])),
      legend && quietText(legend), group && group.getAttribute("aria-label")];
    return items.some((n) => n.required === true || n.getAttribute("aria-required") === "true") || /[*\u2731]/.test(own.join(" "));
  }

  // Required by the question's own control or group: a legend, group name or asterisk shared with other questions says
  // nothing about this one, so those count only when the fieldset or group holds no controls but these.
  function ownRequired(items, label) {
    const el = items[0];
    const fieldset = el.closest("fieldset");
    const group = el.closest("[role=radiogroup], [role=group]");
    const legend = alone(fieldset, items) && fieldset.querySelector("legend");
    const marks = [label, ...items.map((n) => n.getAttribute("aria-label")), ...items.flatMap((n) => (n.labels ? [...n.labels].map(quietText) : [])),
      legend && quietText(legend), alone(group, items) && group.getAttribute("aria-label")];
    return items.some((n) => n.required === true || n.getAttribute("aria-required") === "true")
      || Boolean(alone(group, items) && group.getAttribute("aria-required") === "true") || /[*\u2731]/.test(marks.join(" "));
  }

  function hasForm() {
    return document.querySelectorAll("input:not([type=hidden]), textarea, select").length >= 2;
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

  // Whether a write can land: a page may lock the next field after the first write (read only, a disabled fieldset, an inert or
  // aria-disabled container) or stop showing it.
  function editable(node) {
    if (node.disabled === true || node.readOnly === true || node.getAttribute("aria-disabled") === "true"
      || (node.matches && node.matches(":disabled"))) return false;
    return !node.closest("[inert], [hidden], [aria-disabled=true]") && seen(node);
  }

  // A select whose options the agent may name. describe() lists every enabled option, one in a disabled group included,
  // while a strict write refuses that one: a select with such an option is not offered at all, so the question the model
  // sees holds only what the write can press. Assigning a value also picks the first option holding it, so two options
  // sharing a value, or a text, cannot be told apart by their words.
  function namesOneOption(node) {
    if (!(node instanceof HTMLSelectElement)) return true;
    const values = new Set();
    const texts = new Set();
    for (const o of node.options) {
      if (o.value === "") continue;
      if (values.has(o.value)) return false;
      values.add(o.value);
      if (o.disabled) continue;
      const text = clean(o.text);
      if (o.closest("optgroup[disabled]") || texts.has(text)) return false;
      texts.add(text);
    }
    return true;
  }

  // The ids of the controls inside the form identified as the vacancy's application (see inspect), as the last describe()
  // numbered them: what the form agent may be shown. Empty while the application is not identified.
  function scopeIds() {
    const form = applicationForm && applicationForm.deref();
    if (!form || !form.isConnected || location.href !== applicationPage || !ofThisVacancy(form)) return [];
    // By the form's own owner list (the form attribute counts, not the place in the tree), and only a question whose label
    // is its own: a label borrowed from the text around it or a placeholder could belong to a neighbour.
    const inForm = (n) => ("form" in n ? n.form === form : form.contains(n));
    const typed = [...document.querySelectorAll(`input, textarea, ${EDITABLE}`)].filter((n) => !["radio", "checkbox", "hidden", "file", "password"].includes(n.type))
      .map((n) => clean("value" in n ? n.value : n.textContent).toLowerCase()).filter((text) => text.length >= 3);
    // Only a question `apply` would write: the same `answered` it skips by, so no question is offered that it then leaves.
    return [...controls].filter(([id, target]) => {
      const nodes = [].concat(target);
      const entry = entries.get(id);
      return entry && entry.kind !== "buttons" && nodes.every((n) => n instanceof Element) && agentSafe(entry, nodes, typed)
        && nodes.every(namesOneOption) && nodes.every(editable) && !answered(target) && nodes.every(inForm);
    }).map(([id]) => id);
  }

  // What the form agent was asked about, by the live nodes and the form each belongs to: describe() numbers the controls anew
  // every time, so the numbers alone never say which question an answer is for.
  function snapshot(ids) {
    return new Map(ids.filter((id) => controls.has(id)).map((id) => {
      const nodes = [].concat(controls.get(id));
      return [id, { nodes, owners: nodes.map((n) => ("form" in n ? n.form : null)), label: labels.get(id), shape: shapeOf(nodes) }];
    }));
  }

  // What makes a live question the one the agent was shown: each node's type and options, its own label and the address the
  // form sends to. A page that rewrote any of them under the same nodes is a different question.
  function shapeOf(nodes) {
    return JSON.stringify([ownLabelText(nodes), nodes.map((n) => [n.type || "", n.getAttribute("name") || "", !editable(n),
      n.getAttribute("role") || "", n.getAttribute("aria-controls") || "", n.getAttribute("aria-owns") || "",
      n instanceof HTMLSelectElement ? [...n.options].map((o) => [clean(o.text), o.value, o.disabled, Boolean(o.closest("optgroup[disabled]"))])
        : (n.type === "radio" || n.type === "checkbox" ? [optionLabel(n), n.value] : ""),  // a typed value (and the label made of it) is the write itself, not a change of question
      "form" in n && n.form ? [n.form.getAttribute("action") || "", (n.form.getAttribute("method") || "").toLowerCase()] : null])]);
  }

  const intact = (entry) => applicationPage === location.href
    && entry.nodes.every((n, i) => n.isConnected && ("form" in n ? n.form : null) === entry.owners[i]
      && (!entry.owners[i] || ofThisVacancy(entry.owners[i])))
    && shapeOf(entry.nodes) === entry.shape;

  // The numbers the same nodes carry after the last describe(), or null when any of them is gone, moved to another form or
  // asked under another label: the turn is then dropped whole.
  function rebind(snap, ids) {
    const now = new Map();
    for (const [id, target] of controls) {
      const nodes = [].concat(target);
      now.set(nodes[0], { id, nodes });
    }
    const map = new Map();
    for (const id of ids) {
      const was = snap.get(id);
      const here = was && now.get(was.nodes[0]);
      const same = here && here.nodes.length === was.nodes.length && here.nodes.every((n, i) => n === was.nodes[i]);
      if (!same || !intact(was) || labels.get(here.id) !== was.label) return null;
      map.set(id, here.id);
    }
    return map;
  }

  const panelOpen = () => Boolean(document.getElementById("mi-busqueda-panel"));

  globalThis.MiBusquedaForm = Object.freeze({ describe, apply, mark, panel, panelOpen, hasForm, press, watchSteps, inspect, scopeIds, snapshot, rebind, intact, update, targetOf: (id) => controls.get(id) });
})();
