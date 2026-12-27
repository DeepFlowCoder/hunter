// puente_ventana.js: the form window's side of the fill. It runs in the window's own content world, after form.js, and asks
// Hunter's window program (never the page, never the network) for what the plan allows; form.js fills, marks and lists
// what is left for you. It fills once per page load and never presses Enviar or anything outside a labelled question.
// More messages go to Hunter. Values leave only in `enviar`'s reading (asked for only by a live permission for this role): `enviar` (is it allowed to press now; the press itself is enviar_ventana.js, which this file never runs),
// `medida` (how many fields Hunter filled the person corrected before their own click on the send button) and `resultado`
// (a page shown after a click says the application arrived: a sample only, never credited).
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
  // Once a click is on record the panel keeps saying so: a later redraw (another fill pass of a stepped form) never turns it back into an invitation.
  let unknownText = null;
  const show = (summary) => {
    const kept = unknownText ? { ...summary, check: undefined, sending: false, notice: undefined, after: unknownText } : summary;
    lastPanel = kept;
    form.panel(kept);
  };
  const wire = (list) => (list || []).map(({ label, name, type, value }) => ({ label, name, type, value }));

  // What Hunter wrote is kept by form.js control by control (`verify`): anything else in the application form, such as a
  // preselected answer or a custom control, makes the form not verifiable and the click stays the person's.
  globalThis.HunterPuente = Object.freeze({
    touched: () => touched,
    snapshot: () => wire(form.snapshot()),
    resume: () => trySend().catch(() => null),
    result: (text) => {
      if (/No lo repitas/.test(text)) unknownText = text;
      show({ ...(lastPanel || {}), check: undefined, sending: false, notice: undefined, after: text });
    },
  });

  // The person's own click on the page's one send button, read by form.js: a script's click is not a trusted one. The click is
  // noted at once as an uncertain send (no later page credits it, it only keeps the role from being sent again), and the
  // window says so. Nothing of the form's content is kept for it: a probe in the real window found that the page-side
  // observation of a submission does not identify the final answers or the CV that leave, so no receipt is offered.
  let clickedHere = false; // this window saw the person press the send button: a lost answer never turns back into «tu clic»
  window.addEventListener("click", (event) => {
    if (!event.isTrusted || window !== window.top || !form.decidedCount()) return;
    let button = null;
    try { button = form.finalButton(); } catch { return; }
    if (!button || !(button === event.target || button.contains(event.target))) return;
    clickedHere = true;
    const click = `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
    const reading = form.verify();
    // `changed` also counts moved answers: a question the page changed is no correction of the person, so it makes the measure incomplete instead.
    native.postMessage({ type: "medida", changed: reading.changed - reading.moved, complete: reading.unexplained === 0 && reading.moved === 0, click }).catch(() => null);
    globalThis.HunterPuente.result("Resultado desconocido: pulsaste Enviar y no puedo asegurar que llegara. No lo repitas: revisa la página de la empresa.");
  }, true);

  // Ask whether this role's permission lets Hunter send. No permission is silence, and then the page is not read at all.
  // There is no timer: a permission given after the window opened is found when the person brings this window forward
  // again (the window program calls `resume`), and one ask is never answered twice at once.
  let wasFilled = false, asking = false;
  // The first ask of a load starts with the fill, and the fill draws nothing before it is answered: a click already on record
  // is heard before any panel can invite another one. The server only knows a permit once the fill has taken this load's pass,
  // so this early answer is never a permit's answer: `trySend` reuses it only when the fill did not succeed, and asks again after it.
  let firstAsk = null, firstTaken = false;
  const knownClick = async () => {
    const early = firstAsk && await firstAsk;
    if (early?.uncertain === true && early.reason) unknownText = early.reason;
  };
  function stopped(answer) {
    if (answer && answer.quiet) return;
    if (answer?.uncertain === true && answer.reason) {
      globalThis.HunterPuente.result(answer.reason);  // a click already on record: never invite another
    } else if (answer?.refused === true && answer.reason && !clickedHere) {
      show({ ...lastPanel, notice: `Hunter no envió: ${answer.reason} Queda lista para tu clic.` });
    } else {
      const detail = answer && answer.error ? `${answer.error} ` : "";
      globalThis.HunterPuente.result(detail + "No pude saber si el envío llegó. No lo repitas: revisa la página de la empresa.");
    }
  }
  async function trySend() {
    if (window !== window.top || asking) return;
    asking = true;
    try {
      const first = await (firstAsk && !firstTaken && !wasFilled ? (firstTaken = true, firstAsk) : native.postMessage({ type: "enviar" }).catch(() => null));
      if (first?.uncertain === true && first.reason) { stopped(first); return; } // a click already on record: «No lo repitas», on any load
      if (clickedHere && first?.need !== "reading" && !first?.quiet) { stopped(first); return; } // the click was seen and the answer was lost or failed in transport: still «No lo repitas»
      if (first?.quiet || !wasFilled) return;
      if (first?.need !== "reading") {
        // This first ask carries no reading and can never hand out the press: when it fails, nothing was sent and the click is the person's.
        if (first?.refused === true && first.reason) stopped(first);
        else show({ ...lastPanel, notice: `${first && first.error ? `${first.error} ` : ""}Hunter no pudo comprobar tu permiso, así que no envió nada. Queda lista para tu clic.` });
        return;
      }
      for (let i = 0; i < 20 && form.inspect().state === "filling"; i++) await sleep(800);
      const reading = form.inspect();
      await form.hashFiles().catch(() => null);
      const { changed, unexplained } = form.verify();
      const answer = await native.postMessage({ type: "enviar", reading: {
        state: reading.state, reason: reading.reason, touched, forbids: form.forbids(), drift: changed, prefilled: unexplained,
        fields: form.describe(), sent: globalThis.HunterPuente.snapshot() } }).catch(() => null);
      if (!answer?.quiet && answer?.ok === true) show({ ...lastPanel, check: undefined, notice: undefined, after: undefined, sending: true });
      else stopped(answer);
    } finally {
      asking = false;
    }
  }

  // A page loaded after a click: tell Hunter when it says the application arrived (which also settles a send of the
  // person's own). Silent otherwise.
  if (window === window.top) {
    window.addEventListener("load", () => setTimeout(() => {
      if (!started) trySend().catch(() => null); // one ask per load, with or without a form: a click already on record is answered here too
      if (!form.received()) return;
      // The answer says whether Hunter can tie this page to a click: it never can for a click of the person's, so it shows the result as unknown.
      native.postMessage({ type: "resultado", confirmed: true }).then((answer) => {
        if (answer && answer.outcome === "desconocida") globalThis.HunterPuente.result("Resultado desconocido: esta página dice que llegó, pero no puedo asegurar que sea de tu clic. No lo repitas: revisa la página de la empresa.");
      }).catch(() => null);
    }, 1500));
  }

  async function fill(onlyEmpty = false) {
    const page = location.href;
    const answer = await native.postMessage({ type: "fill", fields: form.describe() });
    if (!answer || answer.quiet) return { ok: false, quiet: true };
    await knownClick();
    if (!answer.ok) {
      // A click on record is what the panel keeps saying: a failed pass (a later step of a stepped form included) never replaces it with its error.
      if (unknownText) show({});
      else form.panel({ error: answer.error || "Hunter no respondió." });
      return { ok: false };
    }
    const results = await form.apply(answer.fields, { resume: answer.file, note: answer.note_file },
      { onlyEmpty, track: window === window.top, vacancy: answer.vacancy, page });
    const filled = results.filter((r) => r.action !== "leave" && r.done);
    const left = results.filter((r) => r.action === "leave" || !r.done)
      .map((r) => (r.action === "leave" ? r : { ...r, note: "No pude llenarlo: hazlo tú." }));
    results.forEach((r) => form.mark(r.id, r.action !== "leave" && r.done));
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
    firstAsk = native.postMessage({ type: "enviar" }).catch(() => null);
    // The state ask never depends on the fill: when the fill is quiet, refused or fails, a click already on record is still answered.
    fill().then((result) => {
      if (!result.ok) trySend().catch(() => null);
      if (result.ok && /(^|\.)myworkdayjobs\.com$/.test(location.hostname)) form.watchSteps(() => fill(true).catch(() => null));
      if (result.ok) { wasFilled = true; trySend().catch(() => null); }
    }, () => { trySend().catch(() => null); });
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
