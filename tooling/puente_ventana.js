// puente_ventana.js: the form window's side of the fill. It runs in the window's own content world, after form.js, and asks
// Hunter's window program (never the page, never the network) for what the plan allows; form.js fills, marks and lists
// what is left for you. It fills once per page load and never presses Enviar or anything outside a labelled question.
(() => {
  "use strict";
  const form = globalThis.MiBusquedaForm;
  const native = globalThis.webkit && globalThis.webkit.messageHandlers && globalThis.webkit.messageHandlers.hunter;
  if (!form || !native || globalThis.HunterPuente) return;
  globalThis.HunterPuente = true;

  // A page that changes under the agent (another fill describes the controls again) ends its turn: its references would
  // point at other controls.
  let epoch = 0;

  async function fill(onlyEmpty = false) {
    const page = location.href;
    epoch += 1;
    const asked = epoch;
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
    const summary = { company: answer.company, title: answer.title, filled, left,
                      upload: sent("resume") ? answer.file : null, noteUpload: sent("note") ? answer.note_file : null,
                      warnings: answer.warnings || [], check: window === window.top ? form.inspect : undefined };
    form.panel(summary);
    if (answer.agente && window === window.top) agent(summary, asked, page).catch(() => null);
    return { ok: true };
  }

  // The form agent's one turn: what the plan left, answered only from the person's own data by code. Its decisions go
  // through form.apply onto controls still empty, like every fill; nothing here presses or sends.
  async function agent(summary, asked, page) {
    form.panel({ ...summary, working: "El agente de Hunter está revisando lo que falta…" });
    const answer = await native.postMessage({ type: "agent" });
    if (epoch !== asked || !answer || answer.quiet) return;
    if (answer.agente_error || !answer.ok) {
      form.panel({ ...summary, agent: { filled: [], helps: [], error: answer.agente_error || answer.error || "El agente no respondió." } });
      return;
    }
    const results = await form.apply(answer.fields, { resume: answer.file, note: answer.note_file },
      { onlyEmpty: true, track: false, page });
    const done = results.filter((r) => r.done);
    done.forEach((r) => form.mark(r.id, true));
    const ids = new Set(done.map((r) => r.id));
    const helps = [...answer.helps];
    if (results.length > done.length) helps.push("Hay algo que el agente no pudo escribir: revísalo tú.");
    form.panel({ ...summary, left: summary.left.filter((item) => !ids.has(item.id)),
                 agent: { filled: done, helps } });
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
