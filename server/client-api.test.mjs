import { test } from 'node:test';
import assert from 'node:assert/strict';
import { newTrialId, request } from '../src/api.ts';

test('save handles an empty success and preserves meaningful errors for retries', async t => {
  const fetch = t.mock.method(globalThis, 'fetch', async () => new Response(null, { status: 204 }));
  await request('/api/trials/TS-example', 'PUT', {});

  fetch.mock.mockImplementation(async () => new Response('<html>Proxy error</html>', { status: 502 }));
  await assert.rejects(request('/api/trials/TS-example', 'PUT', {}), /HTTP 502/);

  fetch.mock.mockImplementation(async () => Response.json({ error: 'Retry this trial.' }, { status: 503 }));
  await assert.rejects(request('/api/trials/TS-example', 'PUT', {}), /Retry this trial/);
});

test('trial IDs only require the crypto API available over plain HTTP', () => {
  const source = { getRandomValues: crypto.getRandomValues.bind(crypto) };
  const id = newTrialId(source);
  assert.match(id, /^TS-[a-f0-9]{32}$/);
  assert.notEqual(id, newTrialId(source));
});
