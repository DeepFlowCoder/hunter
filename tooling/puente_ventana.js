// puente_ventana.js: the form window's side of the fill. It runs in the window's own content world, after form.js, and asks
// Hunter's window program (never the page, never the network) for what the plan allows; form.js fills, marks and lists
// what is left for you. It fills once per page load and never presses Enviar or anything outside a labelled question.
// More messages go to Hunter, none of them with a value except `enviar`'s reading, which only a live permission for this role
// asks for: `enviar` (is it allowed to press now; the press itself is enviar_ventana.js, which this file never runs),
// `medida` (how many fields Hunter filled the person corrected before their own click on the send button) and `resultado`
// (a page shown after a click says the application arrived).
(() => {
  "use strict";
  const form = globalThis.MiBusquedaForm;
  const native = globalThis.webkit && globalThis.webkit.messageHandlers && globalThis.webkit.messageHandlers.hunter;
  if (!form || !native || globalThis.HunterPuente) return;
  globalThis.HunterPuente = true;
  const sleep = (ms) => new Promise((done) => setTimeout(done, ms));

  // The person touched the page: any trusted key, pointer or edit. Hunter's own writes are never trusted events.
  let touched = false;
  for (const type of ["keydown", "pointerdown", "input", "change"]) {
    window.addEventListener(type, (event) => { if (event.isTrusted) touched = true; }, true);
  }
  let lastPanel = null;
  const show = (summary) => { lastPanel = summary; form.panel(summary); };
  const wire = (list) => (list || []).map(({ label, type, value }) => ({ label, type, value }));

  // What Hunter wrote, kept in memory only so a later difference can be counted: the controls of the application form whose
  // value the fill changed, and how many already held a value the page put there (a preselected answer is not Hunter's).
  const kept = new Map();
  let prefilled = 0;
  const valuesNow = () => new Map((form.snapshot() || []).map((e) => [e.el, e.value]));
  function baseline(before, after) {
    prefilled = (before || []).filter((e) => e.value !== "").length;
    const was = new Map((before || []).map((e) => [e.el, e.value]));
    for (const e of after || []) if (e.value !== "" && was.get(e.el) !== e.value) kept.set(e.el, e.value);
  }
  // Fields Hunter filled that now differ (changed, emptied or replaced by the page): counts against «sin corregir».
  function drift() {
    const now = valuesNow();
    return [...kept].filter(([el, value]) => !el.isConnected || now.get(el) !== value).length;
  }
  globalThis.HunterPuente = Object.freeze({
    touched: () => touched,
    snapshot: () => wire(form.snapshot()),
    result: (text) => show({ ...(lastPanel || {}), check: undefined, sending: false, notice: undefined, after: text }),
  });

  // The person's own click on the page's one send button, read by form.js: a script's click is not a trusted one. It is
  // only noted here; it counts once a page of a later load says the application arrived.
  window.addEventListener("click", (event) => {
    if (!event.isTrusted || window !== window.top || !kept.size) return;
    let button = null;
    try { button = form.finalButton(); } catch { return; }
    if (!button || !(button === event.target || button.contains(event.target))) return;
    native.postMessage({ type: "medida", changed: drift() }).catch(() => null);
  }, true);

  // Ask whether this role's permission lets Hunter send. No permission is silence, and then the page is not read at all:
  // the question repeats while the pass lasts, so a permission given after the window opened is found.
  async function trySend() {
    if (window !== window.top) return;
    for (let i = 0; i < 180; i++) {
      const first = await native.postMessage({ type: "enviar" }).catch(() => null);
      if (first && first.need === "reading") break;
      if (i === 179) return;
      await sleep(10000);
    }
    for (let i = 0; i < 20 && form.inspect().state === "filling"; i++) await sleep(800);
    const reading = form.inspect();
    const answer = await native.postMessage({ type: "enviar", reading: {
      state: reading.state, reason: reading.reason, touched, forbids: form.forbids(), drift: drift(), prefilled,
      fields: form.describe(), sent: globalThis.HunterPuente.snapshot() } }).catch(() => null);
    if (!answer || answer.quiet || !lastPanel) return;
    if (answer.ok) show({ ...lastPanel, check: undefined, sending: true });
    else show({ ...lastPanel, notice: `Hunter no envió: ${answer.reason || "no pude comprobarlo"} Queda lista para tu clic.` });
  }

  // A page loaded after a click: tell Hunter when it says the application arrived (which also settles a send of the
  // person's own). Silent otherwise.
  if (window === window.top) {
    window.addEventListener("load", () => setTimeout(() => {
      if (form.received()) native.postMessage({ type: "resultado", confirmed: true }).catch(() => null);
    }, 1500));
  }

  async function fill(onlyEmpty = false) {
    const page = location.href;
    const answer = await native.postMessage({ type: "fill", fields: form.describe() });
    if (!answer || answer.quiet) return { ok: false, quiet: true };
    if (!answer.ok) {
      form.panel({ error: answer.error || "Hunter no respondió." });
      return { ok: false };
    }
    const before = window === window.top ? form.snapshot() : null;
    const results = await form.apply(answer.fields, { resume: answer.file, note: answer.note_file },
      { onlyEmpty, track: window === window.top, vacancy: answer.vacancy, page });
    const filled = results.filter((r) => r.action !== "leave" && r.done);
    const left = results.filter((r) => r.action === "leave" || !r.done)
      .map((r) => (r.action === "leave" ? r : { ...r, note: "No pude llenarlo: hazlo tú." }));
    results.forEach((r) => form.mark(r.id, r.action !== "leave" && r.done));
    if (window === window.top && !kept.size) baseline(before, form.snapshot());
    const sent = (which) => filled.some((r) => r.action === "file" && r.which === which);
    show({ company: answer.company, title: answer.title, filled, left,
           upload: sent("resume") ? answer.file : null, noteUpload: sent("note") ? answer.note_file : null,
           warnings: answer.warnings || [], check: window === window.top ? form.inspect : undefined });
    return { ok: true };
  }

  // A page asking for a password is a sign-in or an account page: the pass waits for the form behind it.
  const ready = () => form.hasForm() && !document.querySelector("input[type=password]");
  let started = false;
  function start() {
    if (started || !ready()) return false;
    started = true;
    fill().then((result) => {
      if (result.ok && /(^|\.)myworkdayjobs\.com$/.test(location.hostname)) form.watchSteps(() => fill(true).catch(() => null));
      if (result.ok) trySend().catch(() => null);
    }, () => null);
    return true;
  }
  if (!start()) {
    // Watch for as long as the pass lasts (30 minutes, server side). Throttled, not debounced: a page that never stops
    // changing (a carousel, a counter) would keep a debounce from ever checking.
    let timer = null;
    const observer = new MutationObserver(() => {
      if (timer) return;
      timer = setTimeout(() => { timer = null; if (start()) observer.disconnect(); }, 600);
    });
    observer.observe(document.documentElement, { childList: true, subtree: true, attributes: true });
    setTimeout(() => observer.disconnect(), 30 * 60 * 1000);
  }
})();
