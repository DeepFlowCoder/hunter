// form_window.js: the form window's own reading and the form agent's scope, kept apart from form.js (the extension's script)
// so neither grows past the file cap. Only the window door injects it, before form.js, which hands over the helpers it
// shares; without it the extension's script has no «Comprobar» and no agent scope. Like form.js it never presses or submits:
// it reads labels and the shape of questions, never a value.
globalThis.MiBusquedaWindow = (k) => {
  "use strict";
  const { EDITABLE, IGNORE, PAGE_ERRORS, SKIP, YES_NO, agentSafe, alone, answered, clean, common, nearby, norm, optionLabel, ownLabelText, quietText, seen, usable, visible } = k;

  // The buttons that send the application and those that only move to the next step, by their exact text: the form window's
  // «Comprobar» counts them and never presses either. A submit-type control with any other text may still send, so it is
  // never skipped: the reading asks for help instead of guessing or pressing it to find out.
  const SENDS = /^(submit|submit application|send application|apply|apply now|enviar|enviar solicitud|enviar postulacion|postular|postularme|aplicar|finish|finalizar)$/;
  const MOVES = /^(next|continue|save and continue|save & continue|siguiente|continuar|guardar y continuar)$/;
  const BLOCKERS = "[class*='captcha' i], [class*='turnstile' i], iframe[src*='captcha' i], "
    + "iframe[src*='recaptcha' i], iframe[src*='turnstile' i], iframe[title*='captcha' i]";

  // A control named «elements» hides form.elements on the form itself: the prototype's getter is the real owner list.
  const ownerList = Object.getOwnPropertyDescriptor(HTMLFormElement.prototype, "elements").get;

  const textOf = (b) => norm((b instanceof HTMLInputElement ? (b.type === "image" ? b.alt : b.value) : b.textContent) || b.getAttribute("aria-label"))
    .replace(/^[ .:!]+|[ .:!]+$/g, "");

  // The usable buttons of a form by its own owner list (it follows the form= attribute), with whether each submits. An
  // image input is a submitter the owner list leaves out. A reset or plain button never sends, whatever its text.
  function buttonsOf(form, from = k.vacancy) {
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
  function isApplicationRoute(address, form, from = k.vacancy) {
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

  // A Workday application step draws no form, so it is the vacancy's own only by its address: the one the fill's answer named
  // (the server granted it for the tenant's exact host and the role's own posting path plus /apply/<step>), shown in the top
  // frame of a Workday tenant's page, letter case and query included. The password check stays apart (see isApplicationPage)
  // so «Comprobar» can say why it stops.
  function onStep(given, page = location.href) {
    if (!given || typeof given.page !== "string" || window !== window.top || page !== location.href) return false;
    if (!/^[a-z0-9][a-z0-9-]{0,62}\.wd[0-9]{1,3}\.myworkdayjobs\.com$/.test(location.hostname)) return false;
    let wanted;
    try { wanted = new URL(given.page); } catch { return false; }
    return `${wanted.origin}${wanted.pathname}${wanted.search}` === `${location.origin}${location.pathname}${location.search}`;
  }
  // A password field anywhere means a sign-in or an account page, never a step of the application.
  const hasPassword = () => [...document.querySelectorAll("input")].some((n) => n.type === "password");
  const isApplicationPage = (given, page) => onStep(given, page) && !hasPassword();
  // A rule's question on such a step: its controls sit in no form at all (a native form beside them is not the step's).
  const onPage = (items, given, page) => items.every((n) => ownedBy(n, null)) && isApplicationPage(given, page);

  // A reading on request for the person's «Comprobar»: what is required and still empty, what the page flags, and which
  // buttons send or advance. Labels only, never a value or page text; it writes, presses and renumbers nothing (describe()
  // would renumber the ids the panel links to). state: filling | help | missing | check | step | ready. `onAStep`: the panel's own
  // «Comprobar» and the window's automatic advance may read a Workday step that has no form; the send permit's reading reads only the form.
  function inspect(wantSend = false, ownerOnly = false, onAStep = false) {
    const result = (state, extra = {}) => ({ state, missing: [], flagged: [], reason: "", ...extra });
    if (k.guards > 0) return result("filling");
    // The application is the form Hunter attached the CV to whose own action is an application address the app
    // gave for the chosen vacancy (see ofThisVacancy), kept only while that field still sits in that form, holds the file and no other shown form has a file
    // field of its own. Without those signs nothing of the page is read, not even the file.
    const file = k.application instanceof WeakRef ? k.application.deref() : undefined;
    const form = k.applicationForm && k.applicationForm.deref();
    // The rival check comes before the file is read: with two forms asking for a file, nothing of either is touched.
    // A browser leaves out a disabled control (its fieldset too) and one with no name, so a CV there never leaves with the send.
    if (form && ofThisVacancy(form) && (form.enctype !== "multipart/form-data"
      || (file && file.form === form && (file.matches(":disabled") || !file.getAttribute("name"))))) return result("help", { reason: "upload" });
    const formless = !form || location.href !== k.applicationPage || !ofThisVacancy(form) || !file || !file.isConnected || file.form !== form || !visible(form)
      || [...document.querySelectorAll("input[type=file]")].some((f) => f !== file && f.form && f.form !== form && visible(f.form))
      || file.files.length === 0;
    // Without that form, a Workday step the fill identified by its address (onStep) is read as the page itself: its controls in no
    // form. The send button and the attached file stay the form's alone, so that reading never returns either.
    const step = formless && onAStep && !wantSend && !ownerOnly && k.pagePage === location.href && onStep(k.pageVacancy, k.pagePage);
    if (formless && !step) return result("help", { reason: "forms" });
    const own = step ? null : form;
    const owned = own ? [...ownerList.call(own)] : [...document.querySelectorAll("input, select, textarea, button")].filter((n) => n.form === null);
    if (owned.some((n) => n.type === "password") || (step && hasPassword())) return result("help", { reason: "password" });
    if (step && [...document.querySelectorAll("input, select, textarea")].some((n) => n.form && visible(n))) return result("help", { reason: "forms" });
    if ([...(own || document).querySelectorAll(BLOCKERS)].some(visible)) return result("help", { reason: "captcha" });
    if (ownerOnly) return result("check"); // only who owns the file: no answer, label or warning is read
    const missing = [];
    const flagged = [];
    const groups = new Map();
    for (const el of owned) {
      const control = el instanceof HTMLInputElement || el instanceof HTMLSelectElement || el instanceof HTMLTextAreaElement;
      const type = (el.type || "").toLowerCase();
      const name = el.getAttribute("name") || el.getAttribute("data-automation-id") || el.id || "";
      // The browser refuses a send for any control it validates, whether Hunter reads or fills it or not. A step sends by script:
      // nothing there is validated by the browser, so what the person cannot see is not read.
      const unseen = !control || SKIP.has(type) || IGNORE.test(name) || IGNORE.test(el.className || "")
        || !(type === "file" || (!el.readOnly && visible(el)));
      if (unseen || el.matches(":disabled")) {
        if (own && el.willValidate && !el.validity.valid) flagged.push(control ? "un campo que no veo" : "un botón de la página");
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
    const inForm = (selector) => [...new Set([...(own || document).querySelectorAll(selector), ...owned.filter((n) => n.matches(selector))])]
      .filter((n) => ownedBy(n, own) && visible(n));
    // A required question drawn with custom controls (buttons, ARIA widgets): answered only if its own state says so;
    // with no state to read the reading cannot tell and asks for help instead of calling the form ready. Workday's lists are read below.
    const custom = inForm("[aria-required=true]").filter((n) => !n.matches("input, select, textarea") && !k.wd.isDropdown(n));
    const yesNo = new Set();
    for (const button of inForm("button")) {
      const parent = button.parentElement;
      if (!parent || yesNo.has(parent) || !YES_NO.test(clean(button.textContent))) continue;
      const group = [...parent.querySelectorAll("button")].filter((b) => ownedBy(b, own));
      if (group.length < 2 || !group.every((b) => YES_NO.test(clean(b.textContent)))) continue;
      yesNo.add(parent);
      if (!custom.includes(parent) && /[*\u2731]/.test(nearby(parent, group))) custom.push(parent);
    }
    for (const node of custom) {
      const states = (node.matches("[aria-checked], [aria-pressed], [aria-selected]") ? [node]
        : [...node.querySelectorAll("[aria-checked], [aria-pressed], [aria-selected], input[type=radio], input[type=checkbox]")])
        .filter((n) => ownedBy(n, own) && (node.getAttribute("aria-required") !== "true" || n.closest("[aria-required=true]") === node));
      const current = states.filter((n) => !n.matches(":disabled") && !n.closest("[aria-disabled=true], [inert]"));
      if (!current.length) return result("help", { reason: "custom" });
      const on = current.some((n) => n.checked === true || ["aria-checked", "aria-pressed", "aria-selected"]
        .some((a) => n.getAttribute(a) === "true"));
      const label = checkLabel([node], node);
      if (!on) missing.push(label);
      else if (node.getAttribute("aria-invalid") === "true" || node.closest("[aria-invalid=true]")) flagged.push(label);
    }
    // A custom menu (a button that opens a list) marked required cannot be read, and Hunter never opens it to find out. A
    // Workday list shows its answer on its button: required (an asterisk, or its name ending in «Required») and showing none is
    // missing. Its question comes from Workday's own reading, never its name, which also holds the answer.
    for (const menu of inForm("button[aria-haspopup], [role=combobox]:not(input):not(select)")) {
      if (k.wd.isDropdown(menu)) {
        const label = k.wd.label(menu) || "una pregunta";
        const marked = isRequired([menu], label) || /\brequired$/i.test(clean(menu.getAttribute("aria-label")));
        // A date picker shows its placeholder (MM, DD) as text: whether a date was chosen is not read, and the date stays the person's.
        if (marked && (k.wd.isDate(menu, label) || k.wd.isDate(menu, clean(menu.getAttribute("aria-label"))))) return result("help", { reason: "custom" });
        if (marked && !k.wd.answered(menu)) missing.push(label);
      } else if (isRequired([menu], checkLabel([menu], menu.parentElement))) return result("help", { reason: "custom" });
    }
    // A question the page marks invalid is flagged by its label even when it is optional or already answered.
    for (const node of inForm("[aria-invalid=true]")) {
      if (node.matches("input, select, textarea")) continue;
      const label = k.wd.isDropdown(node) ? k.wd.label(node) || "una pregunta" : checkLabel([node], node);
      if (!flagged.includes(label)) flagged.push(label);
    }
    // The page's own notices are never copied: their text can hold what the person typed. A shown notice of any kind
    // (alert, assertive live region, error box) means the page rejected something this reading cannot classify.
    if (inForm(PAGE_ERRORS).some((n) => clean(n.textContent))) flagged.push("un aviso de la página");
    // A step's buttons all send by script, if at all: there they are told apart by their text alone, and none is ever returned.
    const buttons = own ? buttonsOf(own) : [...document.querySelectorAll("button, [role=button], input[type=submit], input[type=button]")]
      .filter((b) => ownedBy(b, null) && usable(b)).map((b) => ({ el: b, text: textOf(b), submit: true, elsewhere: false }));
    // A dialog form only closes its dialog: whatever its button says, it sends nothing.
    if (buttons.some((b) => b.elsewhere) || (own && (own.getAttribute("method") || "").toLowerCase() === "dialog")) {
      return result("help", { reason: "buttons" });
    }
    const sends = buttons.filter((b) => b.submit && SENDS.test(b.text)).length;
    const moves = buttons.filter((b) => MOVES.test(b.text)).length;
    const other = Boolean(own) && buttons.some((b) => b.submit && !SENDS.test(b.text) && !MOVES.test(b.text));
    const base = { missing, flagged };
    if (sends > 1 || (sends === 1 && (other || moves > 0))) return result("help", { reason: "buttons" });
    if (sends === 0) return result(moves > 0 && !other ? "step" : "help", { ...base, reason: moves > 0 && !other ? "" : "no-send" });
    if (missing.length) return result("missing", base);
    if (flagged.length) return result("check", base);
    // The element leaves this function only when the reading says ready and only to `finalButton`, whose one caller is
    // enviar_ventana.js: the panel's own check asks for nothing.
    return result("ready", wantSend ? { send: buttons.find((b) => b.submit && SENDS.test(b.text)).el } : {});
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
    const form = k.applicationForm && k.applicationForm.deref();
    if (!form || !form.isConnected || location.href !== k.applicationPage || !ofThisVacancy(form)) return [];
    // By the form's own owner list (the form attribute counts, not the place in the tree), and only a question whose label
    // is its own: a label borrowed from the text around it or a placeholder could belong to a neighbour.
    const inForm = (n) => ("form" in n ? n.form === form : form.contains(n));
    const typed = [...document.querySelectorAll(`input, textarea, ${EDITABLE}`)].filter((n) => !["radio", "checkbox", "hidden", "file", "password"].includes(n.type))
      .map((n) => clean("value" in n ? n.value : n.textContent).toLowerCase()).filter((text) => text.length >= 3);
    // Only a question `apply` would write: the same `answered` it skips by, so no question is offered that it then leaves.
    return [...k.controls].filter(([id, target]) => {
      const nodes = [].concat(target);
      const entry = k.entries.get(id);
      return entry && entry.kind !== "buttons" && entry.type !== "listbox" && entry.type !== "prompt" && nodes.every((n) => n instanceof Element) && agentSafe(entry, nodes, typed)
        && nodes.every(namesOneOption) && nodes.every(editable) && !answered(target) && nodes.every(inForm);
    }).map(([id]) => id);
  }

  // What the form agent was asked about, by the live nodes and the form each belongs to: describe() numbers the controls anew
  // every time, so the numbers alone never say which question an answer is for.
  function snapshot(ids) {
    return new Map(ids.filter((id) => k.controls.has(id)).map((id) => {
      const nodes = [].concat(k.controls.get(id));
      return [id, { nodes, owners: nodes.map((n) => ("form" in n ? n.form : null)), label: k.labels.get(id), shape: shapeOf(nodes) }];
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

  const intact = (entry) => k.applicationPage === location.href
    && entry.nodes.every((n, i) => n.isConnected && ("form" in n ? n.form : null) === entry.owners[i]
      && (!entry.owners[i] || ofThisVacancy(entry.owners[i])))
    && shapeOf(entry.nodes) === entry.shape;

  // The numbers the same nodes carry after the last describe(), or null when any of them is gone, moved to another form or
  // asked under another label: the turn is then dropped whole.
  function rebind(snap, ids) {
    const now = new Map();
    for (const [id, target] of k.controls) {
      const nodes = [].concat(target);
      now.set(nodes[0], { id, nodes });
    }
    const map = new Map();
    for (const id of ids) {
      const was = snap.get(id);
      const here = was && now.get(was.nodes[0]);
      const same = here && here.nodes.length === was.nodes.length && here.nodes.every((n, i) => n === was.nodes[i]);
      if (!same || !intact(was) || k.labels.get(here.id) !== was.label) return null;
      map.set(id, here.id);
    }
    return map;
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
    if (type === "file") return [...(el.files || [])].map((f) => `${f.name}|${f.size}|${k.digests.get(f) || "?"}`).join(",");
    if (type === "checkbox" || type === "radio") return el.checked ? el.value : "";
    if (el instanceof HTMLSelectElement) return [...el.selectedOptions].filter(sendable).map((o) => o.value).join(",");
    return el.value;
  };
  // The bytes behind each file the identified form holds, so what leaves is the CV Hunter attached and no other with the
  // same name and size. Call it before `sentSnapshot`; a File that was replaced afterwards reads «?» there.
  async function hashFiles() {
    const before = k.applicationForm && k.applicationForm.deref();
    if (!before || !before.isConnected || !k.vacancy || k.applicationPage !== location.href) return; // the vacancy was identified and the page is still the one filled
    // The same ownership and destination check as the reading: a contact form, another action or a rival file form is never read.
    // The fill holds the page for a moment (`k.guards`): the reading is only valid once it is over.
    for (let i = 0; i < 100 && k.guards > 0; i++) await new Promise((done) => setTimeout(done, 50));
    if (k.guards > 0 || inspect(false, true).state === "help") return;
    // The form read below is the one just verified: a step that replaced the form during the wait ends the reading.
    const owner = k.applicationForm && k.applicationForm.deref();
    if (owner !== before || !owner.isConnected) return;
    // Only the one enabled attachment of a form that holds exactly one file, and a CV-sized one: any other document is never read.
    const held = [...ownerList.call(owner)].filter((el) => el instanceof HTMLInputElement && el.type === "file" && (el.files || []).length);
    if (held.length !== 1 || held[0].matches(":disabled") || held[0].files.length !== 1 || held[0].files[0].size > MAX_CV_BYTES) return;
    const file = held[0].files[0];
    // Only the file Hunter attached itself: a substitute is never read, and its «?» digest then fails the comparison.
    if (k.digests.has(file) || ![...k.decided.values()].some((d) => d.file === file)) return;
    const sum = await crypto.subtle.digest("SHA-256", await file.arrayBuffer());
    k.digests.set(file, [...new Uint8Array(sum)].map((b) => b.toString(16).padStart(2, "0")).join(""));
  }
  const MAX_CV_BYTES = 20 * 1024 * 1024;
  // Only the application form the fill identified (the one that owns the attached CV): another form of the page is never read.
  // What the browser would send: named, enabled controls, a checked box or radio by its value, a menu by its option values.
  function sentSnapshot() {
    const owner = k.applicationForm && k.applicationForm.deref();
    if (!owner || !owner.isConnected) return null;
    const out = [];
    for (const el of ownerList.call(owner)) {
      if (!(el instanceof HTMLInputElement || el instanceof HTMLSelectElement || el instanceof HTMLTextAreaElement)) continue;
      const type = (el.type || "").toLowerCase();
      if (UNLISTED.has(type) || !el.name || el.matches(":disabled")) continue; // :disabled also holds for a disabled fieldset
      if ((type === "checkbox" || type === "radio") && !el.checked) continue;
      const label = k.labelOf(el) || el.name;
      if (el instanceof HTMLSelectElement && el.multiple) { // one entry per chosen option, as the browser sends them
        for (const o of el.selectedOptions) if (sendable(o)) out.push({ el, label, name: el.name, type, value: o.value });
        continue;
      }
      if (el instanceof HTMLSelectElement && ![...el.selectedOptions].some(sendable)) continue; // nothing the browser would send
      if (type === "file" && el.files && el.files.length > 1) { // one entry per file: an unproven one must not hide behind a proven one
        for (const f of el.files) out.push({ el, label, name: el.name, type, value: `${f.name}|${f.size}|${k.digests.get(f) || "?"}` });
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
    const owner = k.applicationForm && k.applicationForm.deref();
    const now = sentSnapshot() || [];
    const opaque = owner && owner.isConnected ? [...owner.querySelectorAll(OPAQUE)].filter((n) => !n.matches("input, select, textarea")).length
      + [...owner.querySelectorAll("button")].filter((b) => YES_NO.test(clean(b.textContent))).length : 0;
    // A required answer that carries no name is not sent: it cannot be vouched for, decided or not.
    const unsent = owner && owner.isConnected ? [...ownerList.call(owner)].filter((el) => (el instanceof HTMLInputElement || el instanceof HTMLSelectElement || el instanceof HTMLTextAreaElement)
      && !el.name && !UNLISTED.has((el.type || "").toLowerCase()) && !el.matches(":disabled") && isRequired([el], k.labelOf(el))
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
    const unexplained = now.filter((e) => e.value !== "" && !k.decided.has(e.el)).length + opaque + unsent + unrecorded;
    // `moved` counts the answers whose control is no longer the question, name, kind or option Hunter decided (the page
    // restructured it): a corrected value is only `changed`, and may still be kept; a moved control is never vouched for.
    let moved = 0;
    const structural = () => { moved += 1; return true; };
    const changed = [...k.decided].filter(([el, d]) => {
      // An answer that would not be sent (no name, disabled) is not one Hunter can vouch for either.
      if (!el.isConnected || !owner || el.form !== owner || !el.name || el.name !== d.name || el.matches(":disabled")) return structural();
      if (d.question && clean(k.labelOf(el)) !== d.question) return structural(); // the question it answers is no longer the one decided
      const type = (el.type || "").toLowerCase();
      if (type === "hidden" || type === "password") return structural(); // a control turned secret since the fill: its value is never read
      if (d.kind && type !== d.kind) return structural(); // a text answer that became a checked box (or any other kind) sends another answer
      if (type === "file") return !d.file || (el.files || [])[0] !== d.file || el.files.length !== 1 ? structural() : false; // still the file Hunter attached
      // A menu the person changed keeps their choice only while that option still says what it said at the fill.
      if (k.typedIn.has(el)) return el instanceof HTMLSelectElement && d.menu && ![...el.selectedOptions].filter(sendable).every((o) => d.menu.includes(`${o.value}\u0000${clean(o.text)}`)) ? structural() : true;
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
    return { unexplained, changed, moved, decided: k.decided.size };
  }

  // The page itself says it does not take automated applications: Hunter fills it and leaves the click to the person.
  const FORBIDS = /\b(no|not|without|prohibit\w*|forbid\w*)\b[^.]{0,40}\b(automated|bots?|scripted?|scripts?)\b[^.]{0,40}(appl|submi)|\b(do not|don['’]t|must not|may not)\s+(use\s+)?(an?\s+)?(automated|bots?|scripts?)\b[^.]{0,80}(appl|submi)|(automated|bot|script)\w*[^.]{0,60}(submissions?|applications?)[^.]{0,60}(prohibited|forbidden|not (allowed|permitted))|(no se permiten?|prohibid[oa]s?)[^.]{0,40}(envíos?|solicitudes|postulaciones)[^.]{0,30}automatizad|no (se admiten|aceptamos)[^.]{0,40}(postulaciones|solicitudes|envíos)[^.]{0,30}automatizad/i;
  const forbids = () => FORBIDS.test(document.body ? document.body.innerText : "");

  // The one rule for «the page says the application arrived», shared by every script that asks.
  const RECEIVED = /\b(thank you for applying|application (has been )?(submitted|received)|we(['’]ve| have) received your application|gracias por postular|solicitud (enviada|recibida)|hemos recibido tu (solicitud|postulaci[oó]n))\b/i;
  const received = () => RECEIVED.test(document.body ? document.body.innerText : "");

  // ---- The person's edits and the questions a page reused while they held an answer (the window's reading only) ----
  const { askedOf, reworded, owed, wd, of, stateOf, shownAnswer, unmark, realControls, peersOf, groupLabel, optionText, labelOf } = k;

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

  // One entry per owed question: a group is one, two controls with the same words are two.
  function owedList() {
    const done = new Set();
    const out = [];
    for (const [el, now] of owed) {
      if (!el.isConnected || !visible(el) || done.has(el)) continue;
      for (const member of groupOf(el)) done.add(member);
      out.push({ el, now });
    }
    return out;
  }
  const groupOf = (el) => (el instanceof HTMLInputElement && el.name && (el.type === "radio" || el.type === "checkbox") ? peersOf(el) : [el]);
  // The owed questions as rows for «Te tocan» (those apply() already listed are left out).
  function owedRows(results) {
    const listed = new Set(results.flatMap((r) => (k.controls.has(r.id) ? realControls(k.controls.get(r.id)) : [])));
    return owedList().filter(({ el }) => !groupOf(el).some((member) => listed.has(member)))
      .map(({ el, now }) => ({ id: "", action: "leave", label: now.split("\n")[0], target: el, owed: true, note: "La pregunta cambió y el campo conserva una respuesta: revísala tú." }));
  }
  // What is left for the person: the listed questions and the owed ones, each counted once (the panel's rows and the click read this same number).
  const pendingCount = () => (k.drawn ? k.drawn.left.filter((item) => !item.owed).length + owedList().length : Infinity);  // an owed row of apply() is one of owedList(), never counted twice

  // describe()'s tracking: menus that keep their selection are not described, but a reworded one still holds the earlier question's answer.
  // A control the page kept but reworded is chosen for by what it asks now, on this reading and every later one: the name stays for the
  // reserved-question checks (salary, demographics), and the door never matches it to a value. `reword`: only the confirmed page's reading.
  function track(out, reword) {
    for (const entry of out) {
      const first = realControls(k.controls.get(entry.id))[0];
      if (reword && first && askedOf.has(first) && askedOf.get(first) !== questionOf(first)) reworded.add(first);
      if (reword && first && reworded.has(first)) entry.reworded = true;
    }
    const held = [...out.flatMap((entry) => realControls(k.controls.get(entry.id)).map((el) => [el, answered(k.controls.get(entry.id))])), ...wd.buttons().map((b) => [b, true])];
    for (const [el, has] of held) {
      if (!el) continue;
      const [now, was] = [questionOf(el), askedOf.get(el)];
      askedOf.set(el, now);
      if (was !== undefined && was !== now && has) owed.set(el, now);
    }
  }
  const keeps = (b) => owed.has(b) || (askedOf.has(b) && askedOf.get(b) !== questionOf(b));  // a menu that keeps its answer under another question is described again

  // The person's own input on a control that holds an earlier question's answer settles it (a click only on a button, which sends no input).
  function settleOwed(hit, event) {
    let settled = false;
    for (const el of [...owed.keys()]) if ((el === hit || el.contains(hit)) && (event.type !== "click" || el instanceof HTMLButtonElement)) { groupOf(el).forEach((member) => owed.delete(member)); settled = true; }
    if (settled && k.drawn && document.getElementById("mi-busqueda-panel")) k.panel({ ...k.drawn, left: k.drawn.left.filter((item) => !item.owed || owedList().some(({ el }) => groupOf(el).includes(item.target))) });
  }

  // A control the person touched, even if they put it back as it was, is theirs; this script's own writes are not edits.
  function edited(event) {
    const hit = event.target;
    if (!(hit instanceof Element) || k.writingNow.some((el) => el === hit || el.contains(hit))) return;
    if (event.isTrusted) settleOwed(hit, event);
    for (const [id, target] of k.controls) {
      for (const el of realControls(target)) {
        if (el === hit || el.contains(hit)) {
          // Native controls say by input or change that the value changed (reopening a menu or re-pressing a radio does not); only a button pair, which sends neither, counts by its click.
          if (event.type === "click" && (el instanceof HTMLSelectElement || el instanceof HTMLTextAreaElement || el instanceof HTMLInputElement)) continue;
          const key = k.readings.get(id).key, now = stateOf(target), st = of(key);
          // A pair that shows no choice is judged as the click arrives (a button that stops the event never reaches the bubbling phase); one that shows a choice, after the page handled it.
          if (event.type === "click" && event.eventPhase === Event.CAPTURING_PHASE && now !== "") continue;
          // A pair's click is judged after the page handled it (bubbling): the answer it shows now against the one last read, so a press that toggled the chosen button off is an edit and one the page ignored is not. A pair that shows no choice either time cannot prove the press changed nothing.
          if (now !== null && now === st.last && (event.type !== "click" || now !== "")) continue;
          st.last = now; st.by = event.isTrusted ? "person" : "page";  // the last known change tells who: a script's event shows the answer moved, not who moved it
          const retire = Boolean(st.rule);  // only an applied rule has a mark to take off; any other pending row keeps its reason
          st.rule = null;
          if (retire || k.drawn?.left.some((item) => item.key === key && (st.ruled || /^(?:Lo cambiaste tú|La página cambió)/.test(item.note || "")))) correct(key, target, retire);
        }
      }
    }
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

  function correct(key, target, retire) {
    if (retire) unmark(target);
    if (!k.drawn || !document.getElementById("mi-busqueda-panel")) return;
    const row = k.drawn.filled.find((item) => item.key === key);
    if (!row && !k.drawn.left.some((item) => item.key === key)) return;
    k.panel({ ...k.drawn, filled: k.drawn.filled.filter((item) => item !== row), left: [...k.drawn.left.filter((item) => item.key !== key), { ...(row || k.drawn.left.find((item) => item.key === key)), note: k.whose(key) }] });
  }

  let watching = false;
  function watchEdits() {
    if (!watching) for (const [type, capture] of [["input", true], ["change", true], ["click", true], ["click", false]]) document.addEventListener(type, edited, capture);
    watching = true;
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
      const waiting = !r.missing.length && !r.flagged.length && pendingCount() > 0 && pendingCount() !== Infinity;
      const todo = [waiting ? "quedan preguntas en «Te tocan»" : "", r.missing.length ? `falta: ${list(r.missing)}` : "", r.flagged.length ? `revisa: ${list(r.flagged)}` : ""].filter(Boolean);
      if (k.advances()) return `Es un paso intermedio${todo.length ? ` y ${todo.join("; ")}` : ""}. ${todo.length ? "Resuélvelo tú; " : ""}Hunter solo pulsa «Save and Continue» si el paso queda completo y no lo has tocado${todo.length ? "" : "; si no lo hace, púlsalo tú"}.`;
      return todo.length ? `Es un paso intermedio y ${todo.join("; ")}. Pulsa Siguiente tú cuando esté listo.`
        : "Es un paso intermedio y no veo nada obligatorio sin contestar. Pulsa Siguiente tú.";
    }
    if (r.state === "missing") return `Falta contestar: ${list(r.missing)}.`;
    return `La página marca algo para revisar: ${list(r.flagged)}.`;
  }


  return { buttonsOf, isApplicationRoute, onPage, ownRequired, questionOf, track, keeps, settleOwed, watchEdits, followPair, describeReading, expose: { pending: pendingCount, questionOf, owedRows, owedCount: () => owedList().length, inspect: () => inspect(), check: () => inspect(false, false, true), scopeIds, snapshot, rebind, intact, finalButton, sentSnapshot, hashFiles, verify, decidedCount: () => k.decided.size, forbids, received } };
};
