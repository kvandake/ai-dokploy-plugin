import { timingSafeEqual } from 'node:crypto';
import { createServer } from 'node:http';
import { Client } from '@modelcontextprotocol/sdk/client/index.js';
import { InMemoryTransport } from '@modelcontextprotocol/sdk/inMemory.js';
import { Server } from '@modelcontextprotocol/sdk/server/index.js';
import { StreamableHTTPServerTransport } from '@modelcontextprotocol/sdk/server/streamableHttp.js';
import { CallToolRequestSchema, ListToolsRequestSchema } from '@modelcontextprotocol/sdk/types.js';
import pkg from '../package.json' with { type: 'json' };

const identity = { name: pkg.name, version: pkg.version };

// Limit work before the provider validates the arguments with Zod 3.
function bounded(value, depth = 0) {
  if (!value || typeof value !== 'object') return true;
  if (depth > 32 || (Array.isArray(value) && value.length > 256)) return false;
  return Object.values(value).every(item => bounded(item, depth + 1));
}

export async function createService(authorization) {
  if (!/^Bearer [a-f0-9]{64}$/.test(authorization)) throw Error('Invalid local token');
  const expected = Buffer.from(authorization);
  // One upstream registry, one set of schemas. The SDK assigns unique upstream
  // request IDs even when simultaneous Codex sessions reuse the same IDs.
  const { createServer: createDokploy } = await import('@dokploy/mcp/build/server.js');
  const { default: api } = await import('@dokploy/mcp/build/utils/apiClient.js');
  api.defaults.maxRedirects = 0;
  const upstream = createDokploy();
  const client = new Client(identity);
  const [a, b] = InMemoryTransport.createLinkedPair();
  await upstream.connect(a);
  await client.connect(b);
  const tools = await client.listTools();

  const http = createServer(async (req, res) => {
    const reject = status => { res.writeHead(status).end(); };
    if (req.headers.host !== '127.0.0.1:' + req.socket.localPort ||
        req.headers.origin !== undefined) return reject(403);
    if (req.url !== '/mcp') return reject(404);
    const supplied = Buffer.from(req.headers.authorization ?? '');
    if (expected.length !== supplied.length || !timingSafeEqual(expected, supplied)) return reject(401);
    if (req.method !== 'POST') return res.writeHead(405, { Allow: 'POST' }).end();

    let body;
    try {
      const chunks = [];
      let size = 0;
      for await (const chunk of req) {
        size += chunk.length;
        if (size > 512 * 1024) return reject(413);
        chunks.push(chunk);
      }
      body = JSON.parse(Buffer.concat(chunks).toString('utf8'));
      if (!bounded(body)) return reject(413);
    } catch {
      return reject(400);
    }

    // Dokploy exposes tools only. Stateless HTTP avoids retaining a session
    // and a full schema registry per tab, even if a client disconnects abruptly.
    const transport = new StreamableHTTPServerTransport({
      sessionIdGenerator: undefined, enableJsonResponse: true
    });
    const server = new Server(identity, { capabilities: { tools: {} } });
    server.setRequestHandler(ListToolsRequestSchema, async () => tools);
    server.setRequestHandler(CallToolRequestSchema, ({ params }, { signal }) =>
      client.callTool({ name: params.name, arguments: params.arguments }, undefined, { signal }));
    res.once('close', () => { void server.close().catch(() => {}); });
    try {
      await server.connect(transport);
      await transport.handleRequest(req, res, body);
    } catch {
      if (!res.headersSent) reject(500);
      else res.end();
    }
  });
  http.on('close', () => { void client.close(); });
  return http;
}
