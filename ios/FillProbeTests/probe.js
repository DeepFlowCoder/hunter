// The body of an async function that FillProbeTests runs in the content world that holds form.js (and avanzar_ventana.js for
// Workday), the way Hunter's Mac window runs them. `spec` is {values: [[label regex, value]], file: {name, data}, advance, second}.
// It plays the bridge's part with a synthetic plan: one decision per field whose label a regex names, the CV for the resume field,
// and, when `advance` is set, the one step press of HunterAvanzar. It never clicks anything else.
const sleep = (ms) => new Promise((done) => setTimeout(done, ms));
const form = globalThis.MiBusquedaForm;
if (!form) return { error: "form.js is not loaded" };
// The window's bridge (puente_ventana.js) is not part of this proof: a stand-in that reports no touch by the person and keeps its notes.
const lines = [];
if (!globalThis.HunterPuente) globalThis.HunterPuente = Object.freeze({ touched: () => false, touches: () => 0, fresh: () => {}, note: (text) => lines.push(text) });

async function pass(values, withFile) {
  const fields = form.describe({ windowOnly: true });
  const decisions = [];
  for (const f of fields) {
    if (f.kind === "file") {
      if (withFile && /resume|cv/i.test(f.label)) decisions.push({ id: f.id, action: "file", which: "resume", label: f.label });
      continue;
    }
    const hit = values.find(([re]) => new RegExp(re, "i").test(f.label));
    if (hit) decisions.push({ id: f.id, action: "fill", value: hit[1], label: f.label });
  }
  const results = await form.apply(decisions, { resume: withFile ? spec.file : undefined }, { track: true, windowOnly: true, vacancy: { page: location.href }, page: location.href });
  return {
    fields: fields.length,
    asked: decisions.length,
    done: results.filter((r) => r.done).length,
    left: results.filter((r) => !r.done).map((r) => r.label || r.id),
    unmatched: fields.filter((f) => !decisions.some((d) => d.id === f.id)).map((f) => f.label),
  };
}

const out = { passes: [await pass(spec.values, !spec.second)] };
if (spec.advance) {
  const A = globalThis.HunterAvanzar;
  if (!A) return { ...out, error: "avanzar_ventana.js is not loaded" };
  out.advance = await A.step({ id: A.id(), vacancy: { page: location.href }, page: location.href, read: A.shape(), pending: () => 0 });
  for (let i = 0; i < 50 && !document.getElementById(spec.advance).hidden; i++) await sleep(100);
  out.advanced = document.getElementById(spec.advance).hidden;
  if (out.advanced && spec.second) out.passes.push(await pass(spec.second, true));
}
out.lines = lines;
return out;
