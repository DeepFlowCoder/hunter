// adelanto_ventana.js: how far a form window Hunter opened ahead of the person got («Adelantar sin ti hasta Revisión»,
// tooling/adelanto.py). It runs only in those windows, in their own content world and top frame, after form.js, avanzar_ventana.js
// and puente_ventana.js, and tells the window one word at a time: on Review, taken by the person, or still on the same page for a
// while (a sign-in, questions left to the person, anything else). On a page that is not Workday's (a single-page form) the fill is
// all there is: it says «lista» once the fill finished and no question is left, and the questions left at once. It reads no field's value, writes nothing and presses nothing:
// signing in, filling and «Save and Continue» are those scripts' own, exactly as in any window of «Llenar en Hunter».
(() => {
  "use strict";
  const native = globalThis.webkit && globalThis.webkit.messageHandlers && globalThis.webkit.messageHandlers.hunter;
  if (!native || window !== window.top || globalThis.HunterAdelanto) return;
  globalThis.HunterAdelanto = true;
  const EVERY = 2000;   // ms between readings
  const IDLE = 90000;   // ms the page may stay as it is before the window says it waits for the person
  const workday = /(^|\.)myworkdayjobs\.com$/.test(location.hostname);
  const shown = (n) => n.getClientRects().length > 0 && getComputedStyle(n).visibility !== "hidden";
  // The person's own key or pointer in this window: from then on it is theirs, whatever Hunter would still do.
  let yours = false;
  for (const type of ["keydown", "pointerdown"]) window.addEventListener(type, (event) => { if (event.isTrusted) yours = true; }, true);
  let said = "";  // the last word and its count: a changed count is told again, so the row never keeps a stale «n»
  let seen = null;
  let since = Date.now();
  const tell = (estado, n = 0) => {
    if (`${estado}:${n}` === said) return;
    said = `${estado}:${n}`;
    Promise.resolve(native.postMessage({ type: "adelanto", estado, n })).catch(() => null);
  };
  function read() {
    const advance = globalThis.HunterAvanzar;
    if (advance && advance.reviewed()) return tell("revision");
    if (yours) return tell("tuya");
    const form = globalThis.MiBusquedaForm;
    const left = form && typeof form.pending === "function" ? form.pending() : Infinity;
    if (!workday && Number.isFinite(left) && form.check().state !== "filling") return left > 0 ? tell("preguntas", Math.min(left, 999)) : tell("lista");
    // What changes while the window works: the address, the step on screen and its questions.
    const now = [location.href, advance ? advance.id() : "", advance ? advance.questions() : ""].join("\n");
    if (now !== seen) { seen = now; since = Date.now(); return; }
    if (Date.now() - since < IDLE) return;
    if ([...document.querySelectorAll("input[type=password]")].some(shown)) return tell("entrar");
    if (Number.isFinite(left) && left > 0) return tell("preguntas", Math.min(left, 999));
    tell("detenida");
  }
  setInterval(read, EVERY);
})();
