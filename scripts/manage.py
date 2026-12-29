"""Install a local marketplace and a single per-user macOS LaunchAgent."""
import json
import os
from pathlib import Path
import shutil
import subprocess as sp
import sys
import tempfile
import time
from http.client import HTTPConnection
from urllib.parse import urlsplit
import socket

from configure import HOME, CONFIG, LABEL, PLIST, configure

ROOT = Path(__file__).resolve().parents[1]
APP = HOME / "Library/Application Support/ai-dokploy-plugin"
DOMAIN = f"gui/{os.getuid()}"
JOB = f"{DOMAIN}/{LABEL}"
PLUGIN = "dokploy@ai-dokploy"


def run(*cmd):
    sp.run(cmd, check=True)


def stop():
    if sp.run(["launchctl", "print", JOB], stdout=sp.DEVNULL, stderr=sp.DEVNULL).returncode == 0:
        run("launchctl", "bootout", JOB)
        # bootout can return before the job label is available for bootstrap.
        for _ in range(60):
            time.sleep(0.1)
            if sp.run(["launchctl", "print", JOB], stdout=sp.DEVNULL, stderr=sp.DEVNULL).returncode:
                return
        raise RuntimeError("The previous LaunchAgent is still stopping")


def ready():
    config = json.loads((APP / "plugins/dokploy/.mcp.json").read_text())
    url = urlsplit(config["mcpServers"]["dokploy"]["url"])
    headers = json.loads((CONFIG / "headers.json").read_text())
    headers.update({"Content-Type": "application/json", "Accept": "application/json, text/event-stream"})
    for _ in range(40):
        conn = HTTPConnection("127.0.0.1", url.port, timeout=1)
        try:
            conn.request("POST", "/mcp", b'{"jsonrpc":"2.0","id":1,"method":"ping"}', headers)
            response = conn.getresponse()
            if response.status == 200 and json.load(response).get("result") == {}:
                return
        except (OSError, ValueError):
            pass
        finally:
            conn.close()
        time.sleep(0.25)
    raise RuntimeError("Dokploy MCP did not start. Check port 47681 and config permissions.")


def register():
    # Do not present the token to another process already listening on this port.
    with socket.socket() as probe:
        probe.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        probe.bind(("127.0.0.1", 47681))
    run("launchctl", "bootstrap", DOMAIN, PLIST)
    ready()
    run("codex", "plugin", "marketplace", "add", APP)
    run("codex", "plugin", "add", PLUGIN)
    servers = json.loads(sp.check_output(["codex", "mcp", "list", "--json"]))
    if not any(s["name"] == "dokploy" and s["enabled"] and
               s["transport"].get("http_headers_helper") for s in servers):
        raise RuntimeError("Codex did not register the HTTP connector. Check your CLI version.")


def install():
    APP.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(dir=APP.parent) as tmp:
        stage = Path(tmp) / "new"
        stage.mkdir()
        for name in ("package.json", "package-lock.json"):
            shutil.copyfile(ROOT / name, stage / name)
        for folder in (".agents", "plugins", "server"):
            shutil.copytree(ROOT / folder, stage / folder)
        run("npm", "ci", "--prefix", stage, "--ignore-scripts", "--omit=dev", "--no-audit", "--no-fund")
        previous = Path(tmp) / "old"
        saved = {file: file.read_bytes() if file.exists() else None
                 for file in (PLIST, CONFIG/"config.json", CONFIG/"headers.json")}
        configure(APP)
        run("plutil", "-lint", PLIST)
        stop()
        if APP.exists():
            APP.rename(previous)
        try:
            stage.rename(APP)
            register()
        except BaseException:
            stop()
            if APP.exists():
                APP.rename(stage)
            for file, data in saved.items():
                if data is None:
                    file.unlink(missing_ok=True)
                else:
                    file.write_bytes(data)
            if previous.exists():
                previous.rename(APP)
                if PLIST.exists():
                    register()
            else:
                unregister()
            raise
    print("Dokploy MCP ready. Restart Codex to retire old sessions.")


def unregister():
    sp.run(["codex", "plugin", "remove", PLUGIN], check=False)
    sp.run(["codex", "plugin", "marketplace", "remove", "ai-dokploy"], check=False)


def main():
    if sys.platform != "darwin" or os.getuid() == 0:
        raise SystemExit("Run as your regular macOS login user.")
    os.umask(0o077)
    if ROOT.is_relative_to(APP):
        raise SystemExit("Install from a separate checkout outside the managed runtime.")
    if APP.is_symlink() or (APP.exists() and not (APP / "plugins/dokploy/.codex-plugin/plugin.json").is_file()):
        raise SystemExit(f"Unexpected installation directory: {APP}")
    action = sys.argv.pop(1)
    if action == "uninstall":
        if sys.argv[1:]:
            raise SystemExit("Usage: scripts/uninstall.sh")
        stop()
        unregister()
        PLIST.unlink(missing_ok=True)
        if APP.exists():
            shutil.rmtree(APP)
        print(f"Private credentials retained in {CONFIG}.")
    elif action in ("install", "update"):
        if action == "update" and not APP.exists():
            raise SystemExit("Run scripts/install.sh first.")
        install()
    else:
        raise SystemExit("Unknown action")


if __name__ == "__main__":
    main()
