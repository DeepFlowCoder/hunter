// entrar_ventana.js: the one place where Hunter types a saved password and presses a sign-in button. It is the body of an async
// function the window's native code runs (callAsyncJavaScript) in the form window's content world, in the top frame only,
// with three arguments: `modo`, `clave` and `cuenta`. The window passes `clave` as an argument, never inside this text, after
// the person's Touch ID, and only when the page's https host is exactly the saved host; the answer below carries no password
// except `proponer`'s, which the window saves before `poner` writes it. Hunter's server hands this text out from
// portales_ui.Views.entrar, but the window runs it only when its SHA-256 is the one pinned in tooling/ventana/Portales.swift
// (tests/test_portales.py ties them), in a content world of its own that no other script shares.
//   leer     -> what the page is: entrar, crear, codigo, dos_pasos, captcha, error, sin_boton or ninguno. It changes nothing.
//   entrar   -> types the password into the one visible password field (and the account into an empty visible user field),
//               presses that form's Sign In once per load, then reports how it ended. It never retries.
//   proponer -> a password that meets the rules the create-account page states; nothing is typed.
//   poner    -> types that password into the two visible password fields of a create-account page and presses nothing.
// A field only robots see (hidden, off screen, aria-hidden, out of the tab order, a honeypot's name) is never filled.
"use strict";
const state = globalThis.HunterEntrar || (globalThis.HunterEntrar = { pressed: false });
const sleep = (ms) => new Promise((done) => setTimeout(done, ms));
const text = (el) => String(el.getAttribute("aria-label") || el.value || el.textContent || "").replace(/\s+/g, " ").trim();
// The words the rest of Hunter uses for a field only robots see (extension/form.js ROBOTS, tooling/respuestas_datos.py).
const ROBOTS = /\bfor\s+robots?\s+only\b|\brobots?\s+only\b|\b(?:this|the)\s+(?:input|field)\s+is\s+for\s+robots?\b|\bif\s+you(?:'|\u2019)?re\s+(?:a\s+)?human\b/i;
const TRAP = /honey|\bhp[-_]|robot|\bbot\b|leave[-_ ]?blank|do[-_ ]?not[-_ ]?fill|\bwebsite\b|\burl\b|fax/i;
const SIGN_IN = /^(sign[ -]?in|log[ -]?in|iniciar sesi[oó]n|inicia sesi[oó]n|entrar|ingresar|acceder)$/i;
const CREATE = /^(create (?:an )?account|crear (?:una )?cuenta|register|sign[ -]?up|registrarse)$/i;
const CHANGING = /current password|old password|change password|contrase[ñn]a actual|cambiar (?:la )?contrase[ñn]a/i;
const BAD = /incorrect|invalid|wrong|locked|not (?:recogni[sz]ed|match|found)|try again|incorrecta?|inv[aá]lid|no coincide|bloquead/i;
const CODE_NAME = /otp|one[-_ ]?time|verification|verify[-_ ]?code|c[oó]digo|2fa|mfa|totp|passcode/i;
const SYMBOLS = "!@#$%^&*-_";

function shown(el) {
  if (!el || !el.isConnected) return false;
  const box = el.getBoundingClientRect();
  const style = getComputedStyle(el);
  return box.width > 0 && box.height > 0 && style.display !== "none" && style.visibility !== "hidden";
}
// A person-facing field: shown, awake, with no hidden, transparent or inert ancestor, and not set aside for robots by its
// name, its label or the words around it.
function usable(el) {
  if (!shown(el) || el.disabled || el.readOnly || el.tabIndex === -1) return false;
  for (let node = el; node && node !== document.documentElement; node = node.parentElement) {
    const style = getComputedStyle(node);
    if (node.hidden || node.inert || node.getAttribute("aria-hidden") === "true" || style.display === "none"
      || style.visibility === "hidden" || Number(style.opacity) === 0) return false;
  }
  const box = el.getBoundingClientRect();
  if (box.right <= 0 || box.bottom <= 0 || box.left >= innerWidth + 1 || box.top >= innerHeight + 5000) return false;
  const labels = [...(el.labels || [])].map((l) => l.textContent).join(" ");
  const near = `${labels} ${el.getAttribute("aria-label") || ""} ${el.placeholder || ""} ${el.parentElement ? el.parentElement.textContent.slice(0, 200) : ""}`;
  return !TRAP.test(`${el.name} ${el.id} ${el.className}`) && !ROBOTS.test(near);
}
function passwords() { return [...document.querySelectorAll("input[type='password']")].filter(usable); }
function around(pw) { return pw.form || pw.closest("[role='form'], main, section") || pw.parentElement; }
function userField(root) {
  const fields = [...root.querySelectorAll("input")].filter((el) => ["text", "email", "tel", ""].includes(el.type) && usable(el));
  return fields.find((el) => /username|email/i.test(el.autocomplete) || /user|email|correo|login/i.test(`${el.name} ${el.id}`)) || null;
}
function captchaShown() {
  const found = document.querySelectorAll("iframe[src*='recaptcha'], iframe[src*='hcaptcha'], iframe[src*='turnstile'], iframe[src*='arkoselabs'], iframe[src*='funcaptcha'], .g-recaptcha, .h-captcha, .cf-turnstile");
  return [...found].some((el) => {
    const box = el.getBoundingClientRect();
    return shown(el) && !el.closest(".grecaptcha-badge") && box.width >= 100 && box.height >= 50;
  });
}
function codePrompt() {
  return [...document.querySelectorAll("input")].some((el) => usable(el) && el.type !== "password"
    && (el.autocomplete === "one-time-code" || CODE_NAME.test(`${el.name} ${el.id} ${el.getAttribute("aria-label") || ""}`)));
}
function errorShown() {
  const boxes = document.querySelectorAll("[role='alert'], [aria-live='assertive'], [data-automation-id='errorMessage'], [data-automation-id='errorBanner']");
  return [...boxes].some((el) => shown(el) && BAD.test(el.textContent || ""));
}
// Where a form sends what it holds: this page's own origin (the window runs this script only on an https page of the saved
// host), with no credentials in the address.
function ownTarget(address) {
  try {
    const url = new URL(address, document.baseURI);
    return url.protocol === location.protocol && !url.username && !url.password && url.hostname === location.hostname && url.port === location.port;
  } catch { return false; }
}
// Where this control would really send the form: the method and the address the browser resolves (base tag, formaction and
// formmethod included), each checked on its own: explicit POST, to this page's own origin.
function sendsHere(el) {
  const form = el.form || el;
  const method = el.hasAttribute("formmethod") ? el.getAttribute("formmethod") : form.getAttribute("method");
  const target = el.hasAttribute("formaction") ? el.getAttribute("formaction") : form.getAttribute("action");
  return String(method || "get").trim().toLowerCase() === "post" && ownTarget(target || location.href);
}
// The one Sign In of the password's own form: a real button of that very form, usable, labelled Sign In, sending by POST only to
// this portal. A page with no form, or a button of another form or outside it, has none.
function signInButton(pw) {
  const form = pw.form;
  if (!form || !sendsHere(form)) return null;
  const found = [...form.querySelectorAll("button, input[type='submit'], input[type='button']")]
    .filter((el) => el.form === form && shown(el) && !el.disabled && SIGN_IN.test(text(el)));
  return found.length === 1 && sendsHere(found[0]) ? found[0] : null;
}
// One create-account form: two new-password fields of the same form or section, the email it is for, no sign of a
// password change and, unless both fields say they are new passwords, a visible Create Account button.
function createPair(pws) {
  const form = pws[0]?.form;
  if (pws.length !== 2 || !form || pws[1].form !== form || String(form.method).toLowerCase() !== "post" || !ownTarget(form.getAttribute("action") || location.href)) return null;
  const root = around(pws[0]);
  if (!root.contains(pws[1]) || pws.some((pw) => pw.autocomplete === "current-password") || CHANGING.test(String(document.body.innerText || "").slice(0, 6000))) return null;
  const mail = userField(root);
  const marked = pws.every((pw) => pw.autocomplete === "new-password");
  const creates = [...form.querySelectorAll("button, input[type='submit']")].filter((el) => shown(el) && CREATE.test(text(el)));
  if (creates.some((el) => el.form !== form || !sendsHere(el))) return null;
  return mail && mail.form === form && (marked || creates.length) ? { root, mail } : null;
}
function describe() {
  if (window !== window.top) return { tipo: "ninguno" };
  if (captchaShown()) return { tipo: "captcha" };
  const pws = passwords();
  if (codePrompt()) return { tipo: "codigo" };
  if (pws.length && errorShown()) return { tipo: "error" };
  if (pws.length === 1) return { tipo: signInButton(pws[0]) ? "entrar" : "sin_boton" };
  if (pws.length === 2) {
    const pair = createPair(pws);
    return pair ? { tipo: "crear", correo: pair.mail.value.trim(), reglas: rules(pws, pair.root) } : { tipo: "ninguno" };
  }
  if (pws.length === 0 && userField(document.body)) return { tipo: "dos_pasos" };
  return { tipo: "ninguno" };
}

// What the page says about the new password, read from the attributes of both fields and its own words; a number the
// page gives that no reasonable password could meet makes the rule unusable.
function rules(pws, root) {
  const words = String(root.innerText || "").slice(0, 6000);
  const number = (rx) => { const m = words.match(rx); return m ? Number(m[1]) : 0; };
  const min = Math.max(...pws.map((pw) => (pw.minLength > 0 ? pw.minLength : 0)),
    number(/(?:at least|minimum(?: of)?|m[ií]nimo(?: de)?|al menos)\s*(\d{1,3})\s*(?:characters?|chars?|caracteres)/i));
  const said = number(/(?:no more than|maximum(?: of)?|at most|m[aá]ximo(?: de)?)\s*(\d{1,3})\s*(?:characters?|chars?|caracteres)/i);
  const max = Math.min(...pws.map((pw) => (pw.maxLength > 0 ? pw.maxLength : Infinity)), said || Infinity);
  const allowed = words.match(/(?:allowed|permitid[oa]s?|accepted)[^\n:]{0,40}:\s*(\S+)/i);
  const symbols = allowed ? [...SYMBOLS].filter((c) => allowed[1].includes(c)).join("") : SYMBOLS;
  return { min, max: Number.isFinite(max) ? max : 0, symbol: /special|symbol|s[ií]mbolo|especial|punctuation/i.test(words), symbols,
    patterns: pws.map((pw) => pw.pattern).filter(Boolean) };
}
function random(limit) {
  const box = new Uint32Array(1);
  const top = Math.floor(4294967296 / limit) * limit;
  do { crypto.getRandomValues(box); } while (box[0] >= top);
  return box[0] % limit;
}
function generate(rule) {
  const sets = ["abcdefghijkmnopqrstuvwxyz", "ABCDEFGHJKLMNPQRSTUVWXYZ", "23456789"];
  if (rule.symbol) { if (!rule.symbols) return null; sets.push(rule.symbols); }
  if (rule.min > 64 || (rule.max && (rule.max < 8 || rule.min > rule.max))) return null;
  let length = Math.max(rule.min || 0, rule.symbol ? 16 : 20);
  if (rule.max) length = Math.min(length, rule.max);
  if (length < sets.length) return null;
  let checks;
  try { checks = rule.patterns.map((p) => new RegExp(`^(?:${p})$`, "v")); } catch {
    try { checks = rule.patterns.map((p) => new RegExp(`^(?:${p})$`, "u")); } catch { return null; }  // a pattern it cannot read: abstain
  }
  for (let attempt = 0; attempt < 50; attempt++) {
    const all = sets.join("");
    const chars = sets.map((set) => set[random(set.length)]);
    while (chars.length < length) chars.push(all[random(all.length)]);
    for (let i = chars.length - 1; i > 0; i--) { const j = random(i + 1); [chars[i], chars[j]] = [chars[j], chars[i]]; }
    const value = chars.join("");
    if (checks.every((rx) => rx.test(value))) return value;
  }
  return null;
}
function write(el, value) {
  el.focus();
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, value);
  el.dispatchEvent(new Event("input", { bubbles: true }));
  el.dispatchEvent(new Event("change", { bubbles: true }));
}
const FAILS = { captcha: "captcha", codigo: "codigo", dos_pasos: "dos_pasos", sin_boton: "sin_boton", error: "error" };

