// Test harness for the synthetic forms (never served anywhere). It counts
// submits and button clicks, records uploads, and on forms marked data-react
// mimics React's value tracking: React records values written through the
// element's own `value` property and ignores input events whose value it
// already knows, so `el.value = x` never reaches its state; only the
// prototype's setter followed by an input event does.
window.reactState = {};
window.submitted = 0;
window.clicked = 0;
window.uploads = [];
window.clickLog = [];  // every click that reaches the page, whatever pressed it
document.addEventListener("click", (event) => { window.clickLog.push((event.target.textContent || "").trim().slice(0, 40)); }, true);
for (const form of document.querySelectorAll("form")) {
  form.addEventListener("submit", (event) => { window.submitted += 1; event.preventDefault(); });
  if (form.hasAttribute("data-auto-submit")) form.addEventListener("change", () => form.requestSubmit());
}
for (const button of document.querySelectorAll("button")) {
  button.addEventListener("click", () => { window.clicked += 1; });
}
for (const input of document.querySelectorAll("input[type=file]")) {
  input.addEventListener("change", async () => {
    const file = input.files[0];
    if (file) {
      window.uploads.push({ field: input.name || input.id, name: file.name, type: file.type, size: file.size,
                            head: await file.slice(0, 5).text() });
    }
  });
}
const tracked = "form[data-react] input:not([type=file]):not([type=radio]):not([type=checkbox]), form[data-react] textarea, form[data-react] select";
for (const el of document.querySelectorAll(tracked)) {
  const own = Object.getOwnPropertyDescriptor(Object.getPrototypeOf(el), "value");
  let known = own.get.call(el);
  Object.defineProperty(el, "value", {
    configurable: true,
    get() { return own.get.call(this); },
    set(value) { known = String(value); own.set.call(this, value); },
  });
  el.addEventListener(el.tagName === "SELECT" ? "change" : "input", () => {
    const now = own.get.call(el);
    if (now !== known) {
      known = now;
      window.reactState[el.name || el.id] = now;
    }
  });
}

// react-select mimic: the menu opens on mousedown over the control, its options
// are drawn then, and choosing one writes the page's own state, as the real
// component does. The input keeps no value of its own.
for (const control of document.querySelectorAll(".select__control[data-options]")) {
  const input = control.querySelector("input");
  const menu = document.getElementById(input.getAttribute("aria-controls"));
  control.addEventListener("mousedown", () => {
    if (!menu.hidden) return;
    menu.replaceChildren(...control.dataset.options.split("|").map((text) => {
      const option = document.createElement("div");
      option.setAttribute("role", "option");
      option.textContent = text;
      option.addEventListener("click", () => {
        window.reactState[input.id] = text;
        control.querySelector(".select__single-value").textContent = text;
        menu.hidden = true;
        input.setAttribute("aria-expanded", "false");
      });
      return option;
    }));
    menu.hidden = false;
    input.setAttribute("aria-expanded", "true");
  });
  input.addEventListener("blur", () => { menu.hidden = true; input.setAttribute("aria-expanded", "false"); });
}
// Yes/No buttons: pressing one sets aria-pressed and the page's own state.
for (const group of document.querySelectorAll(".yesno")) {
  for (const button of group.querySelectorAll("button")) {
    button.addEventListener("click", () => {
      for (const other of group.querySelectorAll("button")) other.setAttribute("aria-pressed", String(other === button));
      window.reactState[group.dataset.name] = button.textContent;
    });
  }
}
