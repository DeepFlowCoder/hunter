// entrar_ventana.js: the one place where Hunter types a saved password and presses a sign-in button. It is the body of an async
// function the window's native code runs (callAsyncJavaScript) in the form window's content world, in the top frame only,
// with three arguments: `modo`, `clave` and `cuenta`. The window passes `clave` as an argument, never inside this text, after
// the person's Touch ID, and only when the page's https host is exactly the saved host; the answer below carries no password
// except `proponer`'s, which the window saves before `poner` writes it. Hunter's server hands this text out only from
// portales_ui.Views.entrar, once per page load, for a host the person saved.
//   leer     -> what the page is: entrar, crear, codigo, dos_pasos, captcha, sin_boton or ninguno. It changes nothing.
//   entrar   -> types the password into the one visible password field (and the account into an empty visible user field),
//               presses that form's Sign In once per load, then reports how it ended. It never retries.
//   proponer -> a password that meets the rules the create-account page states; nothing is typed.
//   poner    -> types that password into the two visible password fields of a create-account page and presses nothing.
// A field only robots see (hidden, off screen, aria-hidden, out of the tab order, a honeypot's name) is never filled.
"use strict";
const state = globalThis.HunterEntrar || (globalThis.HunterEntrar = { pressed: false });
const sleep = (ms) => new Promise((done) => setTimeout(done, ms));
const text = (el) => String(el.getAttribute("aria-label") || el.value || el.textContent || "").replace(/\s+/g, " ").trim();
const TRAP = /honey|\bhp[-_]|robot|\bbot\b|leave[-_ ]?blank|do[-_ ]?not[-_ ]?fill|\bwebsite\b|\burl\b|fax/i;
const SIGN_IN = /^(sign[ -]?in|log[ -]?in|iniciar sesi[oó]n|inicia sesi[oó]n|entrar|ingresar|acceder)$/i;
const BAD = /incorrect|invalid|wrong|locked|not (?:recogni[sz]ed|match|found)|try again|incorrecta?|inv[aá]lid|no coincide|bloquead/i;
const CODE_NAME = /otp|one[-_ ]?time|verification|verify[-_ ]?code|c[oó]digo|2fa|mfa|totp|passcode/i;

function shown(el) {
  if (!el || !el.isConnected) return false;
  const box = el.getBoundingClientRect();
  const style = getComputedStyle(el);
  return box.width > 0 && box.height > 0 && style.display !== "none" && style.visibility !== "hidden";
}
// A person-facing field: shown, awake and not set aside for robots.
function usable(el) {
  if (!shown(el) || el.disabled || el.readOnly || el.closest("[aria-hidden='true'], [hidden]")) return false;
  const box = el.getBoundingClientRect();
  const style = getComputedStyle(el);
  if (Number(style.opacity) === 0 || box.right <= 0 || box.bottom <= 0 || box.left >= innerWidth + 1 || box.top >= innerHeight + 5000) return false;
  if (el.tabIndex === -1 || (el.getAttribute("autocomplete") === "off" && TRAP.test(`${el.name} ${el.id} ${el.className}`))) return false;
  return !TRAP.test(`${el.name} ${el.id}`) || el.type === "password";
}
function passwords() { return [...document.querySelectorAll("input[type='password']")].filter(usable); }
function around(pw) { return pw.form || pw.closest("[role='form'], main, section") || document.body; }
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
// The one Sign In of the password's form: a real button when the page has one, else a lone labelled control.
function signInButton(pw) {
  const root = around(pw);
  const found = [...document.querySelectorAll("button, input[type='submit'], input[type='button'], [role='button']")]
    .filter((el) => shown(el) && !el.disabled && SIGN_IN.test(text(el)) && (root === document.body || root.contains(el) || !el.closest("form")));
  const real = found.filter((el) => el.tagName === "BUTTON" || el.tagName === "INPUT");
  if (real.length === 1) return real[0];
  return real.length === 0 && found.length === 1 ? found[0] : null;
}
function describe() {
  if (window !== window.top) return { tipo: "ninguno" };
  if (captchaShown()) return { tipo: "captcha" };
  const pws = passwords();
  if (pws.length === 1) return { tipo: signInButton(pws[0]) ? "entrar" : "sin_boton" };
  if (pws.length === 2) {
    const root = around(pws[0]);
    const mail = userField(root);
    return { tipo: "crear", correo: mail ? mail.value.trim() : "", reglas: rules(pws[0], root) };
  }
  if (pws.length === 0 && codePrompt()) return { tipo: "codigo" };
  if (pws.length === 0 && userField(document.body)) return { tipo: "dos_pasos" };
  return { tipo: "ninguno" };
}