async function enter(key, account) {
  if (state.pressed) return { resultado: "sin_respuesta" };
  const page = describe();
  if (page.tipo !== "entrar") return { resultado: FAILS[page.tipo] || "sin_campo" };
  const pw = passwords()[0];
  const button = signInButton(pw);
  if (!pw || !button || typeof key !== "string" || !key) return { resultado: "sin_campo" };
  const mail = userField(pw.form);
  // A page that already shows another email, or one the person started typing, is theirs: nothing is typed or pressed.
  if (mail && mail.value.trim() && mail.value.trim().toLowerCase() !== String(account || "").toLowerCase()) return { resultado: "otra_cuenta" };
  if (mail && !mail.value.trim() && account) write(mail, String(account));
  write(pw, key);
  // The page may have reacted to what was typed: the same single Sign In of the same form, or nothing is pressed.
  if (!usable(pw) || signInButton(pw) !== button || (mail && (!usable(mail) || mail.form !== pw.form || mail.value.trim().toLowerCase() !== String(account || "").toLowerCase()))) {
    return { resultado: "sin_pulsar" };  // the password already reached its field: it is said so
  }
  state.pressed = true;
  button.click();
  for (let step = 0; step < 60; step++) {
    await sleep(250);
    if (captchaShown()) return { resultado: "captcha" };
    if (codePrompt()) return { resultado: "codigo" };
    if (errorShown()) return { resultado: "error" };
    if (!pw.isConnected || !usable(pw)) return { resultado: "entro" };
  }
  return { resultado: "sin_respuesta" };
}

if (modo === "leer") return describe();
if (modo === "entrar") return await enter(clave, cuenta);
if (modo === "proponer") {
  const page = describe();
  if (page.tipo !== "crear") return { resultado: "no_creada" };
  const value = generate(page.reglas);
  return value ? { resultado: "propuesta", clave: value, cuenta: page.correo } : { resultado: "no_creada" };
}
if (modo === "poner") {
  const pws = passwords();
  if (describe().tipo !== "crear" || pws.length !== 2 || typeof clave !== "string" || !clave) return { resultado: "no_creada" };
  for (const pw of pws) write(pw, clave);
  return { resultado: "creada" };
}
return { resultado: "sin_campo" };
