// form.js: reads a job-application form and fills the values the app decided.
// It never submits: no submit() or requestSubmit(), no simulated keys. The only
// clicks anywhere in the extension go through press(), which accepts an option
// of a labelled question (or a question's own menu) and refuses Submit, Apply,
// Next, Continue, Save and every button outside a question. While it fills, a
// capture listener cancels any submit event.
// Page and app text is always set with textContent, never parsed as HTML.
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
  let controls = new Map();
  let labels = new Map();
  let entries = new Map(); // the last describe(): what scopeIds judges only when the form agent asks
  let guards = 0;
  // The CV field the window's prefill filled: the one positive sign of which form is the application. A weak reference keeps
  // no page data alive; "many" is sticky, since a later partial fill cannot tell which of two forms is the vacancy's.
  let application;
  let applicationForm;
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
  const edited = new Set();  // decided controls the person typed in afterwards, even if they put the old value back
  const digests = new WeakMap(); // File -> SHA-256 of its bytes, read by `hashFiles`
  addEventListener("input", (event) => { if (event.isTrusted && decided.has(event.target)) edited.add(event.target); }, true);
  addEventListener("change", (event) => { if (event.isTrusted && decided.has(event.target)) edited.add(event.target); }, true);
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

  function labelOf(el) {
    if (el.labels && el.labels.length) {
      const text = ownText(el.labels[0]);
      if (text) return text;
    }
    return byIds(el.getAttribute("aria-labelledby")) || clean(el.getAttribute("aria-label"))
      || nearby(el.parentElement, [el]) || clean(el.getAttribute("placeholder")) || clean(el.getAttribute("title"));
  }

  function groupLabel(items) {
    const fieldset = items[0].closest("fieldset");
    const legend = fieldset && items.every((el) => fieldset.contains(el)) && fieldset.querySelector("legend");
    if (legend && ownText(legend)) return ownText(legend);
    const group = items[0].closest("[role=radiogroup], [role=group]");
    const named = group && (byIds(group.getAttribute("aria-labelledby")) || clean(group.getAttribute("aria-label")));
    return named || nearby(common(items), items);
  }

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
    return (el.labels && el.labels.length && ownText(el.labels[0])) || clean(el.value);
  }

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

  function describe() {
    controls = new Map();
    labels = new Map();
    const out = [];
    const groups = new Map();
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
      const entry = { id: `f${out.length}`, kind: kindOf(el, type), type, name, label: labelOf(el), options: [] };
      if (el instanceof HTMLSelectElement) {
        entry.options = [...el.options].filter((o) => o.value !== "" && !o.disabled).map((o) => clean(o.text));
      }
      controls.set(entry.id, el);
      out.push(entry);
    }
    for (const entry of groups.values()) {
      const items = controls.get(entry.id);
      entry.label = groupLabel(items);
      entry.options = items.map(optionLabel);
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
    return out;
  }

  function notify(el) {
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
    el.dispatchEvent(new FocusEvent("focusout", { bubbles: true }));
  }

  // The one place the extension clicks. ctx: {kind: "option" | "open", owner: the
  // question's own element, listbox: its menu when drawn elsewhere, label: its
  // question}. It presses an option (an ARIA option, a radio, or a Yes/No
  // button) of a labelled question, or opens that question's own menu, and
  // nothing else: never a submit button and never anything outside the question.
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
    for (const type of ["mousedown", "mouseup", "click"]) {
      target.dispatchEvent(new MouseEvent(type, { bubbles: true, cancelable: true, view: window }));
    }
    return true;
  }

  function chooseRadio(radios, value, label) {
    const radio = radios.find((el) => optionLabel(el) === value);
    if (!radio || radio.type !== "radio" || !radio.isConnected) return false;
    // React listens to click for radios; clicking a radio input never submits.
    press(radio, { kind: "option", owner: common(radios), label });
    return radio.checked;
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

  async function fill(target, value, label, stop = () => false, strict = false) {
    if (Array.isArray(target)) return chooseRadio(target, value, label);
    if (!target || !target.isConnected) return false;
    if (target instanceof HTMLInputElement && target.getAttribute("role") === "combobox" && kindOf(target, "text") === "menu") {
      return chooseMenu(target, value, label, stop, strict);
    }
    if (target instanceof HTMLElement && !(target instanceof HTMLInputElement) && !(target instanceof HTMLSelectElement)
        && !(target instanceof HTMLTextAreaElement)) {
      return chooseButton(target, value, label);
    }
    if (target instanceof HTMLSelectElement) {
      const option = [...target.options].find((o) => o.value !== "" && !o.disabled && clean(o.text) === value
        && !(strict && o.closest("optgroup[disabled]")));
      if (!option || (strict && [...target.options].filter((o) => o.value === option.value).length !== 1)) return false;
      native.select.call(target, option.value);
      written = { option: option.value, text: clean(option.text) };
      notify(target);
      return strict ? target.selectedOptions[0] === option : target.value === option.value;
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

  // files: {resume, note}, the PDFs the app sent; each decision says which one. track: set only for the window's main
  // document, the only place a check is offered; the CV field filled there remembers its form as the candidate for the
  // application (a cover letter never stands for it, and the label that picked the CV field identifies nothing by itself), and nothing is read for it elsewhere.
  // vacancy: the application addresses the app knows for the chosen vacancy, the only thing a form's route is compared with.
  // page: the document address when the plan was asked for, so a navigation inside the document while the answer or the
  // file was pending ends the reading.
  // onlyEmpty (a step that appeared later): controls already answered are skipped
  // and not reported, so the person's own edits and the CV already attached stay.
  async function apply(decisions, files, { onlyEmpty = false, track = false, vacancy: given, page = location.href, stop = () => false, strict = false, handOff } = {}) {
    const results = [];
    const attached = new Map();
    guard(true);
    try {
      for (const d of decisions) {
        if (stop(d)) break; // the person took the page back, or the control is no longer the one asked about: not one more write
        const target = controls.get(d.id);
        if (onlyEmpty && answered(target)) continue;
        const candidate = track && d.action === "file" && d.which === "resume";
        const owner = candidate && target ? target.form : null; // before the page hears of the file: its handlers may move it
        written = null;
        const nameBefore = target && !Array.isArray(target) ? target.name || "" : "";
        const typeBefore = target && !Array.isArray(target) ? (target.type || "").toLowerCase() : "";
        const done = d.action === "fill" ? await fill(target, d.value, labels.get(d.id), () => stop(d), strict)
          : d.action === "file" ? await attach(target, (files || {})[d.which], d.which, handOff) : false;
        if (done && target && track) decided.set(target, remember(target, d, labels.get(d.id), written, nameBefore, typeBefore));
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
    return results;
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

  function shown(target) {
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

  function mark(id, ok) {
    const target = controls.get(id);
    const node = shown(target);
    if (!node) return;
    if (!pageOutline.has(node)) pageOutline.set(node, OUTLINE.map((p) => [p, node.style.getPropertyValue(p), node.style.getPropertyPriority(p)]));
    const key = markKey(target);
    if (key) markedOn.set(key, node);
    node.style.setProperty("outline", `3px solid ${ok ? "#1a7f37" : "#c47f00"}`, "important");
    node.style.setProperty("outline-offset", "2px", "important");
  }

  function unmark(target) {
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
    close.addEventListener("click", () => host.remove());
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
  function buttonsOf(form) {
    const listed = [...ownerList.call(form)];
    const own = [...listed.filter((b) => b instanceof HTMLButtonElement || (b instanceof HTMLInputElement
      && ["submit", "button", "reset"].includes(b.type))),
      ...[...document.querySelectorAll("input[type=image]")].filter((b) => b.form === form)];
    const roles = [...form.querySelectorAll("[role=button]")].filter((b) => !own.includes(b) && ownedBy(b, form));
    return [...own, ...roles].filter((b) => b.type !== "reset" && usable(b))
      .map((b) => ({ el: b, text: textOf(b), submit: own.includes(b) && (b.type === "submit" || b.type === "image"),
        // A submitter can send somewhere else than its form: only a formaction on the vacancy's own route is accepted, and
        // any other form* attribute (method, target, encoding, skipping validation) asks for help.
        elsewhere: own.includes(b) && (["formmethod", "formtarget", "formenctype", "formnovalidate"].some((a) => b.hasAttribute(a))
          || (b.hasAttribute("formaction") && !isApplicationRoute(b.getAttribute("formaction"), form))) }));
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
  // action's query), to the same scheme, host and path (letter case counts) with the same query pairs compared as data
  // (name, value), no more and no fewer. A GET only opens the posting with the form's fields in its address and a dialog
  // form only closes the dialog, so neither presents the application: the person is asked. Nothing of the form is read.
  function isApplicationRoute(address, form) {
    if (!vacancy || !Array.isArray(vacancy.destinations) || !address || /^\s*(#|javascript:)/i.test(address)) return false;
    if ((form.getAttribute("method") || "").toLowerCase() !== "post") return false;
    const place = (url) => `${url.protocol}//${url.host}${url.pathname.replace(/\/+$/, "")}`;
    const pairs = (url) => JSON.stringify([...url.searchParams].sort((x, y) => (x[0] < y[0] ? -1 : x[0] > y[0] ? 1 : x[1] < y[1] ? -1 : x[1] > y[1] ? 1 : 0)));
    let url;
    try { url = new URL(address, document.baseURI); } catch { return false; }
    return vacancy.destinations.some((known) => {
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
  function inspect(wantSend = false, ownerOnly = false) {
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
      || file.files.length === 0) {
      return result("help", { reason: "forms" });
    }
    const owned = [...ownerList.call(form)];
    if (owned.some((n) => n.type === "password")) return result("help", { reason: "password" });
    if ([...form.querySelectorAll(BLOCKERS)].some(visible)) return result("help", { reason: "captcha" });
    if (ownerOnly) return result("check"); // only who owns the file: no answer, label or warning is read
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
      if (isRequired([menu], checkLabel([menu], menu.parentElement))) {
        return result("help", { reason: "custom" });
      }
    }
    // A question the page marks invalid is flagged by its label even when it is optional or already answered.
    for (const node of inForm("[aria-invalid=true]")) {
      if (node.matches("input, select, textarea")) continue;
      const label = checkLabel([node], node);
      if (!flagged.includes(label)) flagged.push(label);
    }
    // The page's own notices are never copied: their text can hold what the person typed. A shown notice of any kind
    // (alert, assertive live region, error box) means the page rejected something this reading cannot classify.
    if (inForm(PAGE_ERRORS).some((n) => clean(n.textContent))) {
      flagged.push("un aviso de la página");
    }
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
    // The element leaves this function only when the reading says ready and only to `finalButton`, whose one caller is
    // enviar_ventana.js: the panel's own use of inspect() asks for nothing.
    return result("ready", wantSend ? { send: buttons.find((b) => b.submit && SENDS.test(b.text)).el } : {});
  }

  // The one send button of a form that reads ready, else null. Returning it presses nothing.
  function finalButton() {
    const reading = inspect(true);
    return reading.state === "ready" ? reading.send : null;
  }

  // What the application form would send, in its own order: the form that owns a file field, every control but hidden
  // fields, buttons and passwords (those are never read). A file is its name and size. Read-only: it writes nothing.
  const UNLISTED = new Set(["hidden", "password", "submit", "button", "image", "reset"]);
  const sendable = (o) => !o.disabled && !o.closest("optgroup[disabled]");
  const valueOf = (el, type) => {
    if (type === "file") return [...(el.files || [])].map((f) => `${f.name}|${f.size}|${digests.get(f) || "?"}`).join(",");
    if (type === "checkbox" || type === "radio") return el.checked ? el.value : "";
    if (el instanceof HTMLSelectElement) return [...el.selectedOptions].filter(sendable).map((o) => o.value).join(",");
    return el.value;
  };
  // The bytes behind each file the identified form holds, so what leaves is the CV Hunter attached and no other with the
  // same name and size. Call it before `sentSnapshot`; a File that was replaced afterwards reads «?» there.
  async function hashFiles() {
    const before = applicationForm && applicationForm.deref();
    if (!before || !before.isConnected || !vacancy || applicationPage !== location.href) return; // the vacancy was identified and the page is still the one filled
    // The same ownership and destination check as the reading: a contact form, another action or a rival file form is never read.
    // The fill holds the page for a moment (`guards`): the reading is only valid once it is over.
    for (let i = 0; i < 100 && guards > 0; i++) await new Promise((done) => setTimeout(done, 50));
    if (guards > 0 || inspect(false, true).state === "help") return;
    // The form read below is the one just verified: a step that replaced the form during the wait ends the reading.
    const owner = applicationForm && applicationForm.deref();
    if (owner !== before || !owner.isConnected) return;
    // Only the one enabled attachment of a form that holds exactly one file, and a CV-sized one: any other document is never read.
    const held = [...ownerList.call(owner)].filter((el) => el instanceof HTMLInputElement && el.type === "file" && (el.files || []).length);
    if (held.length !== 1 || held[0].matches(":disabled") || held[0].files.length !== 1 || held[0].files[0].size > MAX_CV_BYTES) return;
    const file = held[0].files[0];
    // Only the file Hunter attached itself: a substitute is never read, and its «?» digest then fails the comparison.
    if (digests.has(file) || ![...decided.values()].some((d) => d.file === file)) return;
    const sum = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
    digests.set(file, [...new Uint8Array(sum)].map((b) => b.toString(16).padStart(2, "0")).join(""));
  }
  const MAX_CV_BYTES = 20 * 1024 * 1024;
  // Only the application form the fill identified (the one that owns the attached CV): another form of the page is never read.
  // What the browser would send: named, enabled controls, a checked box or radio by its value, a menu by its option values.
  function sentSnapshot() {
    const owner = applicationForm && applicationForm.deref();
    if (!owner || !owner.isConnected) return null;
    const out = [];
    for (const el of ownerList.call(owner)) {
      if (!(el instanceof HTMLInputElement || el instanceof HTMLSelectElement || el instanceof HTMLTextAreaElement)) continue;
      const type = (el.type || "").toLowerCase();
      if (UNLISTED.has(type) || !el.name || el.matches(":disabled")) continue; // :disabled also holds for a disabled fieldset
      if ((type === "checkbox" || type === "radio") && !el.checked) continue;
      const label = labelOf(el) || el.name;
      if (el instanceof HTMLSelectElement && el.multiple) { // one entry per chosen option, as the browser sends them
        for (const o of el.selectedOptions) if (sendable(o)) out.push({ el, label, name: el.name, type, value: o.value });
        continue;
      }
      if (el instanceof HTMLSelectElement && ![...el.selectedOptions].some(sendable)) continue; // nothing the browser would send
      if (type === "file" && el.files && el.files.length > 1) { // one entry per file: an unproven one must not hide behind a proven one
        for (const f of el.files) out.push({ el, label, name: el.name, type, value: `${f.name}|${f.size}|${digests.get(f) || "?"}` });
        continue;
      }
      out.push({ el, label, name: el.name, type, value: valueOf(el, type) });
    }
    return out;
  }

  // What the fill wrote, control by control: the only answers Hunter vouches for. `verify` counts
  // the controls of the identified form that hold something nobody here wrote (`unexplained`: the page's own, custom or
  // late values) and those Hunter wrote that no longer read the same (`changed`).
  // A control Hunter cannot read as one value (a custom menu, switch or yes/no pair) is never vouched for: it counts as unexplained.
  const OPAQUE = "[role=radio], [role=checkbox], [role=switch], [role=listbox], [role=combobox]:not(input):not(select), [aria-checked], [aria-pressed], [aria-selected], button[aria-haspopup], [contenteditable]:not([contenteditable=false])";
  const TECHNICAL = /^(_?csrf\w*|_?token|authenticity_token|_method|utf8|nonce|gh_jid|gh_src|jid|job_id|requisition_id|board_token|fingerprint|recaptcha\w*)$/i;
  function verify() {
    const owner = applicationForm && applicationForm.deref();
    const now = sentSnapshot() || [];
    const opaque = owner && owner.isConnected ? [...owner.querySelectorAll(OPAQUE)].filter((n) => !n.matches("input, select, textarea")).length
      + [...owner.querySelectorAll("button")].filter((b) => YES_NO.test(clean(b.textContent))).length : 0;
    // A required answer that carries no name is not sent: it cannot be vouched for, decided or not.
    const unsent = owner && owner.isConnected ? [...ownerList.call(owner)].filter((el) => (el instanceof HTMLInputElement || el instanceof HTMLSelectElement || el instanceof HTMLTextAreaElement)
      && !el.name && !UNLISTED.has((el.type || "").toLowerCase()) && !el.matches(":disabled") && isRequired([el], labelOf(el))
      && (el.type === "checkbox" || el.type === "radio" ? el.checked : valueOf(el, (el.type || "").toLowerCase()) !== "")).length : 0;
    // Answers the receipt cannot record, decided from names and kinds only (a hidden field's value is never read): a hidden
    // field of the form (the owner's own list, so `form=` attributes count) unless its name is of a known technical kind,
    // and a send button (or image submitter) that carries a name (an image submitter sends its coordinates under it).
    // form.elements leaves image submitters out of its list, so they are asked of the document by their owner.
    const members = owner && owner.isConnected ? [...ownerList.call(owner), ...document.querySelectorAll("input[type=image]")]
      .filter((el) => el.form === owner && el.name && !el.matches(":disabled")) : [];
    // Only the button that would send travels with its name: the one the check reads as the send button, or a shown image.
    const send = (() => { try { return finalButton(); } catch { return null; } })();
    const submits = (el) => el === send || (el.type === "image" && visible(el));
    const unrecorded = members.filter((el) => (el.type === "hidden" && !TECHNICAL.test(el.name)) || submits(el)).length;
    const unexplained = now.filter((e) => e.value !== "" && !decided.has(e.el)).length + opaque + unsent + unrecorded;
    // `moved` counts the answers whose control is no longer the question, name, kind or option Hunter decided (the page
    // restructured it): a corrected value is only `changed`, and may still be kept; a moved control is never vouched for.
    let moved = 0;
    const structural = () => { moved += 1; return true; };
    const changed = [...decided].filter(([el, d]) => {
      // An answer that would not be sent (no name, disabled) is not one Hunter can vouch for either.
      if (!el.isConnected || !owner || el.form !== owner || !el.name || el.name !== d.name || el.matches(":disabled")) return structural();
      if (d.question && clean(labelOf(el)) !== d.question) return structural(); // the question it answers is no longer the one decided
      const type = (el.type || "").toLowerCase();
      if (type === "hidden" || type === "password") return structural(); // a control turned secret since the fill: its value is never read
      if (d.kind && type !== d.kind) return structural(); // a text answer that became a checked box (or any other kind) sends another answer
      if (type === "file") return !d.file || (el.files || [])[0] !== d.file || el.files.length !== 1 ? structural() : false; // still the file Hunter attached
      // A menu the person changed keeps their choice only while that option still says what it said at the fill.
      if (edited.has(el)) return el instanceof HTMLSelectElement && d.menu && ![...el.selectedOptions].filter(sendable).every((o) => d.menu.includes(`${o.value}\u0000${clean(o.text)}`)) ? structural() : true;
      const value = valueOf(el, type);
      if (d.wrote === null || type === "checkbox" || type === "radio") return value === ""; // a choice: still there
      // The option value chosen then and what it said: a page that keeps the value and rewrites the text changed the answer.
      // Lists, never comma-joined strings: two chosen options must not read as one option whose value contains a comma.
      if (el instanceof HTMLSelectElement) {
        const same = (a, b) => a.length === b.length && a.every((x, i) => x === b[i]);
        return !same([...el.selectedOptions].filter(sendable).map((o) => o.value), d.option) || !same([...el.selectedOptions].filter(sendable).map((o) => clean(o.text)), d.text) ? structural() : false;
      }
      return value !== d.wrote;
    }).length;
    return { unexplained, changed, moved, decided: decided.size };
  }

  // The page itself says it does not take automated applications: Hunter fills it and leaves the click to the person.
  const FORBIDS = /\b(no|not|without|prohibit\w*|forbid\w*)\b[^.]{0,40}\b(automated|bots?|scripted?|scripts?)\b[^.]{0,40}(appl|submi)|\b(do not|don['’]t|must not|may not)\s+(use\s+)?(an?\s+)?(automated|bots?|scripts?)\b[^.]{0,80}(appl|submi)|(automated|bot|script)\w*[^.]{0,60}(submissions?|applications?)[^.]{0,60}(prohibited|forbidden|not (allowed|permitted))|(no se permiten?|prohibid[oa]s?)[^.]{0,40}(envíos?|solicitudes|postulaciones)[^.]{0,30}automatizad|no (se admiten|aceptamos)[^.]{0,40}(postulaciones|solicitudes|envíos)[^.]{0,30}automatizad/i;
  const forbids = () => FORBIDS.test(document.body ? document.body.innerText : "");

  // The one rule for «the page says the application arrived», shared by every script that asks.
  const RECEIVED = /\b(thank you for applying|application (has been )?(submitted|received)|we(['’]ve| have) received your application|gracias por postular|solicitud (enviada|recibida)|hemos recibido tu (solicitud|postulaci[oó]n))\b/i;
  const received = () => RECEIVED.test(document.body ? document.body.innerText : "");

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

  globalThis.MiBusquedaForm = Object.freeze({ describe, apply, mark, panel, panelOpen, hasForm, press, watchSteps, inspect: () => inspect(), scopeIds, snapshot, rebind, intact, update, targetOf: (id) => controls.get(id),
    finalButton, sentSnapshot, hashFiles, verify, decidedCount: () => decided.size, technical: (name) => TECHNICAL.test(name), digestOf: (file) => digests.get(file) || null, forbids, received });
})();
