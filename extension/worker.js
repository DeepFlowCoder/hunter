// worker.js: the only part of the extension that talks to the app, and only on
// 127.0.0.1. The pairing token lives in chrome.storage.local, out of reach of
// the employer's page; the page URL sent to the app comes from Chrome
// (sender.url), never from the page.
"use strict";
const MANIFEST = chrome.runtime.getManifest();
const APP = new URL(MANIFEST.host_permissions[0].replace("/*", "/")).origin;
const HOSTS = new Set(MANIFEST.content_scripts[0].matches.map((m) => new URL(m.replace("/*", "/")).hostname));

function formUrl(url) {
  try {
    const parsed = new URL(url);
    return parsed.protocol === "https:" && HOSTS.has(parsed.hostname) && !/(^|\.)linkedin\.com$/.test(parsed.hostname);
  } catch (error) {
    return false;
  }
}

async function call(path, body) {
  const { token } = await chrome.storage.local.get("token");
  if (!token && path !== "/llenar/emparejar") {
    return { ok: false, error: "Empareja la extensión con tu app: pulsa su icono y escribe el código." };
  }
  let response;
  try {
    response = await fetch(APP + path, {
      method: "POST", credentials: "omit", cache: "no-store", redirect: "error",
      headers: { "Content-Type": "application/json", "X-Prellenado-Token": token || "",
                 "X-Prellenado-Version": MANIFEST.version },
      body: JSON.stringify(body),
    });
  } catch (error) {
    return { ok: false, error: `La app no responde en ${APP}. Ábrela desde su icono y vuelve a intentarlo.` };
  }
  let data = {};
  try {
    data = await response.json();
  } catch (error) {
    data = {};
  }
  if (!response.ok) return { ok: false, error: data.error || `La app respondió ${response.status}.` };
  return { ...data, ok: true };
}

chrome.runtime.onMessage.addListener((message, sender, reply) => {
  if (sender.id !== chrome.runtime.id) return false;
  // Extension pages (the popup) live under our own origin; anything else is a
  // content script in an employer's page and may only look up and fill.
  if (!String(sender.url || "").startsWith(chrome.runtime.getURL(""))) {
    if (!formUrl(sender.url)) {
      reply({ ok: false, error: "Solo lleno formularios de Greenhouse, Lever o Ashby." });
      return false;
    }
    if (message.type === "lookup") {
      call("/llenar/vacante", { url: sender.url }).then(reply);
      return true;
    }
    if (message.type === "fill") {
      call("/llenar/valores", { url: sender.url, fields: message.fields }).then(reply);
      return true;
    }
    return false;
  }
  if (message.type === "status") {
    chrome.storage.local.get("token").then(({ token }) => reply({ paired: Boolean(token) }));
    return true;
  }
  if (message.type === "pair") {
    call("/llenar/emparejar", { code: String(message.code || "") }).then(async (answer) => {
      if (answer.ok && answer.token) await chrome.storage.local.set({ token: answer.token });
      reply({ ok: Boolean(answer.ok && answer.token), error: answer.error });
    });
    return true;
  }
  if (message.type === "unpair") {
    chrome.storage.local.remove("token").then(() => reply({ ok: true }));
    return true;
  }
  return false;
});
