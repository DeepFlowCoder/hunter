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
    desconocida: "No pude saber si el envío llegó. No lo repitas: revisa la página de la empresa.",
    cancelada: "Hunter no envió: la página cambió o la tocaste. Queda lista para tu clic.",
  };
  const bridge = () => globalThis.HunterPuente && typeof globalThis.HunterPuente === "object" ? globalThis.HunterPuente : null;
  const wire = () => (bridge() ? bridge().snapshot() : (form.sentSnapshot() || []).map(({ label, name, type, value }) => ({ label, name, type, value })));

  // "sin_clic" is Hunter's own check after the last word proving nothing was pressed: the only report that may cancel an armed attempt.
  // `reason` is the one the server stated when it refused the last word: it is shown instead of the generic line.
  async function report(attempt, outcome, reason) {
    const expected = outcome === "sin_clic" ? "cancelada" : outcome;
    const answer = await native.postMessage({ type: "resultado", attempt, outcome }).catch(() => null);
    // A lost acknowledgement, or an attempt the server still regards as armed, cannot confirm the reported outcome.
    const proven = answer && answer.ok && answer.outcome === expected;
    if (bridge()) bridge().result(proven && expected === "cancelada" && reason ? `Hunter no envió: ${reason} Queda lista para tu clic.` : SAYS[proven ? expected : "desconocida"]);
  }

  async function press(attempt) {
    if (latched) return;
    latched = true;
    const touched = () => bridge() && bridge().touched();
    await form.hashFiles().catch(() => null);
    const shown = wire();
    if (touched() || !form.finalButton()) { await report(attempt, "cancelada"); return; }
    let word = null;
    const fields = form.describe();
    try { word = await native.postMessage({ type: "clic", attempt, sent: shown, forbids: form.forbids(), fields }); } catch { word = null; }
    // Without an answer the server may have armed the press: only a stated refusal proves nothing was authorised.
    if (word?.ok !== true) {
      await report(attempt, word?.refused === true && word.reason ? "cancelada" : "desconocida", word?.reason);
      return;
    }
    // Nothing between this check and the click awaits: what was approved is what is pressed.
    const button = form.finalButton();
    const now = form.verify(); // the whole check again, and the questions the server judged, so a custom or consent question that appeared since is seen
    if (touched() || !button || JSON.stringify(wire()) !== JSON.stringify(shown) || form.forbids() || form.inspect().state !== "ready"
        || now.changed || now.unexplained
        || JSON.stringify(form.describe()) !== JSON.stringify(fields)) { await report(attempt, "sin_clic"); return; }
    button.click();
    // Most systems leave the page here. Nothing ties a thank-you or a cleared field on a page that stays to this very press, so the
    // outcome is never read from it: a send is always reported as unknown, never as delivered or rejected.
    await sleep(500);
    await report(attempt, "desconocida");
  }

  globalThis.HunterEnviar = Object.freeze({ press });
})();
