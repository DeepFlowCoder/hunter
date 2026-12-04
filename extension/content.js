// content.js: answers only this extension's popup and asks the extension's
// worker (never the page) for values. form.js fills, marks and lists what is
// left for you; nothing here submits the form.
(() => {
  "use strict";
  const form = globalThis.MiBusquedaForm;

  async function fill() {
    const fields = form.describe();
    const answer = await chrome.runtime.sendMessage({ type: "fill", fields });
    if (!answer || !answer.ok) {
      const error = answer ? answer.error : "La extensión no respondió.";
      form.panel({ error });
      return { ok: false, error };
    }
    const results = form.apply(answer.fields, answer.file);
    const filled = results.filter((r) => r.action !== "leave" && r.done);
    const left = results.filter((r) => r.action === "leave" || !r.done)
      .map((r) => (r.action === "leave" ? r : { ...r, note: "No pude llenarlo: hazlo tú." }));
    results.forEach((r) => form.mark(r.id, r.action !== "leave" && r.done));
    const upload = filled.some((r) => r.action === "file") ? answer.file : null;
    const warnings = answer.warnings || [];
    form.panel({ company: answer.company, title: answer.title, filled, left, upload, warnings });
    return { ok: true, filled: filled.length, left: left.length, upload: upload ? upload.name : "", warnings };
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
      fill().then(reply, fail);
      return true;
    }
    return false;
  });
})();
