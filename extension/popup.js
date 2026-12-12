// popup.js: pairing, the Llenar button and «Mandar a Hunter». It sends messages to this tab's
// form (content.js) and to the worker; it never touches the page itself, and on LinkedIn it
// sends nothing to the tab at all: the person pastes the job text into the popup.
"use strict";
const $ = (id) => document.getElementById(id);
const NO_FORM = "No veo un formulario de un sistema conocido (Greenhouse, Lever, Ashby, Workable, Workday, Teamtailor, BambooHR o Eightfold) en esta pestaña. Ábrelo (o recarga la página) y vuelve a pulsar el icono.";

function say(text, error) {
  $("status").textContent = text || "";
  $("status").className = error ? "err" : "";
}

let pageTab = null;  // set only when this tab is an ordinary https page the person may fill by pressing Llenar

async function activeTab() {
  const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
  return tab;
}

async function toForm(message) {
  try {
    const tab = await activeTab();
    return (await chrome.tabs.sendMessage(tab.id, message)) || { ok: false, error: NO_FORM };
  } catch (error) {
    return { ok: false, error: NO_FORM };
  }
}

let linkedinTab = null;  // set only on a LinkedIn job tab, where the popup offers «Mandar a Hunter» and never Llenar

const VERDICTS = { APPLY: ["▲", "APLICAR", ""], CONSIDER: ["●", "CONSIDERAR", "consider"], SKIP: ["✕", "NO PASA", "skip"] };
const OUTCOMES = { "saved": "Guardada en Hunter: la mandaste tú.",
                   "description-added": "Hunter ya la tenía sin descripción: la completé con tu texto, sin duplicarla.",
                   "already-known": "Hunter ya la tenía con su descripción: la dejé como estaba y ahora aparece como «la mandaste tú».",
                   "already-known-empty": "Hunter ya la tenía, pero sigue sin descripción: cópiala en LinkedIn y pégala aquí." };

function words(text) {
  return (text.trim().match(/\S+/g) || []).length;
}

function countLine() {
  const n = words($("send-text").value);
  $("send-count").textContent = n ? `${n} ${n === 1 ? "palabra" : "palabras"}` : "0 palabras · sin texto, mando solo el enlace";
}

async function offerLinkedin(tab) {
  const found = await chrome.runtime.sendMessage({ type: "linkedin-tab", tabId: tab.id });
  if (!found || !found.ok) return false;
  linkedinTab = tab.id;
  $("job-id").textContent = found.jobId;
  $("send-title").value = found.title;
  $("send-company").value = found.company;
  $("linkedin").hidden = false;
  $("footer-hint").hidden = true;
  countLine();
  say("");
  return true;
}

function showResult(answer) {
  $("linkedin").hidden = true;
  $("result").hidden = false;
  $("result-line").textContent = OUTCOMES[answer.outcome === "already-known" && !answer.has_description ? "already-known-empty" : answer.outcome] || "Hunter la recibió.";
  $("result-job").textContent = `${answer.company} · ${answer.title}`;
  $("result-score").hidden = answer.score === null;
  if (answer.score === null) {
    $("result-note").textContent = "Sin descripción todavía: Hunter la busca en la página oficial de la empresa; si no está, queda en «Sin descripción».";
    return;
  }
  const [sign, word, kind] = VERDICTS[answer.verdict] || ["", answer.verdict, "skip"];
  $("result-chip").textContent = `${sign} ${word}`;
  $("result-chip").className = `chip ${kind}`;
  $("result-number").textContent = `${answer.score} de 100`;
  const place = (id, value) => { $(id).style.left = `${Math.max(0, Math.min(100, value))}%`; };
  place("mark-consider", answer.ruler.consider);
  place("mark-apply", answer.ruler.apply);
  place("mark-score", answer.score);
  $("mark-consider-n").textContent = answer.ruler.consider;
  $("mark-apply-n").textContent = answer.ruler.apply;
  $("ruler").setAttribute("aria-label", `Puntaje ${answer.score}; considerar desde ${answer.ruler.consider}, aplicar desde ${answer.ruler.apply}`);
  $("result-note").textContent = "Puntaje de reglas" + (answer.reading ? "; el modelo sigue leyendo la descripción y Decidir lo actualizará." : ".");
}

