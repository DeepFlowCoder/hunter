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
  const waiting = new Map();
  let marks = 0;
  globalThis.HunterEntrega = (mark) => {
    const input = waiting.get(mark);
    waiting.delete(mark);
    if (!(input instanceof HTMLInputElement) || !input.isConnected) return false;
    try {
      input.showPicker();
      return true;
    } catch {
      return false;
    }
  };

  // -> whether the field took the PDF the window handed it; form.js makes the file itself when it did not.
  async function handOff(input, file, which) {
    const mark = String(++marks);
    let took = false;
    // Read at WebKit's own change event, before the page's handlers, which may upload the file and empty the field.
    const saw = (event) => {
      if (event.target === input) took = input.files.length === 1 && input.files[0].name.normalize() === file.name.normalize();
    };
    window.addEventListener("change", saw, true);
    waiting.set(mark, input);
    try {
      const answer = await native.postMessage({ type: "attach", which, token: mark });
      if (!answer || answer.handed !== true) return false;
      for (let i = 0; i < 20 && !took; i += 1) await new Promise((done) => setTimeout(done, 100));
      return took;
    } catch {
      return false;
    } finally {
      waiting.delete(mark);
      window.removeEventListener("change", saw, true);
    }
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
      { onlyEmpty, track: window === window.top, vacancy: answer.vacancy, page, handOff });
    const filled = results.filter((r) => r.action !== "leave" && r.done);
    const left = results.filter((r) => r.action === "leave" || !r.done)
      .map((r) => (r.action === "leave" ? r : { ...r, note: "No pude llenarlo: hazlo tú." }));
    results.forEach((r) => form.mark(r.id, r.action !== "leave" && r.done));
    const sent = (which) => filled.some((r) => r.action === "file" && r.which === which);
    form.panel({ company: answer.company, title: answer.title, filled, left,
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
