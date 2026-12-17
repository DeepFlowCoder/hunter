// popup.js: pairing, the Llenar button, «Mandar a Hunter», Postular and the Easy Apply copy panel.
// It sends messages to this tab's form (content.js) and to the worker; it never touches the page
// itself, and a LinkedIn tab gets no message at all: the person pastes the job text into the popup,
// and downloads or copies what Hunter prepared only when they press a button.
"use strict";
const $ = (id) => document.getElementById(id);
const NO_FORM = "No veo un formulario de un sistema conocido (Greenhouse, Lever, Ashby, Workable, Workday, Teamtailor, BambooHR o Eightfold) en esta pestaña. Ábrelo (o recarga la página) y vuelve a pulsar el icono.";

const LINKEDIN_HOST = /(^|\.)linkedin\.com$/;
const LOST = "Hunter no contestó a tiempo. Puede que ya esté guardada: míralo en Decidir antes de mandarla otra vez.";

// A reply that never comes (Chrome stops a worker that waits too long) must not leave a button disabled.
async function ask(message) {
  try {
    return await chrome.runtime.sendMessage(message);
  } catch (error) {
    return { ok: false, error: LOST };
  }
}

function say(text, error) {
  $("status").textContent = text || "";
  $("status").className = error ? "err" : "";
}

let pageTab = null;  // set only when this tab is an ordinary https page the person may fill by pressing Llenar
let pageKnown = false;  // that tab is a known system's form whose address matches no role: the picked role goes to the worker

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
let sendPage = null;     // set when «Mandar a Hunter» is for a public page outside LinkedIn (its paste box)
let resultKey = "";      // the role of the result on screen, for Postular

const VERDICTS = { APPLY: ["▲", "APLICAR", ""], CONSIDER: ["●", "CONSIDERAR", "consider"], SKIP: ["✕", "NO PASA", "skip"] };
const OUTCOMES = { "saved": "Guardada en Hunter: la mandaste tú.",
                   "description-added": "Hunter ya la tenía sin descripción: la completé, sin duplicarla.",
                   "already-known": "Hunter ya la tenía con su descripción: la dejé como estaba y ahora aparece como «la mandaste tú».",
                   "already-known-empty": "Hunter ya la tenía, pero sigue sin descripción: cópiala en LinkedIn y pégala aquí." };

function words(text) {
  return (text.trim().match(/\S+/g) || []).length;
}

function countLine() {
  const n = words($("send-text").value);
  $("send-count").textContent = n ? `${n} ${n === 1 ? "palabra" : "palabras"}`
    : sendPage === null ? "0 palabras · sin texto, mando solo el enlace" : "0 palabras · pega aquí el texto de la vacante";
}

async function offerLinkedin(tab) {
  const found = await chrome.runtime.sendMessage({ type: "linkedin-tab", tabId: tab.id });
  if (!found || !found.ok) return false;
  linkedinTab = tab.id;
  const fit = await chrome.runtime.sendMessage({ type: "tab-fit", tabId: tab.id });
  if (fit && fit.ok && fit.easy) return showEasy(fit.easy);
  if (fit && fit.ok && fit.known) return showKnown(fit.known);
  $("send-kind").textContent = "Vacante de LinkedIn";
  $("send-hint").hidden = false;
  $("send-note").hidden = true;
  $("job-id").textContent = found.jobId;
  $("send-title").value = found.title;
  $("send-company").value = found.company;
  $("linkedin").hidden = false;
  $("footer-hint").hidden = true;
  countLine();
  say("");
  return true;
}

// A role Hunter already has: its score and Postular without sending it again (which would mark it «la mandaste tú»).
function showKnown(known) {
  showResult(known);
  say("");
  const decided = known.stage && known.stage !== "Por decidir";  // a role with a stage is no longer for Decidir
  $("result-line").textContent = decided ? `Hunter ya la tiene · ${known.stage}.` : "Hunter ya la tiene.";
  if (decided) $("result-note").textContent = $("result-note").textContent.replace(" Esta se decide en Hunter (Decidir).", "");
  return true;
}

