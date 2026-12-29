# AI Dokploy Plugin

Run the [official Dokploy MCP tools](https://github.com/Dokploy/mcp) in **one Node process per macOS login**. Codex sessions share a local Streamable HTTP endpoint. Opening another chat does not start another copy of npm and Dokploy.

Version 0.1.0 targets Codex on macOS. One installation connects to one Dokploy instance with one API key. The server and Codex distribution live in separate directories so another client can reuse the service later.

## Install

Use a regular macOS login with Node.js 22.16+ (Node 24 recommended), npm, Python 3.11+ and a recent Codex CLI. Tested with Codex CLI 0.167.0. The CLI must support local plugin marketplaces and `http_headers_helper`. Keep port 47681 free.

```sh
git clone https://github.com/kvandake/ai-dokploy-plugin.git
cd ai-dokploy-plugin
```

**New connection** — run the installer. Enter the Dokploy base URL without an added `/api` suffix and a least-privilege API key at the hidden prompt. Use HTTPS for remote instances.

```sh
./scripts/install.sh
```

**Migrating an existing stdio connection** — set `enabled = false` in the existing `[mcp_servers.dokploy-mcp]` section of `~/.codex/config.toml`, before its `.env` table. Keep the existing command and credentials. If another manager writes the configuration, disable that registration at its source as well. Then run the following command instead of the interactive install.

```sh
./scripts/install.sh --from-codex dokploy-mcp
```

The importer copies only `DOKPLOY_URL` and `DOKPLOY_API_KEY` from the named server's inline environment. It respects `CODEX_HOME`. For credentials supplied by an external secret manager, use the interactive install. The installer refuses recognized active duplicates. It leaves the old entry in place for rollback.

The script installs locked dependencies with lifecycle scripts disabled, registers a user LaunchAgent, verifies MCP ping and installs `dokploy@ai-dokploy` from the local marketplace. Installing the marketplace alone skips service setup. Restart Codex after migration to close old stdio sessions.

## Verify

```sh
codex mcp list
launchctl print "gui/$(id -u)/io.github.kvandake.ai-dokploy-plugin" | grep 'pid ='
```

Look for one enabled `dokploy` HTTP connection. Open two Codex chats and ask for the names of projects accessible through Dokploy. The LaunchAgent PID should stay the same. A working ping verifies the local connection. A successful project query also verifies remote credentials.

| Skill | Example request |
| --- | --- |
| `dokploy` | List the staging applications and domains for my project. |
| `deploy` | Check the configured source and deploy the requested revision to staging. |
| `deploy-debug` | Diagnose the latest failed build without restarting anything. |

The default `deploy` preset includes project, environment, server, application, Compose, domain and deployment tools. Choose `--preset minimal`, `core`, `deploy` or `all` during installation or update. Presets limit tool visibility. Dokploy API key permissions control access. Even a small preset can include write operations.

## Update or remove

```sh
git pull --ff-only
./scripts/update.sh
# Or remove the local marketplace, plugin, service and runtime
./scripts/uninstall.sh
```

Updates use the current checkout and preserve settings. Re-run the update after changing the path to Node. Uninstall retains both private files in `~/.config/ai-dokploy-plugin/`. Delete that directory separately if retiring the credentials. To roll back, re-enable the previous MCP entry and restart Codex.

## Design and limits

- The LaunchAgent runs the managed copy in `~/Library/Application Support/ai-dokploy-plugin/`. Each HTTP request uses a stateless MCP transport. The SDK forwards tool calls to a shared in-memory Dokploy server with independent request IDs. This connector supports tools only.
- The service binds to `127.0.0.1:47681/mcp`, checks Host and a random bearer token, and rejects browser Origin headers. A short-lived header helper reads `headers.json`. The Dokploy API key stays in `config.json`. Both files are plaintext with mode 0600 in a 0700 directory. Processes running as the same user can read them. Use a trusted Mac and trusted clients.
- The HTTP listener caps requests at 512 KiB, array lengths at 256 and nesting at 32 levels before schema validation. Upstream `@dokploy/mcp@0.30.7` requires Zod 3. npm audit still flags [GHSA-mrhx-c7xc-m3w5](https://github.com/advisories/GHSA-mrhx-c7xc-m3w5) through this dependency. The limits reduce exposure and can reject large configurations. Recheck the upstream version before upgrading.
- The connector imports the pinned package's server factory directly. It does not expose Dokploy's standalone HTTP listener. The lockfile uses the SDK's supported Node adapter 2.x via an override. Repeat integration tests whenever changing package versions.
- The service runs while logged in. Tool presets and credentials are shared across chats. Concurrent calls are independent and can still target the same deployment. Avoid launching conflicting operations.

## Development

```sh
npm ci --ignore-scripts
npm test
npm run test:codex
# Optional real macOS LaunchAgent cycle with a unique, temporary label
npm run test:codex -- --launchd
```

Use Python 3.11+ as `python3` for the integration test. Run it before installation with port 47681 free. It uses a temporary HOME, mock Dokploy API, real Codex CLI, installer, upgrade and removal. The default test substitutes process launch for launchctl. The optional mode also exercises macOS job control. No real API key is required. The RSS snapshot covers the shared service only.
