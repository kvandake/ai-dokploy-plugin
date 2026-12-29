// Invoked only by the disposable Codex profile test.
import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { execFileSync } from 'node:child_process';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StreamableHTTPClientTransport } from '@modelcontextprotocol/sdk/client/streamableHttp.js';

const [url, pid] = process.argv.slice(2);
assert.equal(url, 'http://127.0.0.1:47681/mcp');
const headers = JSON.parse(readFileSync(process.env.HOME + '/.config/ai-dokploy-plugin/headers.json'));
const clients = Array.from({ length: 18 }, (_, i) => new Client({ name: 'client-' + i, version: '1' }));
try {
  await Promise.all(clients.map(async client => {
    await client.connect(new StreamableHTTPClientTransport(new URL(url), { requestInit: { headers } }));
    await client.listTools();
    const result = await client.callTool({ name: 'project-all', arguments: {} });
    assert.ok(result.content[0].text.includes('local-test-only'));
  }));
  const rss = Number(execFileSync('/bin/ps', ['-p', pid, '-o', 'rss='], { encoding: 'utf8' }));
  console.log('18 parallel clients, service RSS snapshot:', (rss / 1024).toFixed(1), 'MiB');
} finally {
  await Promise.allSettled(clients.map(client => client.close()));
}
