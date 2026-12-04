// form.js: reads a job-application form and fills the values the app decided.
// It never submits: no submit() or requestSubmit(), no clicks on buttons, no
// simulated keys. While it fills, a capture listener cancels any submit event.
// Page and app text is always set with textContent, never parsed as HTML.
(() => {
  "use strict";
  if (globalThis.MiBusquedaForm) return;

  const SKIP = new Set(["hidden", "submit", "button", "image", "reset", "password"]);
  const IGNORE = /captcha|linkedindata|honeypot/i;
  const YES_NO = /^(yes|no|s[ií])$/i;
  const LABELISH = "label, legend, [class*='label'], [class*='Label'], [class*='question'], [class*='title']";
  const native = {
    input: Object.getOwnPropertyDescriptor(HTMLInputElement.prototype, "value").set,
    textarea: Object.getOwnPropertyDescriptor(HTMLTextAreaElement.prototype, "value").set,
    select: Object.getOwnPropertyDescriptor(HTMLSelectElement.prototype, "value").set,
  };
  let controls = new Map();
  let guards = 0;

  const clean = (text) => String(text || "").replace(/\s+/g, " ").trim();

  function ownText(node) {
    const copy = node.cloneNode(true);
    copy.querySelectorAll("input, select, textarea, option, button, script, style").forEach((n) => n.remove());
    return clean(copy.textContent);
  }

  function visible(el) {
    const style = getComputedStyle(el);
    return el.getClientRects().length > 0 && style.visibility !== "hidden" && style.display !== "none";
  }

  function byIds(ids) {
    return clean(String(ids || "").split(/\s+/).map((id) => {
      const node = id && document.getElementById(id);
      return node ? ownText(node) : "";
    }).join(" "));
  }

  function common(items) {
    let node = items[0].parentElement;
    while (node && !items.every((el) => node.contains(el))) node = node.parentElement;
    return node || document.body;
  }

  function nearby(start, inside) {
    // The first label-like text inside the field's own container: climbing stops
    // before the container holds another visible control, so it never borrows
    // the label of a neighbouring question.
    for (let node = start, depth = 0; node && node !== document.body && depth < 5; node = node.parentElement, depth += 1) {
      const others = [...node.querySelectorAll("input, select, textarea")]
        .some((el) => !inside.includes(el) && el.type !== "hidden" && visible(el));
      if (others) return "";
      for (const candidate of node.querySelectorAll(LABELISH)) {
        if (inside.some((el) => candidate.contains(el))) continue;
        const text = ownText(candidate);
        if (text) return text;
      }
    }
    return "";
  }

  function labelOf(el) {
    if (el.labels && el.labels.length) {
      const text = ownText(el.labels[0]);
      if (text) return text;
    }
    return byIds(el.getAttribute("aria-labelledby")) || clean(el.getAttribute("aria-label"))
      || nearby(el.parentElement, [el]) || clean(el.getAttribute("placeholder")) || clean(el.getAttribute("title"));
  }

  function groupLabel(items) {
    const fieldset = items[0].closest("fieldset");
    const legend = fieldset && items.every((el) => fieldset.contains(el)) && fieldset.querySelector("legend");
    if (legend && ownText(legend)) return ownText(legend);
    const group = items[0].closest("[role=radiogroup], [role=group]");
    const named = group && (byIds(group.getAttribute("aria-labelledby")) || clean(group.getAttribute("aria-label")));
    return named || nearby(common(items), items);
  }

  function optionLabel(el) {
    return (el.labels && el.labels.length && ownText(el.labels[0])) || clean(el.value);
  }

  function kindOf(el, type) {
    if (el instanceof HTMLSelectElement) return el.multiple ? "other" : "select";
    if (el instanceof HTMLTextAreaElement) return "textarea";
    if (type === "file" || type === "checkbox") return type;
    const auto = (el.getAttribute("aria-autocomplete") || "").toLowerCase();
    if (el.getAttribute("role") === "combobox" || auto === "list" || auto === "both") return "combobox";
    return "text";
  }

  function describe() {
    controls = new Map();
    const out = [];
    const groups = new Map();
    for (const el of document.querySelectorAll("input, select, textarea")) {
      const type = (el.type || "").toLowerCase();
      const name = el.getAttribute("name") || el.id || "";
      if (SKIP.has(type) || el.disabled || IGNORE.test(name) || IGNORE.test(el.className || "")) continue;
      if (type !== "file" && (el.readOnly || !visible(el))) continue;
      const grouped = type === "radio" || (type === "checkbox" && name && document.getElementsByName(name).length > 1);
      if (grouped) {
        const key = `${type}:${name}`;
        if (!groups.has(key)) {
          const entry = { id: `f${out.length}`, kind: type, type, name, label: "", options: [] };
          groups.set(key, entry);
          out.push(entry);
          controls.set(entry.id, []);
        }
        controls.get(groups.get(key).id).push(el);
        continue;
      }
      const entry = { id: `f${out.length}`, kind: kindOf(el, type), type, name, label: labelOf(el), options: [] };
      if (el instanceof HTMLSelectElement) {
        entry.options = [...el.options].filter((o) => o.value !== "" && !o.disabled).map((o) => clean(o.text));
      }
      controls.set(entry.id, el);
      out.push(entry);
    }
    for (const entry of groups.values()) {
      const items = controls.get(entry.id);
      entry.label = groupLabel(items);
      entry.options = items.map(optionLabel);
    }
    // Yes/No questions built from plain buttons (Ashby): described so they can
    // be marked for you, never pressed.
    const seen = new Set();
    for (const button of document.querySelectorAll("button")) {
      const parent = button.parentElement;
      if (!parent || seen.has(parent) || !YES_NO.test(clean(button.textContent)) || !visible(button)) continue;
      const buttons = [...parent.querySelectorAll("button")];
      const options = buttons.map((b) => clean(b.textContent));
      if (options.length < 2 || !options.every((o) => YES_NO.test(o))) continue;
      seen.add(parent);
      const entry = { id: `f${out.length}`, kind: "buttons", type: "", name: "", label: nearby(parent, buttons), options };
      controls.set(entry.id, parent);
      out.push(entry);
    }
    return out;
  }

  function notify(el) {
    el.dispatchEvent(new Event("input", { bubbles: true }));
    el.dispatchEvent(new Event("change", { bubbles: true }));
    el.dispatchEvent(new FocusEvent("focusout", { bubbles: true }));
  }

  function chooseRadio(radios, value) {
    const radio = radios.find((el) => optionLabel(el) === value);
    if (!radio || radio.type !== "radio" || !radio.isConnected) return false;
    // React listens to click for radios; clicking a radio input never submits.
    radio.dispatchEvent(new MouseEvent("click", { bubbles: true, cancelable: true }));
    return radio.checked;
  }

  function fill(target, value) {
    if (Array.isArray(target)) return chooseRadio(target, value);
    if (!target || !target.isConnected) return false;
    if (target instanceof HTMLSelectElement) {
      const option = [...target.options].find((o) => o.value !== "" && !o.disabled && clean(o.text) === value);
      if (!option) return false;
      native.select.call(target, option.value);
      notify(target);
      return target.value === option.value;
    }
    if (target instanceof HTMLTextAreaElement) {
      native.textarea.call(target, value);
    } else if (target instanceof HTMLInputElement && !["checkbox", "radio", "file"].includes(target.type)) {
      // The prototype's setter, not el.value =: React keeps its own copy of the
      // value and only sees the change this way, followed by an input event.
      native.input.call(target, value);
    } else {
      return false;
    }
    notify(target);
    return target.value !== "";
  }

  function attach(input, file) {
    if (!(input instanceof HTMLInputElement) || input.type !== "file" || !input.isConnected || !file) return false;
    const bytes = Uint8Array.from(atob(file.data), (c) => c.charCodeAt(0));
    const transfer = new DataTransfer();
    transfer.items.add(new File([bytes], file.name, { type: "application/pdf", lastModified: Date.now() }));
    input.files = transfer.files;
    const ok = input.files.length === 1 && input.files[0].name === file.name;
    notify(input);  // Lever uploads on change; dropzones read the files then
    return ok;
  }

  function block(event) {
    event.preventDefault();
    event.stopImmediatePropagation();
  }

  function guard(on) {
    guards += on ? 1 : -1;
    if (on && guards === 1) window.addEventListener("submit", block, true);
    if (!on && guards === 0) window.removeEventListener("submit", block, true);
  }

  function apply(decisions, file) {
    const results = [];
    guard(true);
    try {
      for (const d of decisions) {
        const target = controls.get(d.id);
        const done = d.action === "fill" ? fill(target, d.value) : d.action === "file" ? attach(target, file) : false;
        results.push({ ...d, done });
      }
    } finally {
      setTimeout(() => guard(false), 1500);
    }
    return results;
  }

  function shown(target) {
    let node = Array.isArray(target) ? common(target) : target;
    while (node && node !== document.body && !visible(node)) node = node.parentElement;
    return node && node !== document.body ? node : null;
  }

  function mark(id, ok) {
    const node = shown(controls.get(id));
    if (!node) return;
    node.style.setProperty("outline", `3px solid ${ok ? "#1a7f37" : "#c47f00"}`, "important");
    node.style.setProperty("outline-offset", "2px", "important");
  }

  function el(tag, text, css) {
    const node = document.createElement(tag);
    if (text) node.textContent = text;
    if (css) node.style.cssText = css;
    return node;
  }

  function panel(summary) {
    document.getElementById("mi-busqueda-panel")?.remove();
    const host = el("div");
    host.id = "mi-busqueda-panel";
    const root = host.attachShadow({ mode: "closed" });
    const box = el("div", "", "position:fixed;right:16px;bottom:16px;z-index:2147483647;width:340px;max-height:70vh;"
      + "overflow:auto;background:#fff;color:#1c1c1a;border:2px solid #1f5f8b;border-radius:10px;padding:12px 14px;"
      + "font:13px/1.45 -apple-system,BlinkMacSystemFont,'Segoe UI',Helvetica,Arial,sans-serif;box-shadow:0 6px 24px rgba(0,0,0,.2)");
    const close = el("button", "×", "float:right;border:0;background:none;font-size:18px;cursor:pointer;color:#6d6c66");
    close.setAttribute("aria-label", "Cerrar");
    close.addEventListener("click", () => host.remove());
    box.append(close, el("div", "Hunter · Prellenado", "font-weight:700;font-size:14px"));
    if (summary.error) {
      box.append(el("p", summary.error, "color:#a33a2a"));
    } else {
      box.append(el("div", `${summary.company} · ${summary.title}`, "color:#6d6c66;margin-bottom:6px"));
      box.append(el("p", `✓ Llené ${summary.filled.length} · ⚠ Te tocan ${summary.left.length}`, "font-weight:600;margin:6px 0"));
      if (summary.upload) box.append(el("p", `CV subido: ${summary.upload.name} (${summary.upload.source})`, "margin:4px 0"));
      for (const warning of summary.warnings) box.append(el("p", `⚠ ${warning}`, "color:#a35f00;margin:4px 0"));
      const list = el("ul", "", "padding-left:16px;margin:6px 0");
      for (const item of summary.left) {
        const li = el("li", "", "margin:4px 0;cursor:pointer");
        li.append(el("b", item.label || "(sin etiqueta)"), el("span", ` · ${item.note || ""}`, "color:#6d6c66"));
        li.addEventListener("click", () => {
          const node = shown(controls.get(item.id));
          if (node) node.scrollIntoView({ block: "center", behavior: "smooth" });
        });
        list.append(li);
      }
      box.append(list);
    }
    box.append(el("p", "Revisa todo, resuelve el captcha si lo hay y pulsa Enviar tú. No se envió nada.",
      "font-weight:600;color:#1f5f8b;margin:8px 0 0"));
    root.append(box);
    document.documentElement.append(host);
  }

  function hasForm() {
    return document.querySelectorAll("input:not([type=hidden]), textarea, select").length >= 2;
  }

  globalThis.MiBusquedaForm = Object.freeze({ describe, apply, mark, panel, hasForm });
})();
