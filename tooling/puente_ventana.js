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

  // The person touched the page: any trusted key, pointer or edit. Hunter's own writes are never trusted events, except the
  // CV the window's picker hands to the field, whose input and change events are trusted (`ownDelivery`).
  let touched = false;
  for (const type of ["keydown", "pointerdown", "input", "change"]) {
    window.addEventListener(type, (event) => { if (event.isTrusted && !ownDelivery(event)) touched = true; }, true);
  }
  // A count of the person's own key, pointer, click or edit outside Hunter's panel, for avanzar_ventana.js: it stops the step it began in.
  // Counted only in the top frame of a Workday tenant's page, the one place that script can press.
  // Touches are kept by the step they happened in: the step whose title is on screen (`own`) and what happened while no single title was
  // (`between`: a loading screen, the moment after a step left), which belongs to whichever step opens next. What the person did before
  // the first titled step (a sign-in, say) belongs to none.
  let countedFor = null;
  let own = 0;
  let between = 0;
  const stillThere = () => countedFor !== null && Boolean(globalThis.HunterAvanzar) && globalThis.HunterAvanzar.has(countedFor);
  if (window === window.top && /(^|\.)myworkdayjobs\.com$/.test(location.hostname)) {
    for (const type of ["keydown", "pointerdown", "click", "input", "change"]) {
      window.addEventListener(type, (event) => {
        if (!event.isTrusted || ownDelivery(event) || event.composedPath().some((node) => node && node.id === "mi-busqueda-panel")) return;
        const now = globalThis.HunterAvanzar ? globalThis.HunterAvanzar.id() : "";
        if (countedFor === null && now) countedFor = now;
        if (now && (now === countedFor || stillThere())) own += 1;  // a subtitle under the step's own title is the same step
        else between += 1;
      }, true);
    }
  }
  let lastPanel = null;
  let stopLine = null;  // the line Hunter left when it gave a step back: a redraw of that same step keeps it
  // Once a click is on record the panel keeps saying so: a later redraw (another fill pass of a stepped form) never turns it back into an invitation.
  let unknownText = null;
  // What the panel says about sending (a notice, the line after a click, the sending state) outlives a redraw by a later fill step or the
  // form agent's turn, which pass the view without them; an explicit `undefined` clears it.
  const SAYS = ["notice", "after", "sending"];
  const show = (summary) => {
    const view = { ...summary };
    for (const key of SAYS) if (!(key in view) && lastPanel && key in lastPanel) view[key] = lastPanel[key];
    const kept = unknownText ? { ...view, check: undefined, sending: false, notice: undefined, after: unknownText } : view;
    lastPanel = kept;
    if (kept.left) draw(kept);
    else form.panel(kept);
  };
  const wire = (list) => (list || []).map(({ label, name, type, value }) => ({ label, name, type, value }));

  // What Hunter wrote is kept by form.js control by control (`verify`): anything else in the application form, such as a
  // preselected answer or a custom control, makes the form not verifiable and the click stays the person's.
  globalThis.HunterPuente = Object.freeze({
    touched: () => touched,
    touches: (id) => {
      // A title added under the step's own (a subtitle) is the same step: the person's touches stay with it until its own title is gone.
      const same = stillThere();
      if (id && id !== countedFor && !same) { own = countedFor === null ? 0 : between; between = 0; countedFor = id; }
      return own + (id === countedFor || same ? between : 0);
    },
    snapshot: () => wire(form.sentSnapshot()),
    resume: () => trySend().catch(() => null),
    note: (text) => { stopLine = { id: globalThis.HunterAvanzar ? globalThis.HunterAvanzar.id() : "", text }; show({ ...(lastPanel || {}), notice: text }); },  // one line; the panel keeps «Comprobar ahora»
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
        if (answer && answer.outcome === "desconocida") globalThis.HunterPuente.result(`Resultado desconocido: esta página dice que llegó, pero no puedo asegurar que sea de ${answer.by === "hunter" ? "este envío" : "tu clic"}. No lo repitas: revisa la página de la empresa.`);
      }).catch(() => null);
    }, 1500));
  }

  // The field each pending hand-off is for, by a mark only this world knows. The window calls HunterEntrega with it as a
  // user gesture, so WebKit asks for the field's files and the window answers with its copy of Hunter's PDF: the field then
  // holds a file with a path, whose name WebKit shows beside it (for a file a script makes, older WebKit shows its own).
  const handing = new Map();
  let marks = 0;
  globalThis.HunterEntrega = (mark) => {
    const { input, gone } = handing.get(mark) || {};
    handing.delete(mark);
    if (!(input instanceof HTMLInputElement) || !input.isConnected || gone()) return false;  // Review ended the journey: nothing more is handed over
    // A challenge or sign-in step that appeared after the CV was requested: the picker never opens, so the window never copies the file.
    if (!ordinary()) return false;
    // The person chose a file before the window's call arrived: the picker must not open over their choice.
    if (receiving.has(input) && receiving.get(input).cancelled) return false;
    const state = receiving.get(input);
    // A file already there is not Hunter's (it would have come through this picker): the page's own is kept, never replaced.
    if (state && input.files.length > 0) { state.occupied = true; return false; }
    if (state) state.started = true;
    try {
      input.showPicker();
      return true;
    } catch {
      // No picker is open for Hunter's file, so a same-name file chosen from here on is the person's, not its delivery.
      if (state) state.started = false;
      return false;
    }
  };

  // Fields WebKit is filling with a file the bridge handed over: once HunterEntrega has opened the picker (started), the trusted input event
  // that follows is the bridge's own; any earlier one, even of a same-name file, is the person's.
  // manual: the person chose or dropped a file there meanwhile, so that choice is theirs and is never rewritten.
  const receiving = new Map();
  // The file fields whose hand-off ended pending (the person's own picker was open, a drop was refused, or a file of unknown
  // origin is there) that the person later filled with a file of their own: told to the panel, which would otherwise keep asking
  // for it. Watched from the moment a field is left pending, because the page may consume the file before the summary exists.
  let picked = new Set();
  // The file fields of the current step whose hand-off ended pending because a file neither the person nor Hunter put there
  // appeared in them (the page's own, or one it restored): their row says so instead of asking the person to fill an empty field.
  let foreign = new Set();
  let watching = new AbortController();
  // What the panel last drew for the current step, before the late choices are applied to it.
  let base = null;
  // Why the current step's turn stopped when the person did not act (null: they did).
  let stopWhy = null;

  function ownDelivery(event) {
    const state = receiving.get(event.target);
    const input = event.target;
    return (event.type === "input" || event.type === "change") && !!state && state.started && !state.cancelled && input.files.length === 1 && input.files[0].name.normalize() === state.name;
  }

  // -> true when the field took the PDF the window handed it, "manual" when the person put a file there instead, false
  // when the hand-off failed on its own (form.js then makes the file itself).
  async function handOff(input, file, which, noted) {
    if (endedAtReview()) return "held";  // Review ended the journey: the field stays as it is, and form.js writes nothing over it
    if (!ordinary()) return "held";  // a challenge or a sign-in step is showing: no delivery, the window's or form.js's own
    const mark = String(++marks);
    let took = false;
    let unsure = false;  // a file is in the field that neither the person (a trusted input) nor Hunter's own picker put there
    const at = step;
    const where = location.href;
    const asks = form.questionOf(input);
    const gone = () => endedAtReview() || step !== at || location.href !== where || form.questionOf(input) !== asks;  // the fill that asked is no longer the newest, Review or another page came, or the field asks another question
    if (gone()) return "held";
    const state = { name: file.name.normalize(), manual: false, cancelled: false, started: false };
    // Read at WebKit's own input and change events, in the capture phase on the window, before any handler of the page, which may
    // upload the file and empty the field. Only a file that arrives while the window's own picker is open can be Hunter's: the same name alone proves nothing.
    const saw = (event) => {
      if (event.target !== input || input.files.length === 0) return;
      const own = state.started && !state.cancelled && input.files.length === 1 && input.files[0].name.normalize() === state.name;
      // A file that did not come through the picker Hunter opened (the page restored it, or it arrived before the picker) is of unknown origin.
      if (own && event.isTrusted) { took = true; noted(input.files[0]); } else unsure = true;
    };
    let confirmed = false;  // the window said it answered the picker with its copy
    let choosing = false;   // the window said the person's own picker was open when Hunter asked

    // A file in the field that the window did not confirm is the person's, never Hunter's.
    // A file the page announced itself is attributed to nobody: it stays, and stays pending.
    const outcome = () => {
      if (state.occupied) unsure = true;
      if (!took && input.files.length > 0) unsure = true;  // a file is in the field that nothing here put there
      let result = state.manual ? "manual" : state.cancelled ? "held" : took ? (confirmed ? true : "manual") : choosing || unsure ? "held" : false;
      if (result === false && gone()) result = "held";  // the journey moved on: form.js never writes its own copy
      // A failed delivery is never followed by form.js making the file itself while a challenge shows.
      if (result === false && !ordinary()) result = "held";
      // Anything but Hunter's own delivery or a plain failure means the person (or the page) is at the field: the turn of the step that
      // asked ends there, never that of a later step this slow answer outlived.
      if (result !== true && result !== false && step === at) {
        if (result === "held" && unsure && !choosing && !state.cancelled) {
          stopWhy = "Un archivo apareció en un campo sin que lo eligieras: el agente se detuvo y no escribió nada.";
          foreign.add(input);
        }
        epoch += 1;
        stopWaiting();
      }
      if (result === "held") {
        // On the window in the capture phase, so the choice is read before any handler of the site that uploads the file and empties the field.
        window.addEventListener("input", (event) => {
          if (event.target !== input || !event.isTrusted || input.files.length === 0 || step !== at) return;
          picked.add(input);
          // Also with the panel closed: the field's pending outline goes either way.
          if (base) form.update(project(base));
        }, { capture: true, signal: watching.signal });
      }
      return result;
    };
    window.addEventListener("input", saw, true);
    window.addEventListener("change", saw, true);
    handing.set(mark, { input, gone });
    receiving.set(input, state);
    try {
      const answer = await native.postMessage({ type: "attach", which, token: mark });
      confirmed = !!answer && answer.handed === true;
      choosing = !!answer && answer.choosing === true;
      if (endedAtReview()) return "held";
      if (!state.cancelled && (!answer || answer.handed !== true)) return outcome();
      for (let i = 0; i < 20 && !took && !unsure && !state.cancelled; i += 1) await new Promise((done) => setTimeout(done, 100));
      // A drop the page refuses leaves the field empty: it is neither Hunter's file nor a chosen one, so it stays pending.
      for (let i = 0; i < 5 && state.cancelled && !state.manual; i += 1) await new Promise((done) => setTimeout(done, 100));
      return outcome();
    } catch {
      return outcome();
    } finally {
      handing.delete(mark);
      receiving.delete(input);
      window.removeEventListener("input", saw, true);
      window.removeEventListener("change", saw, true);
    }
  }

  // A page that changes under the agent (another fill describes the controls again) ends its turn: its references would
  // point at other controls.
  let epoch = 0;
  // The step whose turn is waiting for the model, if any (0 for none): a person's touch, or the page replacing that step
  // inside the document, tells the server to stop it before it sends another request.
  let waiting = 0;
  function stopWaiting() {
    if (waiting) { waiting = 0; Promise.resolve(native.postMessage({ type: "agent", stop: true })).catch(() => null); }
  }
  // Only fill() starts a step: an agent answer for an earlier step never redraws the panel of the current one.
  let step = 0;
  // The person's own click, key, typing or dropped file outside the panel takes the page back at once: a turn still waiting for the model
  // is dropped, so a late answer never writes under their hands.
  for (const type of ["pointerdown", "keydown", "input", "drop"]) {
    document.addEventListener(type, (event) => {
      // Taking the page back stops the agent anywhere. A gesture on the field waiting for Hunter's PDF cancels that hand-off (no picker,
      // no fallback copy), but the file counts as the person's only once the field itself reports holding one.
      const state = receiving.get(event.target);
      if (event.isTrusted && state && !ownDelivery(event)) {
        if (type === "drop" || type === "input") state.cancelled = true;
        if (type === "input" && event.target.files.length > 0) state.manual = true;
      }
      if (event.isTrusted && !ownDelivery(event) && !event.composedPath().some((node) => node && node.id === "mi-busqueda-panel")) {
        epoch += 1;
        stopWhy = null;
        stopWaiting();
      }
    }, true);
  }

  let confirmedAt = "";  // the address of the last fill the server confirmed as the chosen application's step
  // Review ends the confirmed request's journey for good: a later answer, or a later fill that the door no longer identifies, never reopens it.
  let ended = false;
  const endedAtReview = () => {
    if (!ended && confirmedAt && globalThis.HunterAvanzar && globalThis.HunterAvanzar.reviewed()) ended = true;
    return ended;
  };
  // `only`: a Review that shows a summary and no field is read for whose page it is, without filling, spending the pass or leaving a receipt.
  async function fill(onlyEmpty = false, only = false) {
    const page = location.href;
    const stepAt = globalThis.HunterAvanzar ? globalThis.HunterAvanzar.id() : "";  // the step on screen when this fill began
    if (stepAt && countedFor === null) countedFor = stepAt;  // a step seen titled owns what follows under a blank title
    epoch += 1;
    step += 1;
    stopWaiting();
    const asked = epoch;
    const mine = step;
    watching.abort();
    watching = new AbortController();
    picked = new Set();
    foreign = new Set();
    base = null;
    stopWhy = null;
    const described = only ? [] : form.describe({ windowOnly: true, reword: Boolean(confirmedAt) && confirmedAt === page });
    const read = globalThis.HunterAvanzar ? globalThis.HunterAvanzar.shape() : null;  // the questions this fill reads: a press waits if they change
    const readKey = globalThis.HunterAvanzar ? globalThis.HunterAvanzar.questions() : null;
    const at = form.reading();
    const answer = await Promise.resolve(native.postMessage({ type: "fill", fields: described, ...(only ? { only: true } : {}) })).catch(() => null);  // a refused or failed ask is a refusal
    if (mine !== step) return { ok: false, quiet: true };  // a newer fill began: this answer is stale and touches nothing, not even the shared identity
    // Review's end is noted first, so a refusal that follows it never takes that memory away.
    endedAtReview();
    if (!answer || answer.quiet) {
      if (window === window.top) confirmedAt = "";  // a refusal of the newest fill takes the confirmation back (the ordinary watching of fields stays)
      return { ok: false, quiet: true };
    }
    // Only the newest fill updates the permission: one the door no longer identifies takes the confirmation back (the ordinary watching of fields stays).
    if (window === window.top && mine === step) confirmedAt = answer.ok && answer.vacancy && typeof answer.vacancy.page === "string" ? page : "";
    if (endedAtReview()) {
      // Review ended the journey: nothing is written or pressed, and the manual check stays on the panel.
      if (window === window.top && answer.ok) form.identify(answer.vacancy, page);  // the manual check reads the confirmed page's identity; nothing is written
      if (window === window.top && answer.ok) show({ company: answer.company, title: answer.title, vacancy: answer.vacancy, filled: [], left: [], chosen: [], upload: null, noteUpload: null,
                                                       warnings: answer.warnings || [], check: form.check, notice: "Estás en Revisión: Hunter ya no escribe ni avanza. Comprueba y envía tú." });
      return { ok: false, quiet: true };  // what follows is the person's
    }
    if (only) return { ok: false, quiet: true };
    await knownClick();
    if (mine !== step) return { ok: false, quiet: true };  // a page that moved meanwhile still gets its panel: apply() writes nothing of this plan there (`stop`)
    if (!answer.ok) {
      // A click on record is what the panel keeps saying: a failed pass (a later step of a stepped form included) never replaces it with its error.
      if (unknownText) show({});
      else form.panel({ error: answer.error || "Hunter no respondió." });
      return { ok: false };
    }
    // A challenge or a sign-in step that appeared while the answer was awaited is the person's: not one field is written.
    if (!ordinary()) return { ok: false, quiet: true };
    let results;
    try {
      results = await form.apply(answer.fields, { resume: answer.file, note: answer.note_file },
        { onlyEmpty, track: window === window.top, vacancy: answer.vacancy, page, windowOnly: true, handOff, reading: at, current: () => mine === step && location.href === page, stop: () => endedAtReview() || mine !== step || location.href !== page || !ordinary() });
    } catch (error) {
      if (window === window.top && mine === step) confirmedAt = "";  // a fill that failed gives no permission to read the step again
      throw error;
    }
    if (step !== mine) return { ok: false, quiet: true };  // another step began meanwhile: this one's summary and turn are over
    // "manual": the person put a file in that field themselves; it is neither Hunter's attachment nor a task left for them.
    const chosen = results.filter((r) => r.action === "file" && r.done === "manual");
    const filled = results.filter((r) => r.action !== "leave" && r.done && r.done !== "manual");
    const noteOf = (r) => (r.action === "file" && foreign.has(form.targetOf(r.id))
      ? "Apareció un archivo que no elegiste: revisa que sea el que quieres enviar." : "No pude llenarlo: hazlo tú.");
    const left = [...results.filter((r) => r.action === "leave" || !r.done)
      .map((r) => (r.action === "leave" ? r : { ...r, note: r.note || noteOf(r) })), ...form.owedRows(results)];
    results.filter((r) => r.done !== "manual").forEach((r) => form.mark(r.id, r.action !== "leave" && r.done, r.origin, true));
    const sent = (which) => filled.some((r) => r.action === "file" && r.which === which);
    const summary = { company: answer.company, title: answer.title, vacancy: answer.vacancy, filled, left, chosen,
                      upload: sent("resume") ? answer.file : null, noteUpload: sent("note") ? answer.note_file : null,
                      warnings: answer.warnings || [], check: window === window.top ? form.check : undefined };
    for (const item of left) if (item.action === "file") item.target = form.targetOf(item.id);
    // A challenge that appeared during the batch ends it: the notice already on the panel stays, the fill is not reported as
    // complete and the agent does not start.
    if (!ordinary()) { show(summary); return { ok: false, quiet: true }; }
    show({ ...summary, notice: stopLine && stopLine.id === stepAt ? stopLine.text : undefined, after: undefined, sending: undefined });
    const settled = answer.agente && window === window.top
      ? agent(summary, asked, page, mine).catch(() => { if (step === mine && form.panelOpen()) show(summary); }) : null;
    // `live`: this fill is still the newest and the request has not reached Review, so what it read still describes the step.
    return { ok: true, vacancy: answer.vacancy, page, done: settled, id: stepAt, read, readKey, pending: form.pending, live: () => step === mine && !endedAtReview() };
  }

  // The panel shows the step's last state with the files the person chose in pending fields moved from «Te tocan» to what they chose:
  // nothing is written, and what the agent and the answered questions already changed on screen stays as it was.
  function project(view) {
    const mine = (item) => item.action === "file" && picked.has(item.target);
    return { ...view, left: view.left.filter((item) => !mine(item)), chosen: [...view.chosen, ...view.left.filter(mine)] };
  }
  function draw(view) {
    base = view;
    form.panel(project(view));
  }

  // The form agent's one turn: what the plan left, answered only from the person's own data by code. Its decisions go
  // through form.apply onto controls still empty, like every fill; nothing here presses or sends.
  async function agent(summary, asked, page, mine) {
    // Nothing below draws a panel the person closed, and every way out leaves the panel without the waiting line.
    const redraw = (extra) => { if (step === mine && form.panelOpen()) show({ ...summary, ...extra }); };
    const stopped = (why = "Tomaste el control de la página: el agente se detuvo y no escribió nada.") =>
      redraw({ agent: { filled: [], helps: [why] } });
    if (endedAtReview()) return stopped("Llegaste a Revisión: el agente no escribió nada.");
    if (epoch !== asked) return stopped(stopWhy || undefined); // the person already touched the page: no turn is started
    redraw({ working: "El agente de Hunter está revisando lo que falta…" });
    const scope = form.scopeIds();
    const snap = form.snapshot(scope);
    waiting = mine;
    // A step the page swaps in under the same names (no new fill follows) still ends the turn: any question the model was
    // shown that is no longer the same live control stops it before it asks again. Throttled, never debounced: a page that
    // keeps changing must still be checked, and the same check runs once more when the answer arrives (before anything is applied).
    let timer = 0;
    let replaced = false;
    const stale = () => location.href !== page || [...snap.values()].some((entry) => !form.intact(entry));
    const cut = () => {
      if (!replaced && waiting === mine && stale()) {
        replaced = true;
        epoch += 1;
        stopWaiting();
      }
    };
    const changed = new MutationObserver(() => {
      if (!timer) timer = setTimeout(() => { timer = 0; cut(); }, 100);
    });
    changed.observe(document.documentElement, { childList: true, subtree: true, attributes: true, characterData: true });
    const changedWords = "La página cambió mientras el agente trabajaba: no escribió nada.";
    const answer = await native.postMessage({ type: "agent", scope })
      .finally(() => { changed.disconnect(); clearTimeout(timer); if (waiting === mine) waiting = 0; });
    if (!answer || answer.quiet) return redraw({});
    if (epoch !== asked) return stopped(replaced ? changedWords : stopWhy || undefined);
    if (answer.agente_error || !answer.ok) {
      return redraw({ agent: { filled: [], helps: [], error: answer.agente_error || answer.error || "El agente no respondió." } });
    }
    // The same live questions the model was shown: when the page replaced, moved or relabelled any of them the whole turn is
    // dropped, never part of it.
    // describe() renumbers the controls: each pending question keeps the control it named, never the number it had.
    for (const item of summary.left) if (item.id) item.target = form.targetOf(item.id);
    form.describe({ windowOnly: true });  // the same reading as the fill's: the snapshot compares what both described
    if (endedAtReview()) return stopped("Llegaste a Revisión: el agente no escribió nada.");
    const map = stale() || !ordinary() ? null : form.rebind(snap, answer.fields.map((d) => d.id));
    if (!map) return stopped(changedWords);
    const was = new Map([...map].map(([old, now]) => [now, old]));
    const fields = answer.fields.map((d) => ({ ...d, id: map.get(d.id) }));
    const results = await form.apply(fields, {}, { onlyEmpty: true, track: true, vacancy: summary.vacancy, page, strict: true,
      stop: (d) => epoch !== asked || stale() || endedAtReview() || !ordinary() });
    const done = results.filter((r) => r.done);
    done.forEach((r) => form.mark(r.id, true, undefined, true));
    const ids = new Set(done.map((r) => was.get(r.id)));  // the summary still lists the first description's numbers
    const helps = [...answer.helps];
    if (results.length > done.length || epoch !== asked) helps.push("Hay algo que el agente no pudo escribir: revísalo tú.");
    redraw({ left: summary.left.filter((item) => !ids.has(item.id)), agent: { filled: done, helps } });
  }

  // avanzar_ventana.js presses a step's «Save and Continue» (its own table, Workday only) once the fill left nothing for the person.
  // It takes the step address the server confirmed for this page, the questions this fill read and the step's pending questions after the agent's one turn.
  const advance = (result) => {
    if (result && result.ok && window === window.top && globalThis.HunterAvanzar) {
      Promise.resolve(result.done).then(() => globalThis.HunterAvanzar.step({ vacancy: result.vacancy, page: result.page, id: result.id, read: result.read, pending: result.pending, live: result.live })).catch(() => null);
    }
    return result;
  };

  // A Workday Review that shows only its summary, Edit and Submit has no field: it still gets the manual check.
  const summaryOnly = () => window === window.top && /(^|\.)myworkdayjobs\.com$/.test(location.hostname) && Boolean(globalThis.HunterAvanzar) && globalThis.HunterAvanzar.reviewed();
  // A Review can keep the inputs of the steps before it in the page, hidden: what it shows is what decides whether it has a field to read.
  const fieldsShown = () => [...document.querySelectorAll("input:not([type=hidden]), textarea, select, button[aria-haspopup=listbox]")]
    .some((n) => n.getClientRects().length > 0 && getComputedStyle(n).visibility !== "hidden");

  // One reading of the sign-in signals of the page, shared by the ordinary fill and the sign-in look: a password field, a code
  // prompt, a captcha, or the email-only first step of a sign-in. Whichever shows, the page is the person's (or the sign-in
  // script's), never the ordinary fill's. The first step is told by its own form: its own submit control or the heading right before it says it signs in.
  const CODE_FIELD = /otp|one[-_ ]?time|verification|verify[-_ ]?code|c[oó]digo|2fa|mfa|totp|passcode/i;
  const NOT_AUTH = /postal|zip|post[-_ ]?code|area|country|promo|coupon|referral/i;  // a postal or promotional code is no sign-in code
  const authCode = (name) => CODE_FIELD.test(name) && !NOT_AUTH.test(name);
  // A form whose own submit control or heading says it signs in (a secondary «Already applied? Sign in» link inside an application form is neither).
  const SIGN_IN = /^\s*(?:sign[ -]?in|log[ -]?in|iniciar sesi[oó]n|inicia sesi[oó]n|entrar|ingresar|acceder)(?![\p{L}\p{N}])/iu;
  const shown = (el) => { const r = el.getBoundingClientRect(); const st = getComputedStyle(el); return r.width > 0 && r.height > 0 && st.visibility !== "hidden" && st.display !== "none"; };
  // A visible submit that shows sign-in words is reason enough to stop the ordinary fill, even when its accessible name is disputed: the window
  // is then asked to look, and a page with no password field (an email-only first step) is left to the person, nothing typed or pressed.
  // Only the words it shows count, never a hidden span.
  const label = (c) => String(c.tagName === "INPUT" ? c.value : c.innerText || "").replace(/\s+/g, " ").trim();
  const signInAction = (form) => [...form.elements].some((c) => c.type === "submit" && shown(c) && SIGN_IN.test(label(c)))
    || [...document.querySelectorAll("h1, h2, h3, h4, h5, h6")].some((h) => SIGN_IN.test(h.innerText || "") && shown(h) && (h.nextElementSibling === form || h.closest("form") === form));
  const signals = () => {
    const box = (el) => { const r = el.getBoundingClientRect(); return r.width > 0 && r.height > 0; };
    const fields = [...document.querySelectorAll("input")].filter(box);
    const purposeOf = (el) => { const terms = String(el.getAttribute("autocomplete") || "").toLowerCase().split(/\s+/).filter(Boolean);
      if (/^section-/.test(terms[0] || "")) terms.shift();
      if (terms[0] === "shipping" || terms[0] === "billing") terms.shift();
      if (terms.length === 2 && terms[1] === "webauthn") terms.pop();
      return terms.length === 1 && !/^section-/.test(terms[0]) && !["shipping", "billing", "webauthn", "on", "off"].includes(terms[0]) ? terms[0] : ""; };
    const otp = (el) => String(el.getAttribute("autocomplete") || "").toLowerCase().split(/\s+/).includes("one-time-code");
    const password = fields.some((el) => el.type === "password" && !otp(el));
    const code = fields.some((el) => otp(el)
      || (el.type !== "password" && authCode(`${el.name} ${el.id} ${el.getAttribute("aria-label") || ""}`)));
    // A challenge a person can see (an invisible badge is none).
    // The same kinds and the same test as the sign-in script's (tooling/entrar_ventana.js captchaShown).
    const captcha = [...document.querySelectorAll("iframe[src*='recaptcha'], iframe[src*='hcaptcha'], iframe[src*='turnstile'], iframe[src*='arkoselabs'], iframe[src*='funcaptcha'], .g-recaptcha, .h-captcha, .cf-turnstile")]
      .some((el) => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el);
        return el.isConnected && s.display !== "none" && s.visibility !== "hidden" && !el.closest(".grecaptcha-badge") && r.width >= 100 && r.height >= 50; });
    // Cheap gate first: an email-only sign-in step needs sign-in words on a shown control or heading, and a page without them is never
    // measured further (no form or field value is read for it).
    const words = [...document.querySelectorAll("input[type=submit], button, h1, h2, h3, h4, h5, h6")]
      .some((c) => shown(c) && SIGN_IN.test(String(c.tagName === "INPUT" ? c.getAttribute("value") : c.innerText || "").replace(/\s+/g, " ").trim()));
    const staged = words && !password && fields.some((el) => /^(email|text)$/.test(el.type) && el.form
      && (["username", "email"].includes(purposeOf(el)) || (!purposeOf(el) && /user|email|correo|login/i.test(`${el.name} ${el.id}`))
        || (!purposeOf(el) && el.type === "email"))
      && [...el.form.elements].filter((other) => other.tagName === "INPUT" && box(other)).length <= 3
      && signInAction(el.form));
    return { fields, password, code, captcha, staged, otp };
  };
  // The ordinary fill starts only when none of those shows, at the start and at every later step (Workday's watcher too).
  const ordinary = () => { const now = signals(); return !now.password && !now.code && !now.captcha && !now.staged; };
  // A Workday Review that shows only its summary has no field, yet it still gets the manual check; the sign-in signals keep the page the person's.
  const ready = () => (form.hasForm() || summaryOnly()) && ordinary();
  let started = false;
  function start() {
    if (started || !ready()) return false;
    started = true;
    firstAsk = native.postMessage({ type: "enviar" }).catch(() => null);
    // The state ask never depends on the fill: when the fill is quiet, refused or fails, a click already on record is still answered.
    fill(false, !form.hasForm() || (summaryOnly() && !fieldsShown())).then((result) => {
      if (!result.ok) trySend().catch(() => null);
      if (result.ok && /(^|\.)myworkdayjobs\.com$/.test(location.hostname)) {
        // A title or a lone question is a step of its own only on the top frame's confirmed page (the latest fill's), for as long as that page is the one showing.
        form.watchSteps(() => (endedAtReview() || !ordinary() ? null : fill(true).then(advance, () => null)), { titled: () => Boolean(confirmedAt) && location.href === confirmedAt,
          questions: () => (globalThis.HunterAvanzar && confirmedAt && location.href === confirmedAt ? globalThis.HunterAvanzar.questions() : null), baseline: result.readKey });
      }
      if (result.ok) { wasFilled = true; advance(result); trySend().catch(() => null); }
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
  // Mis portales: the top frame tells the window when a sign-in view shows, so it can look at the page for a saved portal's
  // sign-in, a create-account page or a challenge (a code, a captcha). A look is asked for each new shape of the page: the
  // password fields shown, a code prompt, a captcha, a valid email typed in a shown email field (the create-account view only
  // offers a password once it knows whose). At most three looks per load; the window and Hunter's server decide everything,
  // and what comes back is one line to show.
  if (window === window.top) {
    const seen = new Set();
    let asking = false;
    const shape = () => {
      const now = signals();
      const passwords = now.fields.filter((el) => el.type === "password" && !now.otp(el)).length;
      if (!(passwords || now.code || now.captcha || now.staged)) return "";
      const mail = now.fields.some((el) => /^(email|text)$/.test(el.type) && /^[^@\s]+@[^@\s]+\.[^@\s]+$/.test(el.value.trim()));
      return passwords || now.code || now.captcha || now.staged ? `${passwords}|${now.code}|${now.captcha}|${mail}|${now.staged}` : "";
    };
    let dirty = false, timer = 0;
    const stop = () => { observer.disconnect(); document.removeEventListener("change", poke, true); clearTimeout(timer); };
    const look = async () => {
      if (asking) { dirty = true; return; }  // a change while the window answers is looked at afterwards, never lost
      if (seen.size >= 3) { stop(); return; }
      const now = shape();
      if (!now || seen.has(now)) return;
      seen.add(now);
      asking = true;
      try {
        const answer = await native.postMessage({ type: "entrar", paso: "pedir" });
        if (answer && answer.line) globalThis.HunterPuente.result(answer.line);
      } catch { /* the window stays quiet */ }
      asking = false;
      if (seen.size >= 3) stop();
      else if (dirty) { dirty = false; poke(); }
    };
    // Changes are grouped: one look at most every 400 ms, and none once three looks have been asked.
    function poke() {
      if (timer || seen.size >= 3) return;
      timer = setTimeout(() => { timer = 0; look(); }, 400);
    }
    const observer = new MutationObserver(poke);
    observer.observe(document.documentElement, { childList: true, subtree: true, attributes: true });
    document.addEventListener("change", poke, true);
    look();
  }
})();
