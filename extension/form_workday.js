// form_workday.js: Workday's own menus and prompts, kept apart from form.js (the file cap). The extension and the form window load it
// first and form.js hands over the helpers it shares; it only reads labels and presses through form.js's one click helper `press`, so
// it never submits and never simulates a key. Recognised only on a Workday tenant's page.
globalThis.MiBusquedaWorkday = (k) => {
  "use strict";
  const { alone, byIds, clean, labelOf, nearby, native, notify, ownText, pause, press, pressable, usable, visible } = k;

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
  // Question and option equality, as `N` of tooling/respuestas_datos.py judges it: whole text, NFKC, case-folded, accents dropped only from
  // Latin letters, a dash between letters read as a space, the right quote as an apostrophe, edge punctuation ignored. Case folding is
  // upper- then lower-casing, twice (Straße, Straẞe and ᾳ expand as Python's casefold does), with the dotless ı held apart from i, which casefold keeps apart.
  // No look-behind: WebKit before Safari 16.4 would not load the script.
  // The characters Python's \s reads as space (not JavaScript's, which adds U+FEFF and lacks U+001C-1F and U+0085), so both sides count options alike.
  const SPACES = /[\t-\r \u001c-\u001f\u0085\u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000]+/g;
  const fold = (t) => t.toUpperCase().toLowerCase().toUpperCase().toLowerCase();
  const same = (a, b) => {
    const form = (t) => String(t || "").normalize("NFKC").replace(/\u2019/g, "'").split("\u0131").map(fold).join("\u0131").normalize("NFD").replace(/(\p{Script=Latin})\p{Mn}+/gu, "$1").normalize("NFC")
      .replace(/([\p{L}\p{N}_])[\u2010-\u2015-](?=[\p{L}\p{N}_])/gu, "$1 ").replace(SPACES, " ").replace(/^[ .,:;!?\u00bf\u00a1*"']+|[ .,:;!?\u00bf\u00a1*"']+$/g, "");
    return form(a) === form(b) && form(a) !== "";
  };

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

  // The one option of a Workday list whose whole text is the wanted one, by the equality the standing answers use. A standing answer
  // may name several wordings of one answer (every way to say «prefer not to say»): still exactly one option may say any of them.
  const says = (text, value) => [].concat(value).some((v) => same(text, v));
  function exactOption(box, value) {
    const found = [...box.querySelectorAll("[role=option]")].filter((o) => says(o.textContent, value));
    return found.length === 1 && pressable(found[0]) ? found[0] : null;
  }

  const listboxes = () => new Set([...document.querySelectorAll("[role=listbox]")].filter(visible));
  const SELECTED = "[data-automation-id=selectedItem]";

  // A list is the control's by aria-labelledby only when the control is the one control (button or box) the list names.
  function labelledBy(list, control) {
    const owners = String(list.getAttribute("aria-labelledby") || "").split(/\s+/).map((id) => id && document.getElementById(id)).filter((n) => n && n.matches("button, input"));
    return owners.length === 1 && owners[0] === control;
  }
  // Whether another explicit relation (aria-controls, aria-owns or the controls its aria-labelledby names) points the list at a control other than this one: no one in particular opened it.
  const claimed = (list, control) => [...document.querySelectorAll(`[aria-controls~="${CSS.escape(list.id)}"], [aria-owns~="${CSS.escape(list.id)}"]`)].some((n) => n !== control)
    || String(list.getAttribute("aria-labelledby") || "").split(/\s+/).map((id) => id && document.getElementById(id)).some((n) => n && n !== control && n.matches("button, input"));
  // The list this control opened: the one its aria-controls or aria-owns names, else the one list that was not on the page before the
  // control was pressed and that is tied to the question: named by the control's id (aria-labelledby) or drawn inside the question's own
  // container when that holds this question alone. A list that was already open (a neighbour's, even one this control names), two new ones or a new one tied to nothing belong to no one in particular: none is chosen.
  function listFor(control, before, owner) {
    const ids = [...new Set(`${control.getAttribute("aria-controls") || ""} ${control.getAttribute("aria-owns") || ""}`.split(/\s+/).filter(Boolean))];
    if (ids.length) {
      const named = [...new Set(ids.map((id) => document.getElementById(id)))].filter((n) => n && n.getAttribute("role") === "listbox" && visible(n) && !before.has(n) && !claimed(n, control));
      return named.length === 1 ? named[0] : null;
    }
    const tied = (n) => (alone(owner, [control]) && owner.contains(n)) || labelledBy(n, control);
    const fresh = [...listboxes()].filter((n) => !before.has(n));
    return fresh.length === 1 && tied(fresh[0]) && !claimed(fresh[0], control) ? fresh[0] : null;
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
  async function chooseDropdown(button, value, label, stop = () => false, asked = label) {
    const owner = button.parentElement || button;
    const sameQuestion = () => button.isConnected && visible(button) && isDropdown(button) && (button.parentElement || button) === owner && !isDate(button, asked) && same(dropdownLabel(button, true), asked);
    const free = () => sameQuestion() && usable(button) && EMPTY_MENU.test(clean(button.textContent));
    if (!free()) return false;
    const before = listboxes();
    if (!press(button, { kind: "open", owner, label })) return false;
    const { box, wanted } = await awaitOption(() => (button.isConnected ? listFor(button, before, owner) : null), value, stop);
    if (!wanted || !free() || !press(wanted, { kind: "option", owner, listbox: box, label })) {
      // null: the person answered this same question before any option was pressed (even if the page then disabled the button); their focus stays put
      if (sameQuestion() && !EMPTY_MENU.test(clean(button.textContent))) return null;
      button.blur();
      return false;
    }
    await pause(50);
    return says(button.textContent, value);
  }

  // Workday's multiselect prompt: type exactly the wanted text in an empty search box, then choose the one new option that shows
  // it. The text goes nowhere else. Anything the person does meanwhile (a key of their own in the box, an option chosen, the question
  // replaced) ends the attempt without choosing, and the text is taken back out only while it is still the one Hunter typed.
  async function choosePrompt(input, value, label, stop = () => false, asked = label, pass = {}) {
    const owner = typeof value === "string" ? promptOf(input) : null;  // only one text is ever typed
    // The control still being this prompt's box and still asking this question, as of right now: asked again after focus(), which a page may answer by reusing the box.
    const ours = () => input.isConnected && promptOf(input) === owner && usable(input) && !input.readOnly && !isDate(input, asked) && same(labelOf(input, true), asked);
    if (!owner || !ours() || input.value !== "" || owner.querySelector(SELECTED)) return false;
    const before = listboxes();
    let theirs = false;
    const watch = (e) => { if (e.isTrusted) theirs = pass.taken = true; };  // Hunter's own events are untrusted, a person's are not
    input.addEventListener("input", watch, true);
    input.focus();
    if (!ours() || input.value !== "" || owner.querySelector(SELECTED)) {
      input.removeEventListener("input", watch, true);
      return false;
    }
    native.input.call(input, value);
    notify(input, false);  // a list that closes when the box loses focus must stay open while it is searched
    try {
      const { box, wanted } = await awaitOption(() => (input.isConnected ? listFor(input, before, owner) : null), value, stop);
      const mine = () => !theirs && ours() && input.value === value && !owner.querySelector(SELECTED);
      if (!wanted || !mine() || !press(wanted, { kind: "option", owner, listbox: box, label })) {
        if (!theirs && !stop() && ours() && input.value === value) {  // after a stop (Review, another question) nothing more is written, not even taking the text back
          native.input.call(input, "");
          notify(input);
          input.blur();
        }
        return false;
      }
    } finally {
      input.removeEventListener("input", watch, true);
    }
    await pause(50);
    return [...owner.querySelectorAll(SELECTED)].some((n) => same(n.textContent, value));
  }

  // A prompt the person already answered, or one inside a date, is not Hunter's to read or write.
  const left = (n) => Boolean(promptOf(n)) && (promptOf(n).querySelector(SELECTED) !== null || n.value !== "" || isDate(n, labelOf(n, true) || ""));
  const buttons = () => [...document.querySelectorAll("button[aria-haspopup]")].filter((b) => isDropdown(b) && !b.disabled && visible(b) && !b.closest("select"));
  // The entries describe() lists for the buttons: a question is a menu of no options, since its list exists only while it is open.
  // `keep`: the menus that hold an answer the page kept for another question are described too, so the saved answer can tell whether that selection is this question's.
  const dropdowns = (strict, keep = null) => buttons().map((button) => ({ button, kind: "menu", type: "listbox", label: dropdownLabel(button, strict), options: [],
    name: button.getAttribute("data-automation-id") || button.id || "" })).filter(({ button, label }) => label && !isDate(button, label) && (EMPTY_MENU.test(clean(button.textContent)) || Boolean(keep && keep.has(button))));
  // A menu or prompt the person already answered is theirs: apply() neither writes it nor lists it as left undone. A step's menus are
  // told apart by their question, never by an id the page renumbers.
  const answered = (t) => (isDropdown(t) ? !EMPTY_MENU.test(clean(t.textContent)) : Boolean(promptOf(t).querySelector(SELECTED)) || t.value !== "");
  const shown = (t) => (isDropdown(t) ? clean(t.textContent) : [...promptOf(t).querySelectorAll(SELECTED)].map((n) => clean(n.textContent)).join(", "));
  // Once the person took a box over, nothing else of this pass moves the focus or opens a list: their next key goes where they put it.
  const choose = (t, value, label, stop, asked, pass = {}) => (pass.taken ? false : isDropdown(t) ? chooseDropdown(t, value, label, stop, asked) : choosePrompt(t, value, label, stop, asked, pass));
  const present = () => inWorkday() && (buttons().length > 0
    || [...document.querySelectorAll("[data-automation-id=searchBox]")].some((n) => promptOf(n) && visible(n) && labelOf(n, true) && !left(n)));
  const signature = (el) => (el instanceof HTMLButtonElement ? dropdownLabel(el) : promptOf(el) ? labelOf(el) : null);
  // Whether the person has pressed this list's button since the call (a key that activates a button gives a click too): Hunter's own
  // presses are untrusted events. A list opened by an arrow key alone is not seen, so its change is reported as the page's.
  function opened(t) {
    let theirs = false;
    if (isDropdown(t)) for (const type of ["pointerdown", "mousedown", "click"]) t.addEventListener(type, (e) => { if (e.isTrusted) theirs = true; }, true);
    return () => theirs;
  }
  return { isDate, isDropdown, buttons: () => [...buttons().filter((b) => !EMPTY_MENU.test(clean(b.textContent)) && dropdownLabel(b, true)),
      ...[...document.querySelectorAll("[data-automation-id=searchBox]")].filter((n) => promptOf(n) && visible(n) && labelOf(n, true) && promptOf(n).querySelector(SELECTED) !== null && !isDate(n, labelOf(n, true) || ""))], isPrompt: (n) => Boolean(promptOf(n)), left, type: (n) => (isDropdown(n) ? "listbox" : promptOf(n) ? "prompt" : ""), isMenu: (n) => isDropdown(n) || Boolean(promptOf(n)), dropdowns, label: (t) => dropdownLabel(t, true),
    answered, shown, choose, present, signature, opened, chosen: (t, value) => isDropdown(t) && says(t.textContent, value) };
};
