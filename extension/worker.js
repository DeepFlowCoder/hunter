// worker.js: the only part of the extension that talks to the app, and only on
// 127.0.0.1. The pairing token lives in chrome.storage.local, out of reach of
// the employer's page; the page URL sent to the app comes from Chrome
// (sender.url, or chrome.tabs for the tab the popup is on), never from the page.
// Nothing here ever runs on, reads or messages a linkedin.com tab: for LinkedIn only
// the tab's address and title go through chrome.tabs.
"use strict";
const MANIFEST = chrome.runtime.getManifest();
const APP = new URL(MANIFEST.host_permissions[0].replace("/*", "/")).origin;
const HOSTS = MANIFEST.content_scripts[0].matches.map((m) => m.replace(/^https:\/\//, "").replace(/\/.*$/, ""));

// "*.example.com" in the manifest matches any subdomain, never the bare domain.
function listed(host) {
  return HOSTS.some((h) => (h.startsWith("*.") ? host.endsWith(h.slice(1)) : host === h));
}

function formUrl(url) {
  try {
    const parsed = new URL(url);
    return parsed.protocol === "https:" && listed(parsed.hostname) && !/(^|\.)linkedin\.com$/.test(parsed.hostname);
  } catch (error) {
    return false;
  }
}

// A page outside the known systems: ordinary https, never LinkedIn, no port or
// credentials, a real domain name. The app checks the same again.
function pageUrl(url) {
  try {
    const parsed = new URL(url);
    const host = parsed.hostname.replace(/\.$/, "");
    return parsed.protocol === "https:" && !parsed.port && !parsed.username && !parsed.password
      && host.includes(".") && !/^[\d.]+$/.test(host) && !host.includes(":")
      && !/(^|\.)linkedin\.com$/.test(host);
  } catch (error) {
    return false;
  }
}

// A LinkedIn job tab: https, no port or credentials, a /jobs/ path and a job id in the path or in
// currentJobId (the same two places the app reads). The address comes from Chrome's tab, never the page.
const LINKEDIN_HOST = /(^|\.)linkedin\.com$/;
function linkedinJob(url) {
  try {
    const parsed = new URL(url);
    if (parsed.protocol !== "https:" || parsed.port || parsed.username || parsed.password
        || !LINKEDIN_HOST.test(parsed.hostname.replace(/\.$/, "")) || !parsed.pathname.startsWith("/jobs/")) return null;
    const found = /\/jobs\/view\/(?:[^/?#]*-)?(\d{6,})(?:[/?#]|$)/.exec(parsed.pathname + "/")
      || /[?&]currentJobId=(\d{6,})/.exec(parsed.search);
    return found ? found[1] : null;
  } catch (error) {
    return null;
  }
}

// «Puesto | Empresa | LinkedIn» is the only title shape read; anything else leaves the boxes for the person.
function titleParts(title) {
  const found = /^(?:\(\d+\)\s*)?([^|]+?)\s+\|\s+([^|]+?)\s+\|\s+LinkedIn$/.exec(String(title || "").trim());
  return found ? { title: found[1], company: found[2] } : { title: "", company: "" };
}

const NO_JOB = "Abre una vacante de LinkedIn en esta pestaña (su dirección trae el número de la vacante).";

async function linkedinTab(tabId) {
  const tab = await chrome.tabs.get(Number(tabId));
  const jobId = tab && linkedinJob(tab.url);
  return jobId ? { tab, jobId } : null;
}

// Tabs the person pressed Llenar on, kept in session storage because this
// worker can be stopped between the press and the fill.
async function pageTabs() {
  return (await chrome.storage.session.get("pageTabs")).pageTabs || {};
}

async function pressedTab(tabId) {
  const tab = await chrome.tabs.get(Number(tabId));
  if (!tab || !pageUrl(tab.url) || formUrl(tab.url)) return null;
  return tab;
}

// A known system's form the person picked a role for (its address matches none): kept like pageTabs.
async function formRoles() {
  return (await chrome.storage.session.get("formRoles")).formRoles || {};
}

const NO_PAGE = "Solo lleno páginas https que no sean de LinkedIn.";
const NO_SEND = "Solo mando vacantes de LinkedIn o páginas https públicas.";

async function pageSendTab(tabId) {
  const tab = await chrome.tabs.get(Number(tabId));
  return tab && pageUrl(tab.url) ? tab : null;
}

async function inject(message) {
  const tab = await pressedTab(message.tabId);
  if (!tab) return { ok: false, error: NO_PAGE };
  const { token } = await chrome.storage.local.get("token");
  if (!token) return { ok: false, error: "Empareja la extensión con tu app: pulsa su icono y escribe el código." };
  await chrome.scripting.executeScript({ target: { tabId: tab.id }, files: ["form_workday.js", "form.js", "content.js"] });
  const tabs = await pageTabs();
  tabs[tab.id] = { url: tab.url, role: String(message.role || "") };
  await chrome.storage.session.set({ pageTabs: tabs });
  return { ok: true, tabId: tab.id };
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
    if (message.type === "fill" && sender.tab && sender.frameId === 0 && pageUrl(sender.url) && !formUrl(sender.url)) {
      pageTabs().then((tabs) => {
        const pressed = tabs[sender.tab.id];
        if (!pressed || pressed.url.split("#")[0] !== sender.url.split("#")[0]) {
          return reply({ ok: false, error: "Pulsa Llenar en el icono de la extensión para esta página." });
        }
        call("/llenar/valores", { url: sender.url, fields: message.fields, pagina: true, role: pressed.role }).then(reply);
      });
      return true;
    }
    if (!formUrl(sender.url)) {
      reply({ ok: false, error: "Solo lleno formularios de los sistemas que Hunter conoce (nunca LinkedIn)." });
      return false;
    }
    if (message.type === "lookup") {
      call("/llenar/vacante", { url: sender.url }).then(reply);
      return true;
    }
    if (message.type === "fill") {
      formRoles().then((picked) => {
        const mine = sender.tab && picked[sender.tab.id];
        const role = mine && mine.url.split("#")[0] === sender.url.split("#")[0] ? mine.role : "";
        return call("/llenar/valores", { url: sender.url, fields: message.fields, role });
      }).then(reply);
      return true;
    }
    return false;
  }
  if (message.type === "status") {
    chrome.storage.local.get("token").then(({ token }) => reply({ paired: Boolean(token) }));
    return true;
  }
  if (message.type === "linkedin-tab") {
    linkedinTab(message.tabId).then((found) => reply(found
      ? { ok: true, jobId: found.jobId, ...titleParts(found.tab.title) } : { ok: false, error: NO_JOB }),
    () => reply({ ok: false, error: NO_JOB }));
    return true;
  }
  if (message.type === "linkedin-send") {
    linkedinTab(message.tabId).then((found) => (found
      ? call("/llenar/capturar", { url: found.tab.url, title: String(message.title || ""), company: String(message.company || ""),
                                   location: String(message.location || ""), texto: String(message.texto || "") })
      : { ok: false, error: NO_JOB })).then(reply, () => reply({ ok: false, error: NO_JOB }));
    return true;
  }
  if (message.type === "page-roles") {
    // A known system's form that matches no role also gets the list, to pick the role it belongs to.
    chrome.tabs.get(Number(message.tabId)).then((tab) => (tab && pageUrl(tab.url)
      ? call("/llenar/roles", { url: tab.url }).then((answer) => ({ ...answer, known: formUrl(tab.url) }))
      : { ok: false, refused: true, error: NO_PAGE }))
      .then(reply, () => reply({ ok: false, error: NO_PAGE }));
    return true;
  }
  if (message.type === "pick-role") {
    chrome.tabs.get(Number(message.tabId)).then(async (tab) => {
      if (!tab || !formUrl(tab.url)) return { ok: false, error: NO_PAGE };
      const picked = await formRoles();
      picked[tab.id] = { url: tab.url, role: String(message.role || "") };
      await chrome.storage.session.set({ formRoles: picked });
      return { ok: true };
    }).then(reply, () => reply({ ok: false, error: NO_PAGE }));
    return true;
  }
  if (message.type === "tab-fit") {
    // What fits this tab (send, role, picker, Easy Apply copy panel): only the tab's address goes to the app.
    chrome.tabs.get(Number(message.tabId)).then((tab) => (tab && /^https:/.test(String(tab.url || ""))
      ? call("/llenar/pestana", { url: tab.url }) : { ok: true, kind: "none", can_send: false }))
      .then(reply, () => reply({ ok: false, error: NO_PAGE }));
    return true;
  }
  if (message.type === "copy") {
    // The press of a button on a LinkedIn job of a role Hunter prepared: Hunter hands over a file or text.
    linkedinTab(message.tabId).then((found) => (found
      ? call("/llenar/pestana", { url: found.tab.url, copiar: String(message.what || "") }) : { ok: false, error: NO_JOB }))
      .then(reply, () => reply({ ok: false, error: NO_JOB }));
    return true;
  }
  if (message.type === "page-send") {
    pageSendTab(message.tabId).then((tab) => (tab
      ? call("/llenar/capturar", { url: tab.url, title: String(message.title || ""), company: String(message.company || ""),
                                   location: String(message.location || ""), texto: String(message.texto || "") })
      : { ok: false, error: NO_SEND })).then(reply, () => reply({ ok: false, error: NO_SEND }));
    return true;
  }
  if (message.type === "postular") {
    call("/llenar/postular", { key: String(message.key || ""), misma_empresa: message.misma_empresa === true }).then(reply);
    return true;
  }
  if (message.type === "page-fill") {
    inject(message).then(reply, () => reply({ ok: false, error: NO_PAGE }));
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
