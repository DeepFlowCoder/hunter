// content.js: answers only this extension's popup and asks the extension's
// worker (never the page) for values. form.js fills, marks and lists what is
// left for you; nothing here submits the form.
(() => {
  "use strict";
  if (globalThis.MiBusquedaContent) return;  // pressing Llenar twice injects this file twice
  globalThis.MiBusquedaContent = true;
  const form = globalThis.MiBusquedaForm;

  const LAPSED = { ok: false, quiet: true, error: "La página cambió mientras se llenaba: pulsa Llenar otra vez." };

  async function fill(onlyEmpty = false) {
    const fields = form.describe();
    const at = form.reading();
    const answer = await chrome.runtime.sendMessage({ type: "fill", fields });
    if (form.reading() !== at) return LAPSED;  // a later reading began meanwhile: this pass and its summary are over
    if (!answer || !answer.ok) {
      const error = answer ? answer.error : "La extensión no respondió.";
      form.panel({ error });
      return { ok: false, error };
    }
    const results = await form.apply(answer.fields, { resume: answer.file, note: answer.note_file }, { onlyEmpty, reading: at });
    if (form.reading() !== at) return LAPSED;  // its numbers were replaced: neither mark nor panel from a lapsed plan
    const filled = results.filter((r) => r.action !== "leave" && r.done);
    const left = results.filter((r) => r.action === "leave" || !r.done)
      .map((r) => (r.action === "leave" ? r : { ...r, note: "No pude llenarlo: hazlo tú." }));
    results.forEach((r) => form.mark(r.id, r.action !== "leave" && r.done));
    const sent = (which) => filled.some((r) => r.action === "file" && r.which === which);
    const upload = sent("resume") ? answer.file : null;
    const noteUpload = sent("note") ? answer.note_file : null;
    const warnings = answer.warnings || [];
    form.panel({ company: answer.company, title: answer.title, filled, left, upload, noteUpload, warnings });
    return { ok: true, filled: filled.length, left: left.length, upload: upload ? upload.name : "",
             noteUpload: noteUpload ? noteUpload.name : "", warnings };
  }

  // Workday shows one step at a time and the person presses Save and Continue:
  // once Llenar has run on the page, each new step fills when it appears.
  let watching = false;
  function watch() {
    if (watching || !/(^|\.)myworkdayjobs\.com$/.test(location.hostname)) return;
    watching = true;
    form.watchSteps(() => fill(true).catch(() => null));
  }

  chrome.runtime.onMessage.addListener((message, sender, reply) => {
    const fromPopup = sender.id === chrome.runtime.id && String(sender.url || "").startsWith(chrome.runtime.getURL(""));
    if (!fromPopup || !form.hasForm()) return false;
    const fail = (error) => reply({ ok: false, error: String(error) });
    if (message.type === "probe") {
      chrome.runtime.sendMessage({ type: "lookup" }).then(reply, fail);
      return true;
    }
    if (message.type === "fill") {
      fill().then((result) => {
        if (result.ok) watch();
        reply(result);
      }, fail);
      return true;
    }
    return false;
  });
})();
