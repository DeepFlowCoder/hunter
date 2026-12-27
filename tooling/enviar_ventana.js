// enviar_ventana.js: the one function in Hunter that presses a final button. Hunter's server hands this text to the form
// window only for a page load whose role holds a live permission of the person and passed every condition of
// envio_auto.may_send, with the attempt and its receipt already written; the window runs it in its own content world,
// after form.js, and appends one call with that attempt. It presses at most once per page, whatever calls it again, and it
// never types, navigates or resolves anything. Right before the click it asks Hunter for the last word (`clic`), which
// refuses an attempt the person cancelled, a case that changed, a page that now forbids automation or a form that no longer shows what the receipt says; and it checks, in the
// same breath as the click, that the person did not touch the page and the form still reads as it did.
(() => {
  "use strict";
  const form = globalThis.MiBusquedaForm;
  const native = globalThis.webkit && globalThis.webkit.messageHandlers && globalThis.webkit.messageHandlers.hunter;
  if (!form || !native || globalThis.HunterEnviar) return;
  let latched = false;
  const sleep = (ms) => new Promise((done) => setTimeout(done, ms));
  const SAYS = {
    confirmada: "Hunter envió esta vacante y la página confirma que llegó.",
    rechazada: "La página rechazó el envío o marcó algo por corregir: revísala tú.",
    desconocida: "No pude saber si el envío llegó. No lo repitas: revisa la página de la empresa.",
    cancelada: "Hunter no envió: la página cambió o la tocaste. Queda lista para tu clic.",
  };
  const bridge = () => globalThis.HunterPuente && typeof globalThis.HunterPuente === "object" ? globalThis.HunterPuente : null;
  const wire = () => (bridge() ? bridge().snapshot() : (form.snapshot() || []).map(({ label, name, type, value }) => ({ label, name, type, value })));

  // "sin_clic" is Hunter's own check after the last word proving nothing was pressed: the only report that may cancel an armed attempt.
  async function report(attempt, outcome, asked = false) {
    let shown = outcome === "sin_clic" ? "cancelada" : outcome;
    if (asked) shown = "desconocida"; // no stated refusal: the server may have armed the press
    try {
      const answer = await native.postMessage({ type: "resultado", attempt, outcome });
      if (answer && answer.outcome === "enviando") shown = "desconocida"; // the server kept the armed press: what happened is not known here
    } catch { if (outcome !== "cancelada" || asked) shown = outcome === "sin_clic" || asked ? "desconocida" : shown; }
    if (bridge()) bridge().result(SAYS[shown]);
  }

  async function press(attempt) {
    if (latched) return;
    latched = true;
    const touched = () => bridge() && bridge().touched();
    await form.hashFiles().catch(() => null);
    const shown = wire();
    if (touched() || !form.finalButton()) { await report(attempt, "cancelada"); return; }
    let word = null;
    try { word = await native.postMessage({ type: "clic", attempt, sent: shown, forbids: form.forbids(), fields: form.describe() }); } catch { word = null; }
    // Without an answer the server may have armed the press: only a stated refusal proves nothing was authorised.
    if (!word || !word.ok) { await report(attempt, "cancelada", !word || !word.reason); return; }
    // Nothing between this check and the click awaits: what was approved is what is pressed.
    const button = form.finalButton();
    const now = form.verify(); // the whole check again, so a custom question that appeared since the reading is seen
    if (touched() || !button || JSON.stringify(wire()) !== JSON.stringify(shown) || form.forbids() || form.inspect().state !== "ready"
        || now.changed || now.unexplained) { await report(attempt, "sin_clic"); return; }
    const already = form.received();
    button.click();
    // Most systems leave the page here, and the next load reports what it shows. A page that stays says so itself.
    for (let waited = 0; waited < 15000; waited += 500) {
      await sleep(500);
      if (!already && form.received()) { await report(attempt, "confirmada"); return; }
      if (["missing", "check"].includes(form.inspect().state)) { await report(attempt, "rechazada"); return; }
    }
    await report(attempt, "desconocida");
  }

  globalThis.HunterEnviar = Object.freeze({ press });
})();