// What the page says about the new password, read from its own attributes and words.
function rules(pw, root) {
  const words = String(root.innerText || "").slice(0, 6000);
  const number = (rx) => { const m = words.match(rx); return m ? Number(m[1]) : 0; };
  const min = Math.max(pw.minLength > 0 ? pw.minLength : 0, number(/(?:at least|minimum(?: of)?|m[ií]nimo(?: de)?|al menos)\s*(\d{1,2})\s*(?:characters?|chars?|caracteres)/i));
  const found = number(/(?:no more than|maximum(?: of)?|at most|m[aá]ximo(?: de)?)\s*(\d{1,3})\s*(?:characters?|chars?|caracteres)/i);
  const max = pw.maxLength > 0 ? Math.min(pw.maxLength, found || Infinity) : found;
  return { min, max, symbol: /special|symbol|s[ií]mbolo|especial|punctuation/i.test(words), pattern: pw.pattern || "" };
}
function random(limit) {
  const box = new Uint32Array(1);
  const top = Math.floor(4294967296 / limit) * limit;
  do { crypto.getRandomValues(box); } while (box[0] >= top);
  return box[0] % limit;
}
function generate(rule) {
  const sets = ["abcdefghijkmnopqrstuvwxyz", "ABCDEFGHJKLMNPQRSTUVWXYZ", "23456789", ...(rule.symbol ? ["!@#$%^&*-_"] : [])];
  let length = Math.max(rule.min || 0, rule.symbol ? 16 : 20);
  if (rule.max) length = Math.min(length, rule.max);
  if (length < sets.length || (rule.max && rule.min > rule.max)) return null;
  for (let attempt = 0; attempt < 50; attempt++) {
    const all = sets.join("");
    const chars = sets.map((set) => set[random(set.length)]);
    while (chars.length < length) chars.push(all[random(all.length)]);
    for (let i = chars.length - 1; i > 0; i--) { const j = random(i + 1); [chars[i], chars[j]] = [chars[j], chars[i]]; }
    const value = chars.join("");
    let good = true;
    if (rule.pattern) { try { good = new RegExp(`^(?:${rule.pattern})$`).test(value); } catch { good = true; } }
    if (good) return value;
  }
  return null;
}
function write(el, value) {
  el.focus();
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, value);
  el.dispatchEvent(new Event("input", { bubbles: true }));
  el.dispatchEvent(new Event("change", { bubbles: true }));
}
const FAILS = { captcha: "captcha", codigo: "codigo", dos_pasos: "dos_pasos", sin_boton: "sin_boton" };

async function enter(key, account) {
  if (state.pressed) return { resultado: "sin_respuesta" };
  const page = describe();
  if (page.tipo !== "entrar") return { resultado: FAILS[page.tipo] || "sin_campo" };
  const pw = passwords()[0];
  const button = signInButton(pw);
  if (!pw || !button || typeof key !== "string" || !key) return { resultado: "sin_campo" };
  const mail = userField(around(pw));
  if (mail && !mail.value.trim() && account) write(mail, String(account));
  write(pw, key);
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
