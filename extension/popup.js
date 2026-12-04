// popup.js: pairing and the Llenar button. It sends messages to this tab's
// form (content.js) and to the worker; it never touches the page itself.
"use strict";
const $ = (id) => document.getElementById(id);
const NO_FORM = "No veo un formulario de Greenhouse, Lever o Ashby en esta pestaña. Ábrelo (o recarga la página) y vuelve a pulsar el icono.";

function say(text, error) {
  $("status").textContent = text || "";
  $("status").className = error ? "err" : "";
}

async function toForm(message) {
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    return (await chrome.tabs.sendMessage(tab.id, message)) || { ok: false, error: NO_FORM };
  } catch (error) {
    return { ok: false, error: NO_FORM };
  }
}

async function start() {
  const { paired } = await chrome.runtime.sendMessage({ type: "status" });
  $("pair").hidden = paired;
  $("unpair").hidden = !paired;
  $("job").hidden = true;
  if (!paired) return say("");
  say("Buscando la vacante…");
  const found = await toForm({ type: "probe" });
  if (!found.ok) return say(found.error, true);
  $("job-title").textContent = `${found.company} · ${found.title}`;
  $("job").hidden = false;
  say((found.warnings || []).join(" "), Boolean((found.warnings || []).length));
}

$("pair-form").addEventListener("submit", async (event) => {
  event.preventDefault();  // the popup's own pairing form, never the employer's
  say("Emparejando…");
  const answer = await chrome.runtime.sendMessage({ type: "pair", code: $("code").value });
  if (!answer.ok) return say(answer.error || "No se pudo emparejar.", true);
  $("code").value = "";
  await start();
});

$("fill").addEventListener("click", async () => {
  $("fill").disabled = true;
  say("Llenando…");
  const result = await toForm({ type: "fill" });
  $("fill").disabled = false;
  if (!result.ok) return say(result.error, true);
  say(`Llené ${result.filled}; te tocan ${result.left}. Revisa la página, resuelve el captcha y pulsa Enviar tú.`);
});

$("unpair").addEventListener("click", async (event) => {
  event.preventDefault();
  await chrome.runtime.sendMessage({ type: "unpair" });
  await start();
});

start();
