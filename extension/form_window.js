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

  // A reading on request for the person's «Comprobar»: what is required and still empty, what the page flags, and which
  // buttons send or advance. Labels only, never a value or page text; it writes, presses and renumbers nothing (describe()
  // would renumber the ids the panel links to). state: filling | help | missing | check | step | ready.
  function inspect() {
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
    if (!form || location.href !== k.applicationPage || !ofThisVacancy(form) || !file || !file.isConnected || file.form !== form || !visible(form)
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
      return entry && entry.kind !== "buttons" && nodes.every((n) => n instanceof Element) && agentSafe(entry, nodes, typed)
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

  return { buttonsOf, isApplicationRoute, ownRequired, expose: { inspect, scopeIds, snapshot, rebind, intact } };
};
