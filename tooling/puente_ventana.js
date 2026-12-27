// puente_ventana.js: the form window's side of the fill. It runs in the window's own content world, after form.js, and asks
// Hunter's window program (never the page, never the network) for what the plan allows; form.js fills, marks and lists
// what is left for you. It fills once per page load and never presses Enviar or anything outside a labelled question.
// More messages go to Hunter. Values leave only in `enviar`'s reading (asked for only by a live permission for this role)
// and in `medida`'s receipt of the person's own transmission (answers by name and the attachment's digest, never a hidden value): `enviar` (is it allowed to press now; the press itself is enviar_ventana.js, which this file never runs),
// `medida` (how many fields Hunter filled the person corrected before their own click on the send button) and `resultado`
// (a page shown after a click says the application arrived: a sample only, never credited). The receipt of a click rests on a
// finished, uncancelled `submit` and the later `formdata` of that click: a local observation of the request being built, not
// proof of what was sent or delivered.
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
  // window says so. A receipt of what the form held is kept only for the submission of that very click: the browser built
  // it right after a `submit` event nobody cancelled (building data to validate it, or a cancelled submit, never counts),
  // the entries it holds for the receipt's names equal the answers read now, and any other entry is a technical field of
  // the form. Hidden values are never read. It is a record of what was about to leave, never a delivery.
  let endWatch = null;
  let clickedHere = false; // this window saw the person press the send button: a lost answer never turns back into «tu clic»
  window.addEventListener("click", (event) => {
    if (!event.isTrusted || window !== window.top || !form.decidedCount()) return;
    let button = null;
    try { button = form.finalButton(); } catch { return; }
    if (!button || !(button === event.target || button.contains(event.target))) return;
    clickedHere = true;
    if (endWatch) endWatch(); // an earlier click's observers never deliver this click's submission
    const click = `${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 10)}`;
    const reading = form.verify();
    // `changed` also counts moved answers: a question the page changed is no correction of the person, so it makes the measure incomplete instead.
    native.postMessage({ type: "medida", changed: reading.changed - reading.moved, complete: reading.unexplained === 0 && reading.moved === 0, click }).catch(() => null);
    globalThis.HunterPuente.result("Resultado desconocido: pulsaste Enviar y no puedo asegurar que llegara. No lo repitas: revisa la página de la empresa.");
    const owner = button.form;
    let submitted = null;
    const onSubmit = (e) => { if (e.target === owner) submitted = e; };
    const onData = (data) => {
      if (data.target !== owner || !submitted || submitted.eventPhase !== 0 || submitted.defaultPrevented) return;
      endWatch();
      const now = form.verify(), sent = globalThis.HunterPuente.snapshot();
      if (now.unexplained !== 0 || now.moved !== 0 || !sent.length || sent.some((e) => e.type === "file" && /\|\?$/.test(e.value))) return;
      if (!travels(data.formData, sent)) return;
      native.postMessage({ type: "medida", changed: now.changed, click, sent }).catch(() => null);
    };
    const timer = setTimeout(() => endWatch && endWatch(), 15000);
    endWatch = () => {
      window.removeEventListener("submit", onSubmit, true);
      window.removeEventListener("formdata", onData, false);
      clearTimeout(timer);
      endWatch = null;
    };
    window.addEventListener("submit", onSubmit, true);
    window.addEventListener("formdata", onData, false); // after the form's own listeners: what they changed is what travels
  }, true);

  // What the browser holds to send equals the receipt: per name the same values in order (a file by name and size), and
  // no other name unless it is a technical field. Only the receipt's names are read, so no hidden value is.
  function travels(data, sent) {
    const text = (v) => (v instanceof File ? (v.name === "" && v.size === 0 ? "" : `${v.name}|${v.size}|${form.digestOf(v) || "?"}`) : String(v).replace(/\r\n/g, "\n"));
    const names = new Set(sent.map((e) => e.name));
    for (const name of new Set(data.keys())) if (!names.has(name) && !form.technical(name)) return false;
    // One ordered list against the other: the names in order (keys() exposes no value), then each name's values in order.
    // Only the receipt's names are ever read through getAll, so no technical value reaches this code.
    const order = [...data.keys()].filter((name) => names.has(name));
    if (order.length !== sent.length || !sent.every((e, i) => e.name === order[i])) return false;
    return [...names].every((name) => {
      const mine = sent.filter((e) => e.name === name).map((e) => (e.type === "file" ? e.value : e.value.replace(/\r\n/g, "\n")));
      const theirs = data.getAll(name).map(text);
      return mine.length === theirs.length && mine.every((v, i) => v === theirs[i]);
    });
  }

  // Ask whether this role's permission lets Hunter send. No permission is silence, and then the page is not read at all.
  // There is no timer: a permission given after the window opened is found when the person brings this window forward
  // again (the window program calls `resume`), and one ask is never answered twice at once.
  let wasFilled = false, asking = false;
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
      const first = await native.postMessage({ type: "enviar" }).catch(() => null);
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
    if (!answer.ok) {
      form.panel({ error: answer.error || "Hunter no respondió." });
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
    // The state ask never depends on the fill: when the fill is quiet, refused or fails, a click already on record is still answered.
    fill().then((result) => {
      if (!result.ok) trySend().catch(() => null);
      if (result.ok && /(^|\.)myworkdayjobs\.com$/.test(location.hostname)) form.watchSteps(() => fill(true).catch(() => null));
      if (result.ok) { wasFilled = true; form.hashFiles().catch(() => null); trySend().catch(() => null); }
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
