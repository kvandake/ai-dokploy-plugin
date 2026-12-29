"""Generate private service configuration outside the plugin and its cache."""
import argparse
import getpass
import json
import os
from pathlib import Path
import plistlib
import secrets
import shutil
import stat
import tempfile
import tomllib
from urllib.parse import urlsplit

HOME = Path.home()
CONFIG = HOME / ".config/ai-dokploy-plugin"
LABEL = "io.github.kvandake.ai-dokploy-plugin"
PLIST = HOME / "Library/LaunchAgents" / (LABEL + ".plist")


def private_write(path, data):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as handle:
        handle.write(data)
    os.replace(handle.name, path)


def verify_file(path):
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != os.getuid() or info.st_mode & 0o077:
        raise SystemExit(f"Expected a private file owned by the current user: {path}")


def configure(runtime):
    parser = argparse.ArgumentParser()
    parser.add_argument("--from-codex", metavar="SERVER")
    parser.add_argument("--preset", choices=["minimal", "core", "deploy", "all"])
    args = parser.parse_args()
    os.umask(0o077)
    CONFIG.mkdir(exist_ok=True, parents=True)
    if CONFIG.is_symlink() or CONFIG.stat().st_uid != os.getuid():
        raise SystemExit("Unsafe configuration directory")
    CONFIG.chmod(0o700)
    path = CONFIG / "config.json"
    settings = {}
    if path.exists():
        verify_file(path)
        settings = json.loads(path.read_text())
    codex = Path(os.environ.get("CODEX_HOME") or HOME / ".codex") / "config.toml"
    servers = tomllib.loads(codex.read_text()).get("mcp_servers", {}) if codex.exists() else {}
    for name, entry in servers.items():
        if entry.get("enabled", True) and (name in {"dokploy", "dokploy-mcp", args.from_codex}
                or "@dokploy/mcp" in " ".join(entry.get("args", []))):
            raise SystemExit(f"Set enabled = false under [mcp_servers.{name}] first. Keep its env table.")
    if args.from_codex:
        env = servers.get(args.from_codex, {}).get("env", {})
        settings.update(url=env.get("DOKPLOY_URL"), apiKey=env.get("DOKPLOY_API_KEY"))
    elif not settings:
        settings.update(url=input("Dokploy base URL: ").strip(), apiKey=getpass.getpass("Dokploy API key: ").strip())
    settings["preset"] = args.preset or settings.get("preset", "deploy")
    url = urlsplit(settings.get("url") or "")
    if (not url.hostname or url.username or url.password or url.query or url.fragment or
            not (url.scheme == "https" or (url.scheme == "http" and
                 url.hostname in ("localhost", "127.0.0.1", "::1"))) or not settings.get("apiKey")):
        raise SystemExit("Expected an HTTPS Dokploy base URL (HTTP allowed on loopback) and an API key.")
    private_write(path, json.dumps(settings).encode())
    headers = CONFIG / "headers.json"
    if headers.exists():
        verify_file(headers)
    else:
        private_write(headers, json.dumps({"Authorization": "Bearer " + secrets.token_hex(32)}).encode())
    agent = dict(Label=LABEL, ProgramArguments=[shutil.which("node"), str(runtime / "server/main.mjs")],
                 EnvironmentVariables={"HOME": str(HOME)}, RunAtLoad=True, KeepAlive=True, ThrottleInterval=15)
    private_write(PLIST, plistlib.dumps(agent))