// A LinkedIn job of a role Hunter is preparing: files and text to take, never anything done on LinkedIn.
function showEasy(easy) {
  $("easy").hidden = false;
  $("footer-hint").hidden = true;
  $("easy-job").textContent = `${easy.company} · ${easy.title}${easy.sent ? " (ya la marcaste como enviada)" : ""}`;
  const offer = (id, ok, why) => { $(id).disabled = !ok; $(id).title = ok ? "" : why; };
  offer("easy-cv", easy.cv, easy.cv_reason);
  offer("easy-note", easy.note, easy.note_reason);
  offer("easy-datos", easy.datos, "Llena tus datos en Mis datos.");
  offer("easy-answers", easy.answers > 0, "Todavía no guardaste respuestas.");
  say([easy.cv_reason, easy.note_reason].filter(Boolean).join(" "));
  return true;
}

function showResult(answer) {
  $("linkedin").hidden = true;
  $("send-page").hidden = true;
  $("result").hidden = false;
  resultKey = answer.key || "";
  $("postular-box").hidden = !answer.postular;
  $("same-company").hidden = !answer.same_company;
  $("same-ok").checked = false;
  $("same-text").textContent = answer.same_company || "";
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
  $("result-note").textContent = "Puntaje de reglas" + (answer.reading ? "; el modelo sigue leyendo la descripción y Decidir lo actualizará." : ".")
    + (answer.postular ? "" : " Esta se decide en Hunter (Decidir).");
}

async function start() {
  const { paired } = await chrome.runtime.sendMessage({ type: "status" });
  $("pair").hidden = paired;
  $("unpair").hidden = !paired;
  $("job").hidden = true;
  $("linkedin").hidden = true;
  $("result").hidden = true;
  $("easy").hidden = true;
  $("send-page").hidden = true;
  linkedinTab = null;
  sendPage = null;
  if (!paired) return say("");
  say("Buscando la vacante…");
  pageTab = null;
  $("page").hidden = true;
  const tab = await activeTab();
  if (tab && (await offerLinkedin(tab))) return;
  let onLinkedin = false;
  try {
    onLinkedin = Boolean(tab && LINKEDIN_HOST.test(new URL(tab.url).hostname));
  } catch (error) {
    onLinkedin = false;
  }
  const found = onLinkedin ? { ok: false, error: NO_FORM } : await toForm({ type: "probe" });
  if (!found.ok) {
    await offerPage(found.error);
    // On a page Hunter can read, «no form here» is no error to show: the send (or the known role) is the answer.
    if (await offerSend(tab) && $("status").textContent === NO_FORM) say("");
    return;
  }
  $("job-title").textContent = `${found.company} · ${found.title}`;
  $("job").hidden = false;
  say((found.warnings || []).join(" "), Boolean((found.warnings || []).length));
}

// Any public https page whose address is no role of yours: Hunter can read it as ＋ does.
async function offerSend(tab) {
  const fit = tab ? await chrome.runtime.sendMessage({ type: "tab-fit", tabId: tab.id }) : null;
  if (!fit || !fit.ok || !fit.can_send || fit.match) return false;
  if (fit.known) return showKnown(fit.known);
  sendPage = tab.id;
  $("send-page").hidden = false;
  return true;
}

// A tab with no known form: only look up the roles. Nothing enters the page until Llenar is pressed.
async function offerPage(noForm) {
  const tab = await activeTab();
  const roles = tab ? await chrome.runtime.sendMessage({ type: "page-roles", tabId: tab.id }) : null;
  // refused: the worker will not treat this tab as a page to fill (a known system, not https, LinkedIn), so the probe's own reason stands.
  if (!roles || roles.refused) return say(noForm, true);
  if (!roles.ok) return say(roles.error, true);
  pageTab = tab.id;
  pageKnown = Boolean(roles.known);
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
    : roles.roles.length ? (pageKnown ? "Este formulario no coincide con ninguna vacante de tu lista. Elige la vacante a la que corresponde."
      : "Esta página no es de un sistema conocido. Elige la vacante a la que corresponde.")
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
  const answer = await ask({
    type: sendPage === null ? "linkedin-send" : "page-send", tabId: sendPage === null ? linkedinTab : sendPage,
    title: $("send-title").value, company: $("send-company").value,
    location: $("send-city").value, texto: $("send-text").value });
  $("send").disabled = false;
  if (!answer || !answer.ok) return say((answer && answer.error) || "No se pudo mandar.", true);
  if (answer.outcome === "needs-more") return openPasteBox(answer);  // the page still gives too little: keep the box, say why
  say("");
  showResult(answer);
});

