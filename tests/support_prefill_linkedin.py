"""Helpers and fixtures of test_prefill_linkedin.py that other test files share; imported from here, never from the test file."""
import json
import subprocess
from tests.support_prefill import EXTENSION


WORKER = """
const fs = require("fs"), vm = require("vm");
const manifest = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const tabs = JSON.parse(process.argv[4]);
let listener; const fetched = []; const sessionStore = {};
const chrome = {runtime: {id: "me", getURL: (p) => "chrome-extension://me/" + p, getManifest: () => manifest,
                          onMessage: {addListener: (f) => { listener = f; }}},
                tabs: {get: async (id) => tabs[id]},
                storage: {local: {get: async () => ({token: "tok"}), set: async () => {}, remove: async () => {}},
                          session: {get: async (k) => ({[k]: sessionStore[k]}), set: async (o) => { Object.assign(sessionStore, o); }}}};
const fetchStub = async (url, init) => { fetched.push({url, token: init.headers["X-Prellenado-Token"], body: JSON.parse(init.body)});
  return {ok: true, json: async () => ({outcome: "saved"})}; };
vm.runInNewContext(fs.readFileSync(process.argv[3], "utf8"), {chrome, URL, fetch: fetchStub, console});
const ask = (message, sender) => new Promise((resolve) => { if (!listener(message, sender, resolve)) resolve(null); });
const popup = {id: "me", url: "chrome-extension://me/popup.html"};
(async () => {
  const out = {};
  for (const [name, message, sender] of JSON.parse(process.argv[5])) {
    out[name] = await ask(message, sender === "popup" ? popup : sender);
  }
  out.fetched = fetched;
  console.log(JSON.stringify(out));
})();
"""


JOB_TAB = {"id": 7, "url": "https://www.linkedin.com/jobs/view/7700000001/?trackingId=abc",
           "title": "(3) Backend Engineer | Nuevo Co | LinkedIn"}


def worker(tmp_path, tabs, calls):
    probe = tmp_path / "worker_probe.js"
    probe.write_text(WORKER)
    done = subprocess.run(["node", str(probe), str(EXTENSION / "manifest.json"), str(EXTENSION / "worker.js"),
                           json.dumps(tabs), json.dumps(calls)], capture_output=True, text=True, timeout=60, check=True)
    return json.loads(done.stdout)
