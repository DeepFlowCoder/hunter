"""A stand-in `claude` program for tests: no network, no model, no session. Behaviour comes from STANDIN_SCRIPT (JSON):
{"calls": [[tool, arguments], ...], "answer": text, "exit": code, "sleep": seconds, "hold": seconds a child keeps every inherited pipe open, "read_delay": seconds before the prompt is read, "read_only": characters of the prompt it reads before exiting, "marker": text that must appear in no file of its folder, "signed_in": bool, "auth": extra fields of `auth status`}.

It reads the --mcp-config file it is given, speaks MCP over HTTP to Hunter's server like the real program would, makes
the scripted calls and prints `--output-format json`. Every launch appends {"argv", "env", "cwd", "stdin", "config"}
to the file named by STANDIN_LOG."""
import os
import stat
import sys
import textwrap

SOURCE = textwrap.dedent('''\
    #!{python}
    import json, os, sys, time, urllib.request
    script = json.loads(os.environ.get("STANDIN_SCRIPT", "{{}}"))
    argv = sys.argv[1:]
    if argv[:2] == ["auth", "status"]:
        print(json.dumps({{"loggedIn": script.get("signed_in", True), "authMethod": "claude.ai", "apiProvider": "firstParty", "email": "persona@example.test", "subscriptionType": "max",
                          **script.get("auth", {{}})}}))
        sys.exit(script.get("auth_exit", 0))
    config = {{}}
    if "--mcp-config" in argv:
        with open(argv[argv.index("--mcp-config") + 1]) as f:
            config = json.load(f)
    files = sorted(os.listdir(os.getcwd()))
    time.sleep(script.get("read_delay", 0))  # a program that has not read its prompt yet
    entry = {{"argv": argv, "cwd": os.getcwd(), "files": files, "stdin": sys.stdin.read(script["read_only"]) if script.get("read_only") else sys.stdin.read(), "config": config,
             "leaks": [n for n in files if script.get("marker") and script["marker"] in open(os.path.join(os.getcwd(), n)).read()],
             "env": {{k: v for k, v in os.environ.items() if k.startswith("HUNTER_TEST_")}}, "env_has_key": "ANTHROPIC_API_KEY" in os.environ}}
    with open(os.environ["STANDIN_LOG"], "a") as f:
        f.write(json.dumps(entry) + "\\n")
    if script.get("hold"):  # a child that keeps the program's pipes open after it exits
        import subprocess
        subprocess.Popen(["sleep", str(script["hold"])])
    time.sleep(script.get("sleep", 0))
    server = config.get("mcpServers", {{}}).get("hunter")
    def rpc(method, params=None, ident=1):
        request = urllib.request.Request(server["url"], json.dumps({{"jsonrpc": "2.0", "id": ident, "method": method,
                                         "params": params or {{}}}}).encode(), {{"Content-Type": "application/json",
                                         **server["headers"]}})
        return json.load(urllib.request.urlopen(request))["result"]
    results = []
    if server:
        rpc("initialize", {{"protocolVersion": "2025-03-26"}})
        results.append(rpc("tools/list", ident=2)["tools"])
        for n, (name, arguments) in enumerate(script.get("calls", []), 3):
            results.append(rpc("tools/call", {{"name": name, "arguments": arguments}}, n))
    if script.get("exit"):
        sys.stderr.write("boom")
        sys.exit(script["exit"])
    answer = script.get("answer", "")
    print(json.dumps({{"result": answer, "is_error": False}}))
''')


def install(folder):
    path = folder / "claude"
    path.write_text(SOURCE.format(python=sys.executable))
    path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return str(path)


def read_log(path):
    import json
    return [json.loads(line) for line in open(path).read().splitlines() if line] if os.path.exists(path) else []