// The paste box for a public page Hunter could not read: what it did find, and why it asks for more.
function openPasteBox(answer) {
  $("send-page").hidden = true;
  $("send-kind").textContent = "Vacante de esta página";
  $("job-id").textContent = "";
  $("send-note").textContent = answer.message;
  $("send-note").hidden = false;
  $("send-hint").hidden = true;
  $("send-title").value = $("send-title").value || answer.found.title;
  $("send-company").value = $("send-company").value || answer.found.company;
  $("send-city").value = $("send-city").value || answer.found.location;
  $("send-text").value = $("send-text").value || answer.found.jd;
  $("linkedin").hidden = false;
  countLine();
  say(answer.message, true);
}

// «Mandar a Hunter» on a public page: Hunter reads it; if it cannot, the paste box opens with what it did find.
$("send-public").addEventListener("click", async () => {
  $("send-public").disabled = true;
  say("Mandando…");
  const answer = await ask({ type: "page-send", tabId: sendPage, title: "", company: "", location: "", texto: "" });
  $("send-public").disabled = false;
  if (!answer || !answer.ok) return say((answer && answer.error) || "No se pudo mandar.", true);
  if (answer.outcome !== "needs-more") {
    say("");
    return showResult(answer);
  }
  openPasteBox(answer);
});

$("postular").addEventListener("click", async () => {
  if (!$("same-company").hidden && !$("same-ok").checked) return say("Marca «Sí, postular también a esta» para seguir.", true);
  $("postular").disabled = true;
  say("Postulando…");
  const answer = await ask({ type: "postular", key: resultKey, misma_empresa: $("same-ok").checked });
  $("postular").disabled = false;
  if (!answer || !answer.ok) return say((answer && answer.error) || "No se pudo postular.", true);
  await start();  // the role is now preparing: the popup offers what fits this tab, such as Llenar
  say(`${answer.message}. Abre su formulario y pulsa el icono para llenarlo.`);
});

// The Easy Apply panel: a file or text Hunter prepared, written only on the press of its button and never read back.
async function take(what, done) {
  say("Un momento…");
  const answer = await ask({ type: "copy", tabId: linkedinTab, what });
  if (!answer || !answer.ok) return say((answer && answer.error) || "No se pudo preparar.", true);
  try {
    await done(answer.easy);
  } catch (error) {
    say("Chrome no me dejó copiar. Vuelve a pulsar el botón con esta ventana al frente.", true);
  }
}

const copyText = (what, message) => take(what, async (answer) => {
  await navigator.clipboard.writeText(answer.text);
  say(message);
});

$("easy-cv").addEventListener("click", () => take("cv", (answer) => {
  const bytes = Uint8Array.from(atob(answer.file.data), (c) => c.charCodeAt(0));
  const link = document.createElement("a");
  link.href = URL.createObjectURL(new Blob([bytes], { type: "application/pdf" }));
  link.download = answer.file.name;
  link.click();
  say(`Descargué ${answer.file.name}. Súbelo tú en la solicitud.`);
}));
$("easy-note").addEventListener("click", () => copyText("nota", "Copié la nota aprobada. Pégala tú (⌘V)."));
$("easy-datos").addEventListener("click", () => copyText("datos", "Copié Mis datos. Pégalos tú (⌘V)."));
$("easy-answers").addEventListener("click", () => copyText("respuestas", "Copié tus respuestas guardadas. Pégalas tú (⌘V)."));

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
  const injected = pageKnown
    ? await chrome.runtime.sendMessage({ type: "pick-role", tabId: pageTab, role: $("page-role").value })
    : await chrome.runtime.sendMessage({ type: "page-fill", tabId: pageTab, role: $("page-role").value });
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