async function start() {
  const { paired } = await chrome.runtime.sendMessage({ type: "status" });
  $("pair").hidden = paired;
  $("unpair").hidden = !paired;
  $("job").hidden = true;
  $("linkedin").hidden = true;
  $("result").hidden = true;
  linkedinTab = null;
  if (!paired) return say("");
  say("Buscando la vacante…");
  pageTab = null;
  $("page").hidden = true;
  const tab = await activeTab();
  if (tab && (await offerLinkedin(tab))) return;
  const found = await toForm({ type: "probe" });
  if (!found.ok) return offerPage(found.error);
  $("job-title").textContent = `${found.company} · ${found.title}`;
  $("job").hidden = false;
  say((found.warnings || []).join(" "), Boolean((found.warnings || []).length));
}

// A tab with no known form: only look up the roles. Nothing enters the page until Llenar is pressed.
async function offerPage(noForm) {
  const tab = await activeTab();
  const roles = tab ? await chrome.runtime.sendMessage({ type: "page-roles", tabId: tab.id }) : null;
  // refused: the worker will not treat this tab as a page to fill (a known system, not https, LinkedIn), so the probe's own reason stands.
  if (!roles || roles.refused) return say(noForm, true);
  if (!roles.ok) return say(roles.error, true);
  pageTab = tab.id;
  const list = $("page-role");
  list.replaceChildren();
  const match = roles.match;
  for (const role of match ? [match] : roles.roles) {
    const option = document.createElement("option");
    option.value = role.key;
    option.textContent = `${role.company} · ${role.title}`;
    list.append(option);
  }
  list.disabled = Boolean(match);  // the page's own role is the only choice; the list is for pages that match none
  if (match) {
    list.value = match.key;
  } else {
    list.prepend(new Option("Elige la vacante", ""));
    list.value = "";
  }
  $("page").hidden = false;
  $("page-hint").textContent = match ? `Esta página es la vacante ${match.company} · ${match.title}${match.sent ? " (ya la marcaste como enviada)" : ""}.`
    : roles.roles.length ? "Esta página no es de un sistema conocido. Elige la vacante a la que corresponde."
      : "No tienes vacantes en preparación: pulsa Postular en la app primero.";
  say("");
}

$("pair-form").addEventListener("submit", async (event) => {
  event.preventDefault();  // the popup's own pairing form, never the employer's
  say("Emparejando…");
  const answer = await chrome.runtime.sendMessage({ type: "pair", code: $("code").value });
  if (!answer.ok) return say(answer.error || "No se pudo emparejar.", true);
  $("code").value = "";
  await start();
});

$("send-text").addEventListener("input", countLine);

$("send-form").addEventListener("submit", async (event) => {
  event.preventDefault();  // the popup's own form
  if (!$("send-title").value.trim() || !$("send-company").value.trim()) {
    return say("Escribe el puesto y la empresa tal como aparecen en la vacante.", true);
  }
  $("send").disabled = true;
  say("Mandando…");
  const answer = await chrome.runtime.sendMessage({
    type: "linkedin-send", tabId: linkedinTab, title: $("send-title").value, company: $("send-company").value,
    location: $("send-city").value, texto: $("send-text").value });
  $("send").disabled = false;
  if (!answer || !answer.ok) return say((answer && answer.error) || "No se pudo mandar.", true);
  say("");
  showResult(answer);
});

$("fill").addEventListener("click", async () => {
  $("fill").disabled = true;
  say("Llenando…");
  const result = await toForm({ type: "fill" });
  $("fill").disabled = false;
  if (!result.ok) return say(result.error, true);
  say(`Llené ${result.filled}; te tocan ${result.left}. Revisa la página, resuelve el captcha y pulsa Enviar tú.`);
});

$("fill-page").addEventListener("click", async () => {
  if (!$("page-role").value) return say("Elige primero la vacante de la lista.", true);
  $("fill-page").disabled = true;
  say("Llenando…");
  const injected = await chrome.runtime.sendMessage({ type: "page-fill", tabId: pageTab, role: $("page-role").value });
  const result = injected.ok ? await toForm({ type: "fill" }) : injected;
  $("fill-page").disabled = false;
  if (!result.ok) return say(result.error, true);
  say(`Llené ${result.filled}; te tocan ${result.left}. Revisa la página, resuelve el captcha y pulsa Enviar tú.`);
});

$("unpair").addEventListener("click", async (event) => {
  event.preventDefault();
  await chrome.runtime.sendMessage({ type: "unpair" });
  await start();
});

start();
