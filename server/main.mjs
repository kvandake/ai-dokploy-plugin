import { readFileSync, lstatSync } from 'node:fs';
import { homedir } from 'node:os';
import { join } from 'node:path';
import { createService } from './service.mjs';
import mcp from '../plugins/dokploy/.mcp.json' with { type: 'json' };

const dir = join(homedir(), '.config', 'ai-dokploy-plugin');
function readPrivate(name) {
  const path = join(dir, name);
  const stat = lstatSync(path);
  if (!stat.isFile() || stat.uid !== process.getuid() || (stat.mode & 0o077)) {
    throw Error('Expected private configuration');
  }
  return JSON.parse(readFileSync(path, 'utf8'));
}

async function start() {
  const { url, apiKey, preset } = readPrivate('config.json');
  const { Authorization } = readPrivate('headers.json');
  const target = new URL(url);
  if (target.username || target.password || target.search || target.hash ||
      !(target.protocol === 'https:' || (target.protocol === 'http:' &&
        ['localhost', '127.0.0.1', '[::1]'].includes(target.hostname)))) throw Error('Invalid Dokploy URL');
  if (!apiKey || !['minimal', 'core', 'deploy', 'all'].includes(preset)) throw Error('Invalid configuration');
  Object.assign(process.env, {
    DOKPLOY_URL: url, DOKPLOY_API_KEY: apiKey, DOKPLOY_TOOL_PRESET: preset,
    DOKPLOY_ENABLED_TAGS: '', DOKPLOY_DISABLED_TAGS: '', DOKPLOY_REDACT_ENV: 'true'
  });
  // Upstream writes tool arguments to stderr. Do not retain request data.
  console.error = () => {};
  const http = await createService(Authorization);
  const { port } = new URL(mcp.mcpServers.dokploy.url);
  http.on('error', () => process.exit(1));
  http.listen(Number(port), '127.0.0.1');
  for (const signal of ['SIGINT', 'SIGTERM']) {
    process.once(signal, () => {
      http.close();
      setTimeout(() => process.exit(0), 5000).unref();
    });
  }
}
start().catch(() => {
  process.stderr.write('Cannot start Dokploy MCP. Check config, permissions and dependencies.\n');
  process.exitCode = 1;
});
