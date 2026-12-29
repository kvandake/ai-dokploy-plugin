import { test } from 'node:test';
import assert from 'node:assert/strict';
import { createServer } from 'node:http';
import { randomBytes } from 'node:crypto';
import { once } from 'node:events';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { StreamableHTTPClientTransport } from '@modelcontextprotocol/sdk/client/streamableHttp.js';
import { createService } from '../server/service.mjs';

async function listen(t, http) {
  http.listen(0, '127.0.0.1');
  await once(http, 'listening');
  t.after(() => http.close());
  return 'http://127.0.0.1:' + http.address().port;
}

test('one Dokploy registry, isolated clients and local access only', async t => {
  const calls = [];
  const key = randomBytes(24).toString('hex');
  const mock = createServer((req, res) => {
    assert.equal(req.headers['x-api-key'], key);
    const url = new URL(req.url, 'http://localhost');
    assert.equal(url.pathname, '/api/project.one');
    const projectId = url.searchParams.get('projectId');
    calls.push(projectId);
    res.writeHead(200, { 'Content-Type': 'application/json' });
    setTimeout(() => res.end(JSON.stringify({ projectId })), 10);
  });
  const api = await listen(t, mock);
  const authorization = 'Bearer ' + randomBytes(32).toString('hex');
  Object.assign(process.env, {
    DOKPLOY_URL: api, DOKPLOY_API_KEY: key, DOKPLOY_TOOL_PRESET: 'deploy',
    DOKPLOY_CUSTOM_HEADERS: '{}', DOKPLOY_ENABLED_TAGS: '', DOKPLOY_DISABLED_TAGS: '',
    NO_PROXY: '127.0.0.1'
  });
  t.mock.method(console, 'error', () => {});
  const http = await createService(authorization);
  const url = new URL('/mcp', await listen(t, http));
  const post = headers => fetch(url, { method: 'POST', headers });
  assert.equal((await post({})).status, 401);
  assert.equal((await post({ authorization: 'Bearer invalid' })).status, 401);
  assert.equal((await post({ authorization, origin: 'https://example.org' })).status, 403);
  assert.equal((await fetch(url, { headers: { authorization } })).status, 405);
  for (const body of [JSON.stringify({ items: Array(257).fill(1) }), 'x'.repeat(530000)]) {
    const response = await fetch(url, { method: 'POST', headers: { authorization }, body });
    assert.equal(response.status, 413);
  }
  assert.equal(calls.length, 0);

  const clients = Array.from({ length: 18 }, (_, i) =>
    new Client({ name: 'test-' + i, version: '1' }));
  t.after(() => Promise.all(clients.map(client => client.close())));
  await Promise.all(clients.map(async (client, i) => {
    await client.connect(new StreamableHTTPClientTransport(url, {
      requestInit: { headers: { authorization } }
    }));
    const { tools } = await client.listTools();
    for (const name of ['project-all','project-one','application-deploy','compose-deploy','deployment-readLogs']) {
      assert.ok(tools.some(tool => tool.name === name), name);
    }
    const projectId = 'project-' + i + '-test';
    const result = await client.callTool({ name: 'project-one', arguments: { projectId } });
    assert.ok(!result.isError);
    assert.ok(result.content[0].text.includes(projectId));
    assert.ok(!JSON.stringify(result).includes(key));
  }));
  assert.equal(calls.length, clients.length);
  assert.equal(new Set(calls).size, clients.length);
});
