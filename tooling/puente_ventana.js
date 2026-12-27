// puente_ventana.js: the form window's side of the fill. It runs in the window's own content world, after form.js, and asks
// Hunter's window program (never the page, never the network) for what the plan allows; form.js fills, marks and lists
// what is left for you. It fills once per page load and never presses Enviar or anything outside a labelled question.
(() => {
  "use strict";
  const form = globalThis.MiBusquedaForm;
  const native = globalThis.webkit && globalThis.webkit.messageHandlers && globalThis.webkit.messageHandlers.hunter;
  if (!form || !native || globalThis.HunterPuente) return;
  globalThis.HunterPuente = true;

  // The field each pending hand-off is for, by a mark only this world knows. The window calls HunterEntrega with it as a
  // user gesture, so WebKit asks for the field's files and the window answers with its copy of Hunter's PDF: the field then
  // holds a file with a path, whose name WebKit shows beside it (for a file a script makes, older WebKit shows its own).
  const handing = new Map();
  let marks = 0;
  globalThis.HunterEntrega = (mark) => {
    const input = handing.get(mark);
    handing.delete(mark);
    if (!(input instanceof HTMLInputElement) || !input.isConnected) return false;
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
    return event.type === "input" && !!state && state.started && !state.cancelled && input.files.length === 1 && input.files[0].name.normalize() === state.name;
  }

  // -> true when the field took the PDF the window handed it, "manual" when the person put a file there instead, false
  // when the hand-off failed on its own (form.js then makes the file itself).
  async function handOff(input, file, which) {
    const mark = String(++marks);
    let took = false;
    let unsure = false;  // a file is in the field that neither the person (a trusted input) nor Hunter's own picker put there
    const at = step;
    const state = { name: file.name.normalize(), manual: false, cancelled: false, started: false };
    // Read at WebKit's own input and change events, in the capture phase on the window, before any handler of the page, which may
    // upload the file and empty the field. Only a file that arrives while the window's own picker is open can be Hunter's: the same name alone proves nothing.
    const saw = (event) => {
      if (event.target !== input || input.files.length === 0) return;
      const own = state.started && !state.cancelled && input.files.length === 1 && input.files[0].name.normalize() === state.name;
      // A file that did not come through the picker Hunter opened (the page restored it, or it arrived before the picker) is of unknown origin.
      if (own && event.isTrusted) took = true; else unsure = true;
    };
    let confirmed = false;  // the window said it answered the picker with its copy
    let choosing = false;   // the window said the person's own picker was open when Hunter asked

    // A file in the field that the window did not confirm is the person's, never Hunter's.
    // A file the page announced itself is attributed to nobody: it stays, and stays pending.
    const outcome = () => {
      if (state.occupied) unsure = true;
      const result = state.manual ? "manual" : state.cancelled ? "held" : took ? (confirmed ? true : "manual") : choosing || unsure ? "held" : false;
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
    handing.set(mark, input);
    receiving.set(input, state);
    try {
      const answer = await native.postMessage({ type: "attach", which, token: mark });
      confirmed = !!answer && answer.handed === true;
      choosing = !!answer && answer.choosing === true;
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

  async function fill(onlyEmpty = false) {
    const page = location.href;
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
    const described = form.describe({ windowOnly: true });
    const answer = await native.postMessage({ type: "fill", fields: described });
    if (!answer || answer.quiet) return { ok: false, quiet: true };
    if (!answer.ok) {
      form.panel({ error: answer.error || "Hunter no respondió." });
      return { ok: false };
    }
    const results = await form.apply(answer.fields, { resume: answer.file, note: answer.note_file },
      { onlyEmpty, track: window === window.top, vacancy: answer.vacancy, page, windowOnly: true, handOff });
    if (step !== mine) return { ok: false, quiet: true };  // another step began meanwhile: this one's summary and turn are over
    // "manual": the person put a file in that field themselves; it is neither Hunter's attachment nor a task left for them.
    const chosen = results.filter((r) => r.action === "file" && r.done === "manual");
    const filled = results.filter((r) => r.action !== "leave" && r.done && r.done !== "manual");
    const noteOf = (r) => (r.action === "file" && foreign.has(form.targetOf(r.id))
      ? "Apareció un archivo que no elegiste: revisa que sea el que quieres enviar." : "No pude llenarlo: hazlo tú.");
    const left = results.filter((r) => r.action === "leave" || !r.done)
      .map((r) => (r.action === "leave" ? r : { ...r, note: r.note || noteOf(r) }));
    results.filter((r) => r.done !== "manual").forEach((r) => form.mark(r.id, r.action !== "leave" && r.done, r.origin, true));
    const sent = (which) => filled.some((r) => r.action === "file" && r.which === which);
    const summary = { company: answer.company, title: answer.title, vacancy: answer.vacancy, filled, left, chosen,
                      upload: sent("resume") ? answer.file : null, noteUpload: sent("note") ? answer.note_file : null,
                      warnings: answer.warnings || [], check: window === window.top ? form.inspect : undefined };
    for (const item of left) if (item.action === "file") item.target = form.targetOf(item.id);
    draw(summary);
    if (answer.agente && window === window.top) {
      agent(summary, asked, page, mine).catch(() => { if (step === mine && form.panelOpen()) draw(summary); });
    }
    return { ok: true };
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
    const show = (extra) => { if (step === mine && form.panelOpen()) draw({ ...summary, ...extra }); };
    const stopped = (why = "Tomaste el control de la página: el agente se detuvo y no escribió nada.") =>
      show({ agent: { filled: [], helps: [why] } });
    if (epoch !== asked) return stopped(stopWhy || undefined); // the person already touched the page: no turn is started
    show({ working: "El agente de Hunter está revisando lo que falta…" });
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
    if (!answer || answer.quiet) return show({});
    if (epoch !== asked) return stopped(replaced ? changedWords : stopWhy || undefined);
    if (answer.agente_error || !answer.ok) {
      return show({ agent: { filled: [], helps: [], error: answer.agente_error || answer.error || "El agente no respondió." } });
    }
    // The same live questions the model was shown: when the page replaced, moved or relabelled any of them the whole turn is
    // dropped, never part of it.
    // describe() renumbers the controls: each pending question keeps the control it named, never the number it had.
    for (const item of summary.left) item.target = form.targetOf(item.id);
    form.describe({ windowOnly: true });  // the same reading as the fill's: the snapshot compares what both described
    const map = stale() ? null : form.rebind(snap, answer.fields.map((d) => d.id));
    if (!map) return stopped(changedWords);
    const was = new Map([...map].map(([old, now]) => [now, old]));
    const fields = answer.fields.map((d) => ({ ...d, id: map.get(d.id) }));
    const results = await form.apply(fields, {}, { onlyEmpty: true, track: true, vacancy: summary.vacancy, page, strict: true,
      stop: (d) => epoch !== asked || stale() });
    const done = results.filter((r) => r.done);
    done.forEach((r) => form.mark(r.id, true, undefined, true));
    const ids = new Set(done.map((r) => was.get(r.id)));  // the summary still lists the first description's numbers
    const helps = [...answer.helps];
    if (results.length > done.length || epoch !== asked) helps.push("Hay algo que el agente no pudo escribir: revísalo tú.");
    show({ left: summary.left.filter((item) => !ids.has(item.id)), agent: { filled: done, helps } });
  }

  // A page asking for a password is a sign-in or an account page: the pass waits for the form behind it.
  const ready = () => form.hasForm() && !document.querySelector("input[type=password]");
  let started = false;
  function start() {
    if (started || !ready()) return false;
    started = true;
    fill().then((result) => {
      if (result.ok && /(^|\.)myworkdayjobs\.com$/.test(location.hostname)) form.watchSteps(() => fill(true).catch(() => null));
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
