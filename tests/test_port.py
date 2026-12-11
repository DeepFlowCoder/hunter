"""One owner for Hunter's port (finco keeps 8094 for its home)."""
import json
import os
import re
import subprocess
import sys

from tooling import app

from tests.test_launcher import APP_SH, NEEDS_MAC, ROOT, _wait, shenv  # noqa: F401


def test_app_port_is_the_one_value_app_sh_and_the_extension_repeat():
    assert app.PORT not in range(8094, 8097)
    sh = open(APP_SH).read()
    assert re.search(r'BUSQUEDA_PUERTO:-(\d+)\}"', sh).group(1) == str(app.PORT)
    manifest = json.load(open(os.path.join(ROOT, "extension", "manifest.json")))
    assert manifest["host_permissions"] == [f"http://127.0.0.1:{app.PORT}/*"]


def _listen(port, tmp, marker):
    """A listener whose command line contains `marker`, as a stand-in process, returned once it listens:
    `app.sh abrir` looks at the old port once, so a stand-in still starting on a busy Mac would be missed."""
    code = ("import socket,time;s=socket.socket();s.setsockopt(socket.SOL_SOCKET,socket.SO_REUSEADDR,1);"
            f"s.bind(('127.0.0.1',{port}));s.listen();time.sleep(60)")
    proc = subprocess.Popen([sys.executable, "-c", code, marker], stdout=subprocess.DEVNULL, cwd=ROOT)

    def listening():
        return str(proc.pid) in subprocess.run(["lsof", "-nP", "-tiTCP:%d" % port, "-sTCP:LISTEN"],
                                               capture_output=True, text=True).stdout.split()
    if not _wait(listening):
        proc.kill(); proc.wait()
        raise AssertionError(f"the stand-in {marker!r} never listened on port {port}")
    return proc


@NEEDS_MAC
def test_abrir_moves_this_app_off_the_old_port_but_never_a_foreign_process(shenv):
    from tests.test_launcher import _free_port
    old = _free_port()
    env = dict(shenv.env, BUSQUEDA_MUDANZA_DESDE=str(old))

    foreign = _listen(old, shenv.tmp, "otro-programa")
    proc = None
    try:
        proc = subprocess.Popen(["bash", APP_SH, "abrir"], env=env, stdout=subprocess.PIPE,
                                stderr=subprocess.STDOUT, text=True)
        assert _wait(lambda: bool(shenv.urls())), "Hunter did not open on the new port"
        assert foreign.poll() is None, "a foreign process on the old port was killed"
    finally:
        foreign.kill(); foreign.wait()
        shenv.sh(APP_SH, "cerrar")
        if proc:
            proc.terminate(); proc.wait(timeout=10)
    shenv.urls().clear()
    open(shenv.tmp / "opened.txt", "w").close()

    ours = _listen(old, shenv.tmp, "tooling/app.py --app")
    proc = subprocess.Popen(["bash", APP_SH, "abrir"], env=env, stdout=subprocess.PIPE,
                            stderr=subprocess.STDOUT, text=True)
    try:
        assert _wait(lambda: ours.poll() is not None), "the old app was not shut down"
        assert _wait(lambda: bool(shenv.urls()))
        assert shenv.urls()[0].startswith(f"http://127.0.0.1:{shenv.port}/entrar?t=")
    finally:
        ours.kill(); ours.wait()
        shenv.sh(APP_SH, "cerrar")
        proc.terminate(); proc.wait(timeout=10)
