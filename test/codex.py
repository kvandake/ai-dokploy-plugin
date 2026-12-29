"""Run an offline Codex installation and discovery against a disposable HOME."""
import json
import os
from pathlib import Path
import signal
import plistlib
import sys
from unittest.mock import patch
import subprocess as sp
import tempfile
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from threading import Thread

ROOT = Path(__file__).resolve().parents[1]


class Mock(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def do_GET(self):
        assert self.path == "/api/project.all"
        assert self.headers["x-api-key"] == "test-only"
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.end_headers()
        self.wfile.write(b'[{"name":"local-test-only"}]')


def check(home, port):
    codex = home / ".codex"
    codex.mkdir()
    env = dict(PATH=os.environ["PATH"], HOME=str(home), CODEX_HOME=str(codex),
               NO_PROXY="127.0.0.1,localhost", TMPDIR=str(home))
    def run(*cmd):
        return sp.check_output(cmd, cwd=home, env=env, text=True)
    config = codex / "config.toml"
    config.write_text(f'''[mcp_servers.dokploy-mcp]
enabled = false
command = "npx"
args = ["@dokploy/mcp"]
[mcp_servers.dokploy-mcp.env]
DOKPLOY_URL = "http://127.0.0.1:{port}"
DOKPLOY_API_KEY = "test-only"
''')
    # Exercise the real installer and Codex CLI. Replace only macOS job control
    # so the test cannot unload a real service in the user's login session.
    os.environ.update(env)
    sys.path.insert(0, str(ROOT / "scripts"))
    import manage
    assert manage.HOME == home
    service = None
    original_run = manage.run

    def stop():
        nonlocal service
        if service:
            service.terminate()
            service.wait(timeout=8)
            service = None

    def launch(*args):
        nonlocal service
        if args[0] != "launchctl":
            return original_run(*args)
        assert args[1] == "bootstrap"
        job = plistlib.loads(manage.PLIST.read_bytes())
        assert job["EnvironmentVariables"] == {"HOME": str(home)}
        assert "test-only" not in str(job)
        service = sp.Popen(job["ProgramArguments"], env=env, cwd=home)

    def action(*args):
        with patch.object(sys, "argv", ["manage.py", *args]):
            manage.main()

    if "--launchd" in sys.argv:
        import configure
        import uuid
        label = "io.github.kvandake.dokploy-test-" + uuid.uuid4().hex
        manage.LABEL = configure.LABEL = label
        manage.PLIST = configure.PLIST = home / (label + ".plist")
        manage.JOB = manage.DOMAIN + "/" + label
        print("Temporary job:", manage.JOB, flush=True)
    else:
        manage.run = launch
        manage.stop = stop
    original = config.read_text()
    config.write_text(original.replace("enabled = false", "enabled = true"))
    try:
        action("install", "--from-codex", "dokploy-mcp")
    except SystemExit as exc:
        assert "enabled = false" in str(exc)
    else:
        raise AssertionError("Existing stdio connector was not detected")
    assert service is None and not manage.PLIST.exists()
    config.write_text(original)
    action("install", "--from-codex", "dokploy-mcp")
    try:
        action("update")
        if service:
            pid = service.pid
        else:
            report = run("launchctl", "print", manage.JOB)
            pid = int(next(line.split("=")[1] for line in report.splitlines() if line.strip().startswith("pid = ")))
        exercise(run, env, home, pid)
    finally:
        stop()
        action("uninstall")
        assert not manage.APP.exists() and not manage.PLIST.exists()
        assert (manage.CONFIG/"config.json").stat().st_mode & 0o777 == 0o600
        assert not any(s["enabled"] for s in json.loads(run("codex", "mcp", "list", "--json")))


def exercise(run, env, home, pid):
    servers = json.loads(run("codex", "mcp", "list", "--json"))
    active = [s for s in servers if s["enabled"]]
    assert len(active) == 1 and active[0]["name"] == "dokploy"
    transport = active[0]["transport"]
    assert transport["type"] == "streamable_http" and transport["http_headers_helper"]
    print(run("node", ROOT/"test/load.mjs", transport["url"], str(pid)).strip())
    app = sp.Popen(["codex", "app-server"], stdin=sp.PIPE, stdout=sp.PIPE, text=True, env=env, cwd=home)
    try:
        def rpc(i, method, params):
            app.stdin.write(json.dumps(dict(id=i, method=method, params=params)) + "\n")
            app.stdin.flush()
            for line in app.stdout:
                event = json.loads(line)
                if event.get("id") == i:
                    assert "error" not in event, event.get("error")
                    return event["result"]
            raise RuntimeError(method)
        rpc(1, "initialize", {"clientInfo": {"name": "smoke", "version": "1"}, "capabilities": {"experimentalApi": True}})
        skills = rpc(2, "skills/list", {"cwds":[str(home)]})["data"][0]["skills"]
        names = {s["name"].split(":")[-1] for s in skills if s.get("enabled")}
        assert {"deploy", "dokploy", "deploy-debug"} <= names, names
        status = rpc(3, "mcpServerStatus/list", {"serverName": "dokploy"})["data"]
        assert status and "project-all" in status[0]["tools"], "Codex could not enumerate Dokploy tools"
        print("Codex discovered three skills and", len(status[0]["tools"]), "tools")
        thread = rpc(4, "thread/start", {"ephemeral":True, "cwd":str(home)})["thread"]["id"]
        result = rpc(5, "mcpServer/tool/call", {"server":"dokploy", "tool":"project-all", "arguments":{}, "threadId":thread})
        assert "local-test-only" in json.dumps(result), result
        print("Codex project-all returned the local fixture")
    finally:
        app.terminate()
        app.wait(timeout=8)


def timeout(*args):
    raise TimeoutError("Codex smoke test timed out")


signal.signal(signal.SIGALRM, timeout)
signal.alarm(120)
with tempfile.TemporaryDirectory() as tmp, ThreadingHTTPServer(("127.0.0.1", 0), Mock) as mock:
    Thread(target=mock.serve_forever, daemon=True).start()
    check(Path(tmp).resolve(), mock.server_port)
