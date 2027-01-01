// entrar_ventana.js: the one place where Hunter types a saved password and presses a sign-in button. It is the body of an async
// function the window's native code runs (callAsyncJavaScript) in the form window's content world, in the top frame only,
// with three arguments: `modo`, `clave` and `cuenta`. The window passes `clave` as an argument, never inside this text, after
// the person's Touch ID, and only when the page's https host is exactly the saved host; the answer below carries no password
// except `proponer`'s, which the window saves before `poner` writes it. Hunter's server hands this text out from
// portales_ui.Views.entrar, but the window runs it only when its SHA-256 is the one pinned in tooling/ventana/Portales.swift
// (tests/test_enviar_estatico.py ties them), in a content world of its own that no other script shares.
//   leer     -> what the page is: entrar, crear, codigo, dos_pasos, cuenta_incierta, captcha, error, sin_boton or ninguno. It changes nothing.
//   entrar   -> types the password into the one visible password field (and the account into an empty visible user field),
//               presses that form's Sign In once per load, then reports how it ended. It never retries.
//   proponer -> a password that meets the rules the create-account page states; nothing is typed.
//   poner    -> types that password into the two visible password fields of a create-account page and presses nothing.
// A field only robots see (hidden, off screen, aria-hidden, out of the tab order, a honeypot's name) is never filled.
"use strict";
const state = globalThis.HunterEntrar || (globalThis.HunterEntrar = { pressed: false });
const sleep = (ms) => new Promise((done) => setTimeout(done, ms));
// What a control announces, only where it is unambiguous: a button's rendered text, or the explicit value of a submit or plain button
// input. A control named through aria-labelledby, an image button, an input with no value of its own (the browser's default label) or
// an aria-label that contradicts the shown words has no label Hunter trusts: nothing, so the action stays the person's.
const norm = (s) => String(s || "").replace(/\s+/g, " ").trim();
const text = (el) => {
  if (el.hasAttribute("aria-labelledby")) return "";
  if (el.tagName === "INPUT" && (!["submit", "button"].includes(el.type) || !el.hasAttribute("value"))) return "";
  const shownText = norm(el.tagName === "INPUT" ? el.value : (el.innerText ?? el.textContent));
  const aria = norm(el.getAttribute("aria-label"));
  return aria && shownText && aria.toLowerCase() !== shownText.toLowerCase() ? "" : aria || shownText;
};
// The words the rest of Hunter uses for a field only robots see (extension/form.js ROBOTS, tooling/respuestas_datos.py).
const ROBOTS = /\bfor\s+robots?\s+only\b|\brobots?\s+only\b|\b(?:this|the)\s+(?:input|field)\s+is\s+for\s+robots?\b|\bif\s+you(?:'|\u2019)?re\s+(?:a\s+)?human\b/i;
const TRAP = /honey|\bhp[-_]|robot|\bbot\b|leave[-_ ]?blank|do[-_ ]?not[-_ ]?fill|\bwebsite\b|\burl\b|fax/i;
const SIGN_IN = /^(sign[ -]?in|log[ -]?in|iniciar sesi[oó]n|inicia sesi[oó]n|entrar|ingresar|acceder)$/i;
const CREATE = /^(create (?:an )?account|crear (?:una )?cuenta|register|sign[ -]?up|registrarse)$/i;
const CHANGING = /current password|old password|change password|contrase[ñn]a actual|cambiar (?:la )?contrase[ñn]a/i;
const BAD = /incorrect|invalid|wrong|locked|not (?:recogni[sz]ed|match|found)|try again|incorrecta?|inv[aá]lid|no coincide|bloquead/i;
const CODE_NAME = /otp|one[-_ ]?time|verification|verify[-_ ]?code|c[oó]digo|2fa|mfa|totp|passcode/i;
// A postal, area or promotional code is no authentication code.
const NOT_AUTH = /postal|zip|post[-_ ]?code|area|country|promo|coupon|referral/i;
const authCode = (name) => CODE_NAME.test(name) && !NOT_AUTH.test(name);
const SYMBOLS = "!@#$%^&*-_";
// Conditions the page announces that Hunter does not check in a candidate: prohibitions, repetitions, things it may not contain
// and counts above one of a kind. A page that states any of them gets no password from Hunter.
const UNCHECKED = /length[^.\n]{0,30}\d|\d+\s*(?:[-–—]|to|a)\s*\d+\s*(?:characters?|chars?|caracteres)|exactly|exactamente|between|entre \d|only|solo|solamente|start with|end with|begin|empiez|termin|unique|different|previous|last \d|spaces?|must not|should not|cannot|can't|can not|may not|not (?:contain|include|use|start|end|be the|match)|no (?:more than|two|repeat|consecutive)|consecutive|repeated|repeating|sequen|dictionary|common (?:word|password)|same as|no debe|no puede|(?:at least|minimum(?: of)?|al menos|m[ií]nimo(?: de)?)\s*(?:[2-9]|\d{2,}|two|three|four|five|dos|tres|cuatro|cinco)\s*(?:digits?|numbers?|numerals?|upper|lower|letters?|special|symbols?|d[ií]gitos|n[uú]meros|may[uú]sculas?|min[uú]sculas?|s[ií]mbolos?)/i;

function shown(el) {
  if (!el || !el.isConnected) return false;
  const box = el.getBoundingClientRect();
  const style = getComputedStyle(el);
  return box.width > 0 && box.height > 0 && style.display !== "none" && style.visibility !== "hidden";
}
// Whether an element holds a component whose inside this script does not read (an open shadow tree or a slot): what the person sees
// there cannot be attributed, so whatever depends on those words abstains.
function opaque(el) {
  return el.tagName === "SLOT" || !!el.shadowRoot || [...el.querySelectorAll("*")].some((node) => node.tagName === "SLOT" || node.shadowRoot);
}
// A field a person could see: shown, with no hidden, transparent or inert ancestor. Whether a challenge is on show is decided on this
// alone, so a code field is a challenge even when Hunter could not type into it or cannot read its words.
function visible(el) {
  if (!shown(el)) return false;
  for (let node = el; node && node !== document.documentElement; node = node.parentElement) {
    const style = getComputedStyle(node);
    if (node.hidden || node.inert || node.getAttribute("aria-hidden") === "true" || style.display === "none"
      || style.visibility === "hidden" || Number(style.opacity) === 0) return false;
  }
  const box = el.getBoundingClientRect();
  return !(box.right <= 0 || box.bottom <= 0 || box.left >= innerWidth + 1 || box.top >= innerHeight + 5000);
}
// Whether the words that say what a field is for cannot be verified here: a label reference that does not resolve, a label a
// component shows, a field a component presents or slots in.
function unreadable(el) {
  const labelNodes = [...(el.labels || [])];
  const ids = ["aria-labelledby", "aria-describedby"].flatMap((name) => String(el.getAttribute(name) || "").split(/\s+/).filter(Boolean));
  const linkedNodes = ids.map((id) => document.getElementById(id));
  if (linkedNodes.some((node) => !node) || el.getRootNode() !== document || el.assignedSlot || [...labelNodes, ...linkedNodes].some(opaque)) return true;
  for (let node = el.parentElement; node; node = node.parentElement) if (node.shadowRoot) return true;
  return false;
}
// The terms an autocomplete attribute holds: enough to stop at a declared code, never to authorize anything.
function purposes(el) { return String(el.getAttribute("autocomplete") || "").toLowerCase().split(/\s+/).filter(Boolean); }
// The one field purpose a valid declaration names, in the order HTML gives it (optional section, optional shipping/billing, the
// purpose, optional webauthn last); a declaration out of order, repeated or mixed names none.
function purpose(el) {
  const terms = purposes(el);
  if (/^section-/.test(terms[0] || "")) terms.shift();
  if (terms[0] === "shipping" || terms[0] === "billing") terms.shift();
  if (terms.length === 2 && terms[1] === "webauthn") terms.pop();
  // on/off only switch the browser's autofill: they say nothing about what the field is.
  return terms.length === 1 && !/^section-/.test(terms[0]) && !["shipping", "billing", "webauthn", "on", "off"].includes(terms[0]) ? terms[0] : "";
}
// A field Hunter may write into: visible, awake, readable and not set aside for robots by its name, its label or the words around it.
function usable(el) {
  return visible(el) && !el.matches(":disabled") && !el.readOnly && el.tabIndex !== -1 && !unreadable(el) && !decoy(el);
}
// A field the page itself names as meant for robots (or a trap by its name): never the person's account, never filled.
function decoy(el) {
  const labels = [...(el.labels || [])].map((l) => l.textContent).join(" ");
  const linked = ["aria-labelledby", "aria-describedby"].flatMap((name) => String(el.getAttribute(name) || "").split(/\s+/).filter(Boolean))
    .map((id) => { const node = document.getElementById(id); return node ? node.textContent : ""; }).join(" ");
  const near = `${labels} ${linked} ${el.getAttribute("aria-label") || ""} ${el.placeholder || ""} ${el.parentElement ? el.parentElement.textContent.slice(0, 200) : ""}`;
  return TRAP.test(`${el.name} ${el.id} ${el.className}`) || ROBOTS.test(near);
}
function passwords() { return [...document.querySelectorAll("input[type='password']")].filter((el) => !purposes(el).includes("one-time-code") && usable(el)); }
// The email field of a form: a field of that form (`form.elements` also holds fields attached from outside the tag through form=, which belong to it).
function accountFields(form) {
  // The identity is read from the fields a person sees, editable or not: a visible account that Hunter may not write into is still the
  // account, and choosing another field beside it is the person's. A field that declares username or email is the account; only
  // when none does, the fields that declare no purpose and look like one (a name hint or the email type) are the candidates.
  const fields = [...form.elements].filter((el) => el.tagName === "INPUT" && el.form === form && ["text", "email", "tel", ""].includes(el.type) && visible(el) && !decoy(el));
  const declared = fields.filter((el) => ["username", "email"].includes(purpose(el)));
  return declared.length ? declared : fields.filter((el) => !purpose(el) && (el.type === "email" || /user|email|correo|login/i.test(`${el.name} ${el.id}`)));
}
function userField(form) {
  const found = accountFields(form);
  return found.length === 1 && usable(found[0]) ? found[0] : null;
}
function captchaShown() {
  const found = document.querySelectorAll("iframe[src*='recaptcha'], iframe[src*='hcaptcha'], iframe[src*='turnstile'], iframe[src*='arkoselabs'], iframe[src*='funcaptcha'], .g-recaptcha, .h-captcha, .cf-turnstile");
  return [...found].some((el) => {
    const box = el.getBoundingClientRect();
    return shown(el) && !el.closest(".grecaptcha-badge") && box.width >= 100 && box.height >= 50;
  });
}
function codePrompt() {
  return [...document.querySelectorAll("input")].some((el) => visible(el) && (purposes(el).includes("one-time-code")
    || (el.type !== "password" && authCode(`${el.name} ${el.id} ${el.getAttribute("aria-label") || ""}`))));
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
  const method = el !== form && el.hasAttribute("formmethod") ? el.formMethod : form.method;
  const target = el !== form && el.hasAttribute("formaction") ? el.formAction : form.action;
  return method === "post" && ownTarget(target);
}
// The one Sign In of the password's own form: a real button of that very form, usable, labelled Sign In, sending by POST only to
// this portal. A page with no form, or a button of another form or outside it, has none.
function signInButton(pw) {
  const form = pw.form;
  if (!form || !sendsHere(form)) return null;
  const found = [...form.elements]  // also the buttons attached to it from outside the tag
    .filter((el) => (el.tagName === "BUTTON" ? el.type !== "reset" : (el.tagName === "INPUT" && ["submit", "button"].includes(el.type))) && el.form === form
      && visible(el) && !el.matches(":disabled") && SIGN_IN.test(text(el)));
  return found.length === 1 && sendsHere(found[0]) ? found[0] : null;
}
// One create-account form: two new-password fields of the same POST form (a page with no such form leaves it to the person),
// the email field of that form, no sign of a password change and, unless both fields say they are new passwords, a visible
// Create Account button that sends by POST to this portal.
function createPair(pws) {
  const form = pws[0]?.form;
  if (pws.length !== 2 || !form || pws[1].form !== form || !sendsHere(form)) return null;
  const root = form;
  if (!root.contains(pws[1]) || pws.some((pw) => purposes(pw).includes("current-password")) || CHANGING.test(String(document.body.innerText || "").slice(0, 6000))) return null;
  const mail = userField(form);
  const marked = pws.every((pw) => purpose(pw) === "new-password");
  // Every control of the form that could send it (whatever it says) must send to this portal, and at least one must exist.
  // `form.elements` leaves out image buttons, which also send the form: they are added from the document.
  const senders = [...form.elements, ...document.querySelectorAll("input[type=image]")].filter((el) => el.form === form
    && ((el.tagName === "BUTTON" && el.type !== "button" && el.type !== "reset") || (el.tagName === "INPUT" && ["submit", "image"].includes(el.type))));
  if (!senders.length || senders.some((el) => !sendsHere(el))) return null;
  const creates = senders.filter((el) => visible(el) && !el.matches(":disabled") && CREATE.test(text(el)));
  return mail && mail.form === form && (marked || creates.length) ? { root, mail } : null;
}
function describe() {
  if (window !== window.top) return { tipo: "ninguno" };
  if (captchaShown()) return { tipo: "captcha" };
  const pws = passwords();
  if (codePrompt()) return { tipo: "codigo" };
  // A sign-in field whose words cannot be verified is not an absent field: the whole sign-in is the person's, whichever other field is readable.
  const signForms = new Set(pws.map((el) => el.form).filter(Boolean));
  const accountLike = (el) => ["text", "email", "tel", ""].includes(el.type) && (el.type === "email" || ["username", "email"].includes(purpose(el)) || /user|email|correo|login/i.test(`${el.name} ${el.id}`));
  // Only the form of the sign-in's own usable password can put it in doubt: an unreadable field of another form (a newsletter's) is none of its business.
  const passwordDoubt = [...document.querySelectorAll("input")].some((el) => el.type === "password" && visible(el) && unreadable(el));
  const accountDoubt = [...document.querySelectorAll("input")].some((el) => el.form && signForms.has(el.form) && visible(el) && unreadable(el) && accountLike(el));
  const doubt = passwordDoubt || accountDoubt;
  if ((pws.length || doubt) && errorShown()) return { tipo: "error" };
  // An email field of the sign-in that cannot be identified gets its line; an unreadable password field stays the person's, quietly.
  if (accountDoubt) return { tipo: "cuenta_incierta" };
  if (doubt) return { tipo: "ninguno" };
  // A password field whose form shows no email field is the later step of a sign-in by stages: it is the person's.
  if (pws.length === 1 && pws[0].form && !userField(pws[0].form)) return { tipo: accountFields(pws[0].form).length ? "cuenta_incierta" : "dos_pasos" };
  if (pws.length === 1) return { tipo: signInButton(pws[0]) ? "entrar" : "sin_boton" };
  if (pws.length === 2) {
    const pair = createPair(pws);
    return pair ? { tipo: "crear", correo: pair.mail.value.trim(), reglas: rules(pws, pair.root) } : { tipo: "ninguno" };
  }
  // A password field that is on show but cannot be typed into is no proof of a first step: only a page with no password field at all is one.
  const passwordShown = [...document.querySelectorAll("input")].some((el) => el.type === "password" && visible(el));
  if (pws.length === 0 && !passwordShown && [...document.forms].some((form) => accountFields(form).length)) return { tipo: "dos_pasos" };
  return { tipo: "ninguno" };
}

// What the page says about the new password, read from the attributes of both fields and its own words; a number the
// page gives that no reasonable password could meet makes the rule unusable.
// Every sentence of the form that states a requirement must be wholly explained by what Hunter checks: a length, a maximum, one
// of each kind of character and the symbols allowed. What is left of such a sentence once those are taken out (a «tilde», a
// «vowel», anything else) is a condition Hunter cannot verify, and a page that states one gets no password from Hunter.
const CUE = /\b(?:must|should|need|needs|required?|requires|requirements?|include|includes|contain|contains|debe|debes|necesita|requiere|requisitos?|incluir|incluye|contener|contiene)\b|at least|at most|minimum|maximum|no more|al menos|m[ií]nimo|m[aá]ximo|\d{1,3}\s*[-+]?\s*(?:or (?:more|fewer|less)\s+)?(?:characters?|chars?|caracteres)/i;
const KNOWN = [
  /(?:at least|minimum(?: of)?|m[ií]nimo(?: de)?|al menos)\s*\d{1,3}\s*(?:characters?|chars?|caracteres)/g,
  /(?:no more than|maximum(?: of)?|at most|m[aá]ximo(?: de)?)\s*\d{1,3}\s*(?:characters?|chars?|caracteres)/g,
  /\b(?:allowed|permitid[oa]s?|accepted)\b[^\n:]{0,40}:\s*\S+/g,
  /(?:at least\s+)?(?:one|1|an?|un|una)\s+(?:uppercase|lowercase|upper|lower|capital)?\s*(?:letter|character|number|digit|numeral|symbol|special(?: character)?|may[uú]scula|min[uú]scula|n[uú]mero|d[ií]gito|s[ií]mbolo|car[aá]cter(?: especial)?)/g,
];
const FILLER = /^(?:a|an|or|of|to|in|be|is|it|as|by|on|password|passwords|must|should|need|needs|required?|requires|requirements?|include|includes|contain|contains|have|has|with|and|the|your|for|new|one|uppercase|lowercase|upper|lower|letters?|numbers?|digits?|special|symbols?|characters?|chars?|contrase[ñn]a|debe|debes|tener|incluir|incluye|contener|contiene|necesita|requiere|requisitos?|una?|con|los|las|del|para|tu|nueva|caracteres?|car[aá]cter|may[uú]sculas?|min[uú]sculas?|n[uú]meros?|d[ií]gitos?|s[ií]mbolos?|especial(?:es)?|letras?)$/i;
// A line that only opens a list of requirements («Password requirements:», «Password must contain:») makes every line after it a
// requirement too, cue words or not, across paragraph breaks (where the list ends is ambiguous): only the caption of the form's own
// visible Create Account button, once per button, is left out.
// A word of the filler that names what a password holds is a condition, not glue: what no rule of the line consumed stays unaccounted.
const CONTENT = /^(?:uppercase|lowercase|upper|lower|letters?|numbers?|digits?|special|symbols?|characters?|chars?|may[uú]sculas?|min[uú]sculas?|n[uú]meros?|d[ií]gitos?|s[ií]mbolos?|especial(?:es)?|letras?|car[aá]cter|caracteres?)$/i;
// A copula («must be», «is», «es») states what the password is, not what it holds: Hunter checks that only for a length («must be at least 8 characters»).
const COPULA = /^(?:be|is|are|ser|es|sea)$/;
const OPENS = /(?:requirements?|requisitos?)\s*:?\s*$|:\s*$/i;
function unaccounted(words, captions = new Map()) {
  // "waiting": the opener was read and nothing of its list yet, so a blank line between them (a paragraph break) does not end it.
  // "after": the list's body ended at a paragraph break; another paragraph break can sit inside a list, so what follows is read as
  // part of it unless it is the caption of the form's own visible Create Account button. Where the list ends is then ambiguous: what is not explained abstains.
  let block = false;
  return words.split("\n").some((whole) => {
    const wasBlock = block !== false;
    // A line that is the caption of the form's own visible Create Account button is that button's, once per button; any other
    // line (a heading, a legend, any label or link, a second copy of the same text) is read as part of the list.
    const caption = whole.trim().toLowerCase();
    const own = block === "after" && (captions.get(caption) || 0) > 0 && (captions.set(caption, captions.get(caption) - 1), true);
    if (whole.trim()) {
      if (block === "waiting") block = "body";
      else if (block === false && CUE.test(whole) && OPENS.test(whole.trim())) block = "waiting";
    } else if (block === "body") block = "after";
    if (own) return false;
    // A line outside a list that speaks of the password is judged as one unit: a separator inside it never hides one of its clauses.
    const plainLine = !wasBlock && /password|contrase[ñn]a/i.test(whole);
    return (plainLine ? [whole] : whole.split(/[.;]+/)).some((line) => unaccountedLine(line, wasBlock));
  });
}
// A line outside a list that speaks of the password is an instruction about it even without a cue word («New password: add a tilde
// (~).»): it is explained only when it is a field's whole name (nothing but naming words, and a required marker) or when nothing
// but the sentence's own filler is left once the rules Hunter reads are taken away.
const NAME_WORD = /^(?:confirm\w*|create|choose|enter|repeat|re-?enter|re-?type|verify|again|otra|vez|confirmar|repetir|repite|escribe|elige|crear|password|passwords|contrase[ñn]a|new|your|the|a|an|nueva|tu|su|la)$/i;
function isName(line) {
  // Only the field's required marker (a star before or after, and a colon after) is no part of the name: any other sign (a comma, a star or colon inside) makes it an instruction.
  const core = line.replace(/^[\s*]+/, "").replace(/[\s:*]+$/, "");
  return core.length > 0 && core.split(/\s+/).every((token) => NAME_WORD.test(token));
}
function unaccountedLine(line, inBlock) {
    const plain = !inBlock && !CUE.test(line);
    if (plain && !/password|contrase[ñn]a/i.test(line)) return false;
    if (plain && isName(line)) return false;
    const original = line.toLowerCase();
    // Each rule read leaves a marker, so what comes right after a copula is known.
    let rest = original;
    KNOWN.forEach((known, i) => { rest = rest.replace(known, i < 2 ? " \u0001len " : " \u0001has "); });
    const left = rest.split(/[\s,]+/).map((token) => token.replace(/^[("'“]+|[)."'”:;,]+$/g, "")).filter(Boolean);
    // A mark of its own in the portal's words could pass for a rule read: abstain.
    if (original.includes("\u0001")) return true;
    const ARTICLE = /^(?:a|an|the|un|una)$/;
    if (left.some((token, i) => COPULA.test(token) && left[ARTICLE.test(left[i + 1]) ? i + 2 : i + 1] !== "\u0001len")) return true;
    for (let i = left.length - 1; i >= 0; i--) if (left[i].startsWith("\u0001")) left.splice(i, 1);
    // Whatever is left (a word, a figure, a sign) must be filler of the sentence; anything else is a condition Hunter cannot check.
    if (left.some((token) => !FILLER.test(token) || CONTENT.test(token))) return true;
    // A sentence that states a condition of which no part is one Hunter checks («Password must be uppercase») is not explained by
    // its filler; only a line that opens a list and says nothing else is.
    // Every clause of it that says something needs a rule Hunter checks of its own: one checked clause never explains another.
    return !OPENS.test(line.trim()) && !isName(line) && original.split(/\s+(?:and|y)\s+|,/).some((clause) => {
      let part = clause;
      for (const known of KNOWN) part = part.replace(known, " ");
      return part === clause && part.split(/\s+/).some((token) => token && !isName(token) && !/^(?:password|contrase[ñn]a|must|should|debe)$/i.test(token)) && !isName(clause);
    });
}
// The text of an element as a person reads it, line by line, without the given elements and what they hold: read from the tree, so
// the page is never written to (its own and Hunter's change observers see nothing).
function textWithout(root, skip) {
  let out = "";
  const walk = (node) => {
    // A hidden element's own text is not read, but a child may be visible again, so its children are still walked.
    if (node.nodeType === 3) { if (getComputedStyle(node.parentElement || node.getRootNode().host).visibility !== "hidden") { const text = node.nodeValue; out += /^(?:pre|pre-line|pre-wrap|break-spaces)$/.test(getComputedStyle(node.parentElement || node.getRootNode().host).whiteSpace) ? text.replace(/[ \t\r\f]+/g, " ") : text.replace(/\s+/g, " "); } return; }
    if (node.nodeType !== 1 || skip.has(node) || /^(?:script|style|noscript|template)$/i.test(node.tagName)) return;
    const style = getComputedStyle(node);
    if (style.display === "none") return;
    if (node.tagName === "BR") { out += "\n"; return; }
    const block = !/^(?:inline|inline-block|inline-flex|inline-grid|inline-table|contents)$/.test(style.display);
    // A block with a margin is a paragraph of its own: it leaves the blank line the rules' reader tells paragraphs apart by.
    // Only the Create Account action button is a paragraph of its own whatever its margins, told apart from a requirement by its own element;
    // an inline help button inside an instruction stays inside its sentence (a button shown as a block is a paragraph like any block).
    const apart = node.tagName === "BUTTON" && CREATE.test(String(node.innerText || node.textContent || "").trim());
    if (block || apart) out += apart || parseFloat(style.marginTop) > 0 ? "\n\n" : "\n";
    const kids = node.childNodes;
    for (const child of kids) walk(child);
    if (block || apart) out += apart || parseFloat(style.marginBottom) > 0 ? "\n\n" : "\n";
  };
  walk(root);
  const lines = [];
  for (const line of out.split("\n").map((l) => l.trim())) if (line || (lines.length && lines[lines.length - 1])) lines.push(line);
  while (lines.length && !lines[lines.length - 1]) lines.pop();
  return lines.join("\n");
}
function rules(pws, root) {
  // What either field points to as its description is one of the field's own conditions wherever it sits; each element counts once, and
  // it is added to the form's words only when the form's own text does not already hold it.
  const ids = new Set(pws.flatMap((pw) => String(pw.getAttribute("aria-describedby") || "").split(/\s+/).filter(Boolean)));
  const elements = [...ids].map((id) => document.getElementById(id)).filter((el) => el && shown(el));
  // The visible labels of the two password fields are their own words too, inside the form or outside it; each element counts once.
  const byName = pws.flatMap((pw) => String(pw.getAttribute("aria-labelledby") || "").split(/\s+/).filter(Boolean).map((id) => document.getElementById(id)));
  const labels = [...new Set([...pws.flatMap((pw) => [...(pw.labels || [])]), ...byName])].filter((el) => el && shown(el));
  const owned = [...new Set([...elements, ...labels])];
  const described = elements.map((el) => String(el.innerText || ""));
  // A label that only names the field («Confirm password *») says nothing to check; anything else in it is a condition.
  const NAMING = /\b(?:confirm\w*|repeat|re-?enter|re-?type|verify|create|choose|enter|current|confirmar|repetir|repite|nueva|crear|elige|escribe|verificar)\b/gi;
  // The required-field marker is dropped only from a label that is nothing but a field name with an optional marker at either end;
  // the text of an instruction is never altered.
  const bare = (text) => text.trim().replace(/^\*\s*/, "").replace(/[\s:*]*$/, "");
  const FIELD = /\b(?:the|your|new|a|an|again|password|su|tu|la|nueva|contrase[ñn]a|otra vez)\b/gi;
  const nameOnly = (text) => { const core = bare(text); return !/[:*]/.test(core) && /password|contrase[ñn]a/i.test(core) && core.replace(NAMING, " ").replace(FIELD, " ").trim() === ""; };
  // Only a label that is a complete field name loses its naming words; an instruction is read exactly as written.
  const named = labels.map((el) => { const text = String(el.innerText || ""); return nameOnly(text) ? bare(text).replace(NAMING, " ") : text; });
  // Text that belongs to another control (the label or description of an attachment, a checkbox, any field that is not one of the
  // two passwords) is that control's: its element is left out where it stands when the form's text is read, so the same words written
  // again as the password's own rule, or as its own label, stay. The page is only read, never written.
  let lost = false;  // the password's own words sit inside another control's element: the block cannot be attributed
  const counted = new Set();  // a description two controls share is one element; a hidden one never reached the form's text
  for (const el of root.querySelectorAll("input, select, textarea")) {
    if (pws.includes(el)) continue;
    const own = [...(el.labels || [])];
    for (const id of String(el.getAttribute("aria-describedby") || "").split(/\s+/).filter(Boolean)) { const d = document.getElementById(id); if (d) own.push(d); }
    for (const id of String(el.getAttribute("aria-labelledby") || "").split(/\s+/).filter(Boolean)) { const d = document.getElementById(id); if (d) own.push(d); }
    for (const node of own) {
      if (counted.has(node) || !root.contains(node) || owned.includes(node) || !shown(node)) continue;
      if (owned.some((o) => o.contains(node))) continue;  // a fragment inside what the password points to is the password's own words
      counted.add(node);
    }
  }
  const outer = [...counted].filter((node) => ![...counted].some((other) => other !== node && other.contains(node)));
  if (outer.some((node) => owned.some((o) => node.contains(o)))) lost = true;
  // A component's inside is not read: a form, a label or a description that holds one is not fully understood.
  if ([root, ...owned, ...outer].some(opaque)) lost = true;
  const formText = textWithout(root, new Set(outer));
  const whole = [formText, ...owned.filter((el) => !root.contains(el)).map((el) => String(el.innerText || ""))].join("\n");
  const mine = new Set();
  for (const node of owned) for (const line of String(node.innerText || "").split("\n")) if (line.trim()) mine.add(line.trim());
  // Every reader below (lengths, maximum, prohibitions, lists) reads the same lines.
  const words = whole.slice(0, 6000);
  const number = (rx) => { const m = words.match(rx); return m ? Number(m[1]) : 0; };
  const min = Math.max(...pws.map((pw) => (pw.minLength > 0 ? pw.minLength : 0)),
    number(/(?:at least|minimum(?: of)?|m[ií]nimo(?: de)?|al menos)\s*(\d{1,3})\s*(?:characters?|chars?|caracteres)/i));
  const said = number(/(?:no more than|maximum(?: of)?|at most|m[aá]ximo(?: de)?)\s*(\d{1,3})\s*(?:characters?|chars?|caracteres)/i);
  const saidZero = /(?:no more than|maximum(?: of)?|at most|m[aá]ximo(?: de)?)\s*0{1,3}\s*(?:characters?|chars?|caracteres)/i.test(words);  // an explicit zero is no password, never no limit
  const max = Math.min(...pws.map((pw) => (pw.maxLength > 0 ? pw.maxLength : Infinity)), said || Infinity);
  // The instructions about the password are the lines that speak of it or of what it is made of; text about anything else
  // («I accept the terms», «Accepted file types: PDF») is neither read as a rule nor counted against one. Recognising a restriction
  // and reading its list use these same lines.
  const about = /password|contrase[ñn]a|charact|symbol|s[ií]mbol|car[aá]cter|special|especial|punctuation|digit|d[ií]gito|letter|letra|number|n[úu]mero|upper|lower|may[uú]scula|min[uú]scula/i;
  const scopedLines = words.split("\n").filter((line) => [...mine].some((own) => line.includes(own)) || about.test(line));
  const scoped = scopedLines.join("\n");
  // Only the visible Create Account button, whose text is its own action and never a rule, is left out of the list of requirements, once
  // per such button. Any other text, a button that explains a rule or a hidden one included, is read as a condition or makes it abstain.
  const captions = new Map();
  for (const el of root.querySelectorAll("button, input[type=submit], input[type=button]")) {
    const caption = String(el.innerText || el.value || "").trim().toLowerCase();
    if (shown(el) && CREATE.test(caption)) captions.set(caption, (captions.get(caption) || 0) + 1);
  }
  const allowed = scoped.match(/\b((?:allowed|permitid[oa]s?|accepted)\b[^\n:]{0,40}):\s*(\S+)/i);
  // «Not allowed …», «No permitidos …»: what comes before the label on its line and inside it must not negate it.
  const negated = allowed && /\b(?:not|no|never|nunca|ni|without|sin)\b|n't/i.test(scoped.slice(scoped.lastIndexOf("\n", allowed.index) + 1, allowed.index) + allowed[1]);
  const symbols = allowed ? [...SYMBOLS].filter((c) => allowed[2].includes(c)).join("") : SYMBOLS;
  // rules() reads one minimum, one maximum and one list of symbols: a page that states two of any of them is not fully understood.
  const lower = words.toLowerCase();
  const twice = [0, 1].some((i) => (lower.match(KNOWN[i]) || []).length > 1) || (scoped.toLowerCase().match(KNOWN[2]) || []).length > 1;
  const closed = saidZero || pws.some((pw) => pw.maxLength === 0);  // a maximum of zero, in the text or in maxlength, admits no password at all
  // A list of allowed characters is read as symbols only when its own label says so («Allowed special characters: !@#»); a bare
  // «Allowed characters: !@#» limits the whole password, which the generator does not honour, so it abstains, as it does when the
  // list holds letters or digits.
  // Any other wording about what characters are allowed or forbidden («Disallowed», «Prohibited», «No se admiten») is not the one
  // affirmative label read above, so it is not understood either; a line about something else («I accept the terms») is not about them.
  // The label's own line must end with its list: a modifier after it («(at most one)») is a condition nobody checks.
  // A line that goes on after the list, on the same paragraph or the next line, is a condition nobody checks either.
  const mentions = scopedLines.reduce((n, line) => n + (line.match(/allow|permit|accept|prohib|forbid|admit/gi) || []).length, 0);
  const lineEnd = allowed ? scoped.indexOf("\n", allowed.index) : -1;
  // What comes after the list's line, across blank lines (a blank line does not prove the instruction ended), is a modifier nobody
  // checks unless it is the form's own Create Account caption or the text of another control.
  const wordsEnd = allowed ? words.indexOf("\n", words.indexOf(allowed[0])) : -1;
  const after = allowed && wordsEnd >= 0 ? words.slice(wordsEnd).split("\n").map((line) => line.trim()).filter(Boolean) : [];
  // A following line is another complete rule when it holds a rule Hunter reads and nothing else; the same rules in either order
  // are understood alike. Anything else after the list (a modifier like «(at most one)») is a condition nobody checks.
  const complete = (line) => KNOWN.some((rx) => (line.toLowerCase().match(rx) || []).length) && !unaccountedLine(line, true);
  const continued = after.some((line) => !captions.has(line.toLowerCase()) && !complete(line));
  const tailed = allowed && (!/^[^:]*:\s*\S+\s*[.;]?\s*$/.test(scoped.slice(allowed.index, lineEnd < 0 ? undefined : lineEnd)) || continued);
  const alphabet = mentions > (allowed && !negated ? 1 : 0) || allowed && (negated || tailed || /[A-Za-z0-9]/.test(allowed[2]) || !/special|symbol|s[ií]mbolo|especial|punctuation/i.test(allowed[1]));
  return { unchecked: lost || whole.length > 6000 || UNCHECKED.test(words) || twice || closed || alphabet || unaccounted(words, captions) || [...described, ...named].some((line) => line.split(/[\n.;]+/).some((part) => unaccountedLine(part, true))), min, max: Number.isFinite(max) ? max : 0, symbol: /special|symbol|s[ií]mbolo|especial|punctuation/i.test(words), symbols,
    patterns: pws.map((pw) => pw.pattern).filter(Boolean) };
}
function random(limit) {
  const box = new Uint32Array(1);
  const top = Math.floor(4294967296 / limit) * limit;
  do { crypto.getRandomValues(box); } while (box[0] >= top);
  return box[0] % limit;
}
// Whether a candidate meets everything Hunter can read of the page's rules; false when the page states anything it cannot check.
function meets(value, rule) {
  if (rule.unchecked || typeof value !== "string" || !value) return false;
  if (value.length < (rule.min || 0) || (rule.max && value.length > rule.max)) return false;
  if (rule.symbol && ![...value].some((c) => SYMBOLS.includes(c) || rule.symbols.includes(c))) return false;
  if (rule.symbol && [...value].some((c) => !/[A-Za-z0-9]/.test(c) && !rule.symbols.includes(c))) return false;
  try { return rule.patterns.every((p) => new RegExp(`^(?:${p})$`, "v").test(value)); } catch {
    try { return rule.patterns.every((p) => new RegExp(`^(?:${p})$`, "u").test(value)); } catch { return false; }
  }
}
function generate(rule) {
  if (rule.unchecked) return null;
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
  Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set.call(el, value);
  el.dispatchEvent(new Event("input", { bubbles: true }));
  el.dispatchEvent(new Event("change", { bubbles: true }));
}
const FAILS = { captcha: "captcha", codigo: "codigo", dos_pasos: "dos_pasos", cuenta_incierta: "cuenta_incierta", sin_boton: "sin_boton", error: "error" };

async function enter(key, account) {
  if (state.pressed) return { resultado: "sin_respuesta" };
  const page = describe();
  if (page.tipo !== "entrar") return { resultado: FAILS[page.tipo] || "sin_campo" };
  const pw = passwords()[0];
  const button = signInButton(pw);
  if (!pw || !button || typeof key !== "string" || !key) return { resultado: "sin_campo" };
  const mail = userField(pw.form);
  const same = () => !mail || (usable(mail) && mail.form === pw.form && mail.value.trim().toLowerCase() === String(account || "").toLowerCase());
  // The page still offers exactly this: the same one sign-in form, no challenge, a password field that is still one.
  // The form is the one the look saw and the page's only password field is still this one: a page that swapped the form or added a
  // second password field after the email was typed is read again as what it is now, and stays the person's.
  const origin = pw.form;
  const still = (typed = false) => { const now = passwords(); return (!typed || pw.value === key) && now.length === 1 && now[0] === pw && origin !== null && pw.form === origin && pw.type === "password"
    && button.form === origin && signInButton(pw) === button && userField(origin) === mail && same() && describe().tipo === "entrar"
    && !captchaShown() && !codePrompt() && !errorShown(); };
  // A page that already shows another email, or one the person started typing, is theirs: nothing is typed or pressed.
  if (mail && mail.value.trim() && mail.value.trim().toLowerCase() !== String(account || "").toLowerCase()) return { resultado: "otra_cuenta" };
  if (mail && !mail.value.trim() && account) {
    write(mail, String(account));
    if (!still()) return { resultado: "tras_correo" };  // the page reacted to the email: the email is there, the password is not
  }
  write(pw, key);
  // The page may have reacted to what was typed: the same single Sign In of the same form, or nothing is pressed.
  if (!still(true)) return { resultado: "sin_pulsar" };  // the password already reached its field: it is said so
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
  return value && meets(value, page.reglas) ? { resultado: "propuesta", clave: value, cuenta: page.correo } : { resultado: "no_creada" };
}
// The create-account page is still the one that was offered: the same single form, for the same email, and the password
// still meets what the page says now.
function sameCreation(account, value, original) {
  const pws = passwords();
  if (describe().tipo !== "crear" || pws.length !== 2 || typeof account !== "string" || !account) return null;
  const pair = createPair(pws);
  if (!pair || (original && pair.root !== original) || pair.mail.value.trim().toLowerCase() !== account.toLowerCase() || !meets(value, rules(pws, pair.root))) return null;
  return pws;
}
if (modo === "comprobar") return sameCreation(cuenta, clave) ? { resultado: "ok" } : { resultado: "no_creada" };
if (modo === "poner") {
  const pws = sameCreation(cuenta, clave);
  if (!pws) return { resultado: "no_creada" };
  const [first, second] = pws;
  const original = first.form;  // the form that was offered: both controls must still belong to it, or nothing more is written
  write(first, clave);
  // The second field is written only while the page still offers this very creation with these very two controls; what the
  // first field kept is said, never hidden.
  const now = sameCreation(cuenta, clave, original);
  // Only a second field that still belongs to the original form and is still empty lets the line say that just one field holds the
  // password; a control that left that form (or the page) cannot be certified either way.
  if (!now || now[0] !== first || now[1] !== second) return original && first.isConnected && first.value === clave && first.form === original && second.isConnected && second.form === original && second.value === "" ? { resultado: "parcial" } : { resultado: "incierta" };
  write(second, clave);
  // Success is declared only if, after the second field's own events, the page still offers this creation with these very controls.
  const end = sameCreation(cuenta, clave, original);
  // Both controls were written: a page that changed them since leaves what each holds unknown, never «only one».
  return end && end[0] === first && end[1] === second && first.value === clave && second.value === clave ? { resultado: "creada" } : { resultado: "incierta" };
}
return { resultado: "sin_campo" };
