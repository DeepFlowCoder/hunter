// avanzar_ventana.js: the one function in Hunter that presses a step's «Save and Continue». The form window runs it in its own
// content world beside puente_ventana.js, which calls `step` after each step's fill with the page address the server confirmed for the
// chosen vacancy's step and the questions that fill read. The step is read by `MiBusquedaForm.check` (the rules of «Comprobar ahora»).
// The button comes from the fixed table below by the exact visible text, inside the system's own navigation control, never by an
// automation id alone; a page of no listed system never advances. It presses a step at most once, stops for good when the person
// touches the page in that step or a pressed step does not change, and its journey ends on reaching Review.
(() => {
  "use strict";
  if (globalThis.HunterAvanzar || window !== window.top) return;
  const sleep = (ms) => new Promise((done) => setTimeout(done, ms));

  // Per system: where its tenant's pages live, the control that holds its step buttons, and the exact texts that advance a step.
  // Another multi-step system joins only with its own fixture, test and exact button text.
  const TABLE = Object.freeze({
    workday: Object.freeze({
      host: /^[a-z0-9-]+\.(?:wd\d+\.)?myworkdayjobs\.com$/i,
      navigation: "[data-automation-id=bottom-navigation-next-button], [data-automation-id=pageFooterNextButton]",
      advance: Object.freeze(["save and continue"]),
    }),
  });
  // Nothing below is installed in a frame or a page of no listed system.
  const system = Object.values(TABLE).find((s) => s.host.test(location.hostname));
  if (!system) return;
  const words = (text) => String(text || "").replace(/\s+/g, " ").trim().toLowerCase();
  const visible = (n) => n instanceof Element && n.getClientRects().length > 0 && getComputedStyle(n).visibility !== "hidden";
  // What the person could press: shown, enabled, and not inert or transparent. `onTop` asks, once it is in view, that nothing covers its centre.
  function usable(n) {
    if (!visible(n) || n.disabled || n.getAttribute("aria-disabled") === "true") return false;
    for (let node = n; node; node = node.parentElement) {
      if (node.inert || node.matches(":disabled") || node.getAttribute("aria-disabled") === "true" || getComputedStyle(node).opacity === "0") return false;
    }
    return true;
  }
  function onTop(n) {
    const box = n.getBoundingClientRect();
    const top = document.elementFromPoint(box.x + box.width / 2, box.y + box.height / 2);
    return Boolean(top) && (top === n || n.contains(top));
  }
  const CODE = /\b(captcha|verification code|security code|one.?time|otp)\b/i;
  const TRAP = /honeypot|robot|leave.?blank|do.?not.?fill/i;
  // Controls that send or open an account, by any of their names; a secondary «Add» is no final control and vetoes nothing.
  const FINAL = /\b(submit|send application|apply now|finish|create account|sign in|enviar|postular|aplicar)\b|^apply\b/;
  const SELECTED = "[data-automation-id=selectedItem]";
  const PROMPT = "[data-automation-id=multiSelectContainer]";
  const bridge = () => (globalThis.HunterPuente && typeof globalThis.HunterPuente === "object" ? globalThis.HunterPuente : null);
  const labelOf = (el) => words([...(el.labels || [])].map((l) => l.textContent).join(" ")
    || (el.getAttribute("aria-labelledby") || "").split(/\s+/).map((id) => (document.getElementById(id) || {}).textContent || "").join(" ") || el.getAttribute("aria-label") || el.getAttribute("placeholder"));

  // The questions of the step on screen: the fill reads them, and a press is made only while they are the same.
  const QUESTIONS = "input:not([type=hidden]), select, textarea, button, [role=radio], [role=checkbox], [role=combobox]";
  // Each question is read as the fill reads it (`MiBusquedaForm.questionOf`): a renamed question with the same control is another one.
  const nameOf = (n) => { const form = globalThis.MiBusquedaForm; return form && typeof form.questionOf === "function" ? words(form.questionOf(n)) : labelOf(n); };
  const shape = () => [...document.querySelectorAll(QUESTIONS)].filter((n) => visible(n) && !n.closest("#mi-busqueda-panel")).map((n) => [n, nameOf(n)]);
  // Each control also carries a number of its own, so a redrawn control with the same words is another reading for whoever watches the step.
  const marks = new WeakMap();
  let made = 0;
  const numberOf = (n) => { if (!marks.has(n)) marks.set(n, ++made); return marks.get(n); };
  const questions = () => shape().map(([node, label]) => `${numberOf(node)}:${label}`).join("\n");
  const sameShape = (a, b) => Array.isArray(a) && a.length === b.length && a.every(([node, label], i) => node === b[i][0] && label === b[i][1]);

  // Whether the step reads complete: `MiBusquedaForm.check` (the rules of «Comprobar ahora», which identify the step by the address the
  // server confirmed) says it is an intermediate step with nothing missing or flagged, plus what only Workday's own controls need:
  // prompts answered by a chosen item, its own error boxes, and anything that needs the person (code, captcha). A reading that cannot tell is not ready.
  function ready() {
    const form = globalThis.MiBusquedaForm;
    if (!form || typeof form.check !== "function") return false;
    const read = form.check();
    if (read.state !== "step" || read.missing.length || read.flagged.length) return false;
    if ([...document.querySelectorAll("[data-automation-id=errorMessage], [data-automation-id=errorBanner]")].some((n) => visible(n) && words(n.textContent))) return false;
    for (const el of document.querySelectorAll("input")) {
      const type = (el.type || "").toLowerCase();
      if (["hidden", "submit", "button", "reset", "image"].includes(type) || !visible(el) || el.disabled || TRAP.test(`${el.name} ${el.id} ${el.className}`)) continue;
      if (el.getAttribute("autocomplete") === "one-time-code" || CODE.test(`${el.name} ${el.id} ${labelOf(el)}`)) return false;
      const box = el.closest(PROMPT);
      if (box && !box.querySelector(SELECTED) && (el.value.trim() !== "" || el.required || el.getAttribute("aria-required") === "true")) return false;  // typed search text is no selection
    }
    return true;
  }

  // The step's identity is its one visible title (the only h2, else the only h1); anything else is ambiguous and never advances.
  const titles = (tag) => [...document.querySelectorAll(tag)].filter(visible).map((n) => words(n.textContent)).filter(Boolean);
  const allTitles = () => [...titles("h1"), ...titles("h2"), ...titles("h3")];
  const stepId = () => { const [h2, h1] = [titles("h2"), titles("h1")]; return h2.length === 1 ? h2[0] : h2.length === 0 && h1.length === 1 ? h1[0] : ""; };
  const isReview = () => allTitles().some((h) => /^review\b/.test(h));

  // What assistive technology reads: the element's aria-label, else its content without what is hidden from it and with an image's alternative
  // text. A label another element points to (aria-labelledby) is read even when that element is hidden; a missing one leaves the name unresolved (null).
  function contentName(n, root = false) {
    if (n.nodeType === Node.TEXT_NODE) return n.textContent;
    if (!(n instanceof Element) || (!root && (n.getAttribute("aria-hidden") === "true" || n.hidden))) return "";
    if (n.getAttribute("aria-label")) return n.getAttribute("aria-label");
    if (n instanceof HTMLImageElement) return n.alt;
    if (n instanceof HTMLInputElement) return n.type === "image" ? n.alt : n.value;
    return [...n.childNodes].map((c) => contentName(c)).join(" ");
  }
  function accessible(b) {
    const ids = (b.getAttribute("aria-labelledby") || "").split(/\s+/).filter(Boolean);
    if (ids.length) return ids.map((id) => document.getElementById(id)).every(Boolean) ? words(ids.map((id) => contentName(document.getElementById(id), true)).join(" ")) : null;
    if (b.getAttribute("aria-label")) return words(b.getAttribute("aria-label"));
    return words(contentName(b));
  }
  // The text of the HTML labels a button has (an image label reads by its alternative text); null when a label is there and says nothing, so the name is unresolved.
  const labelled = (b) => {
    const texts = [...(b.labels || [])].map((l) => words(contentName(l, true)));
    return texts.some((t) => !t) ? null : texts.join(" ");
  };
  const shown = (b) => words(b instanceof HTMLInputElement ? (b.type === "image" ? b.alt : b.value) : b.innerText);

  // The one button of this system's navigation whose shown text and accessible name are both an advancing one, a real button that sends
  // nothing by itself. A submit or account control anywhere on the page (the action controls only, never an answer), a Review step, a
  // name Hunter cannot resolve or a second candidate leaves the step to the person. `onTop` is asked by the caller once it is in view.
  function advancing() {
    if (isReview()) return null;
    const actions = [...document.querySelectorAll("button, [role=button], input[type=submit], input[type=button], input[type=image], input[type=reset], a[href]")].filter(visible);
    for (const b of actions) {
      const names = [accessible(b), shown(b), words(b.title), words(b.textContent), labelled(b)];
      if (names[0] === null || names[4] === null || !names[0] || names.some((t) => FINAL.test(t || ""))) return null;
      if (b instanceof HTMLInputElement ? ["submit", "image"].includes(b.type) : b instanceof HTMLButtonElement && b.type === "submit" && b.form) return null;
    }
    const found = [...document.querySelectorAll(system.navigation)].filter((b) => b instanceof HTMLButtonElement && b.type === "button" && usable(b)
      && system.advance.includes(shown(b)) && system.advance.includes(accessible(b)) && (labelled(b) === "" || system.advance.includes(labelled(b))));
    return found.length === 1 ? found[0] : null;
  }

  let halted = false;
  let reviewed = false;
  let leaving = null;  // set while a pressed step has not yet been seen to leave: no other step is pressed before it settles
  const pressed = new Set();
  const stop = (line) => { halted = true; if (bridge() && line) bridge().note(line); };
  // The journey ends the moment Review is seen, even if an editable step opens again after it: sending and editing from there are the person's.
  if (isReview()) { halted = true; reviewed = true; }  // a request that already shows Review when it opens
  new MutationObserver(() => { if (isReview()) { halted = true; reviewed = true; } })
    .observe(document.documentElement, { childList: true, subtree: true, characterData: true, attributes: true, attributeFilter: ["hidden", "style", "class", "aria-hidden"] });

  // Called after a step's fill with what that fill knew: the step's id, the page and the vacancy's step address the server confirmed, the
  // questions it read (`read`, from `shape()`), and a function giving the step's pending questions now. Returns "pressed", "stopped" or
  // "waiting" (the step is the person's to finish, or the next fill of a changed step decides). A page scrolled out of view is brought into it.
  async function attempt(call, release) {
    const { vacancy, page, id, read, pending, live } = call;
    if (halted) return "stopped";
    if (isReview()) { halted = true; reviewed = true; return "stopped"; }
    if (leaving && !(await leaving)) return "stopped";
    if (halted) return "stopped";
    if (typeof live === "function" && !live()) return "waiting";  // a newer fill began: this reading is over and takes no time from the next
    if (!id || stepId() !== id || !vacancy || typeof vacancy.page !== "string" || page !== location.href || !sameShape(read, shape())) return "waiting";
    // The bridge counts the person's touches by step, and what happened between two titles goes to the step that opens next: one made before this step's fill, or under a title that was still changing, counts too.
    const untouched = () => Boolean(bridge()) && bridge().touches(id) === 0;
    const current = () => !halted && !isReview() && (typeof live !== "function" || live()) && stepId() === id && location.href === page && !pressed.has(id) && untouched() && sameShape(read, shape());
    const candidate = () => (current() && typeof pending === "function" && pending() === 0 && ready() ? advancing() : null);
    try {
      await sleep(400);  // the page settles; anything the person does meanwhile is seen below
      // The fill keeps its guard for a moment after its last write, and the shared reading says «filling» until it is released.
      for (let tries = 0; tries < 12 && current() && globalThis.MiBusquedaForm.check().state === "filling"; tries += 1) await sleep(250);
      if (!untouched()) return "stopped";
      if (!candidate()) return "waiting";
      candidate().scrollIntoView({ block: "center" });
      await sleep(150);
      // Nothing between this read and the click awaits.
      const button = candidate();
      if (!button || !onTop(button)) return "waiting";
      pressed.add(id);
      let leave;
      leaving = new Promise((done) => { leave = done; });
      button.click();
      release();
      // Only a clear move to another step counts: a new title while the old one is gone from every heading, and still so a moment later.
      // A loading screen (no title), a subtitle added to this step or a return to it is no advance.
      const moved = () => { const now = stepId(); return now !== "" && now !== id && !allTitles().includes(id); };
      for (let tries = 0; tries < 20; tries += 1) {
        await sleep(300);
        if (moved()) { await sleep(400); if (moved()) { leave(true); leaving = null; return "pressed"; } }
      }
      stop("Hunter pulsó «Save and Continue» y la página no cambió: sigue tú en este paso.");
      leave(false);
      return "stopped";
    } finally {
      release();
    }
  }

  // One call at a time, each in the order the fills came: a call waits for the previous one to let go (after its click, or when it gives up)
  // and a reading that is no longer the newest leaves at once, so the newest fill is always heard. A click already made is never repeated (`pressed`).
  let gate = Promise.resolve();
  async function step(call = {}) {
    const before = gate;
    let open;
    gate = new Promise((done) => { open = done; });
    let held = true;
    const release = () => { if (held) { held = false; open(); } };
    try {
      await before;
      return await attempt(call, release);
    } finally {
      release();
    }
  }

  globalThis.HunterAvanzar = Object.freeze({ step, id: stepId, questions, has: (id) => Boolean(id) && allTitles().includes(id), shape, reviewed: () => reviewed });
})();
