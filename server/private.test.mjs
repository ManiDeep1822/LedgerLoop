import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { once } from 'node:events';
import { test } from 'node:test';
import { mkdtemp, rm } from 'node:fs/promises';
import { join } from 'node:path';
import { tmpdir } from 'node:os';
import { privateAccess } from './access.mjs';
import { usageBudget } from './budget.mjs';
import { createApp } from './index.mjs';
import { trialLedger } from './trials.mjs';

test('private workspaces deny anonymous and cross-shop requests, preserve retry, and throttle use', async t => {
  const key = 'a'.repeat(64);
  const origin = 'https://test.toolswap.invalid';
  const hash = createHash('sha256').update(key).digest('hex');
  const access = privateAccess({
    TOOLSWAP_MODE: 'production', TOOLSWAP_ORIGIN: origin, HINDSIGHT_BANK_PREFIX: 'isolated-test',
    HINDSIGHT_API_KEY: 'test-only', GROQ_API_KEY: 'test-only',
    TOOLSWAP_SHOPS: JSON.stringify([{ id: 'alpha', name: 'Alpha', keyHash: hash }, { id: 'beta', name: 'Beta', keyHash: hash }]),
  });
  let retains = 0;
  let recalls = 0;
  const memory = { mode: 'test', async retain() { retains++; }, async recall() { recalls++; return []; } };
  const ledger = trialLedger(':memory:');
  t.after(() => ledger.close());
  const budget = usageBudget(ledger, { TOOLSWAP_HANDOVERS_PER_MINUTE: '1' });
  const server = createApp(memory, access, { ledger, budget }).listen(0, '127.0.0.1');
  await once(server, 'listening');
  t.after(() => new Promise(resolve => server.close(resolve)));
  const base = 'http://127.0.0.1:' + server.address().port;
  let cookie;
  const request = (path, method = 'GET', body, from = origin) => fetch(base + path, {
    method,
    headers: { origin: from, 'content-type': 'application/json', ...(cookie ? { cookie } : {}) },
    body: body && JSON.stringify(body),
  });
  const setup = { shop: 'alpha', line: 'P1', format: 'Carton 250', fixture: 'Guide G14' };
  const trial = { ...setup, date: '2026-12-15T10:00:00Z', substitute: 'G21', result: 'fail', note: 'Misaligned.' };
  assert.equal((await request('/api/setups')).status, 401);
  assert.equal((await request('/api/briefs', 'POST', { ...setup, memory: 'on' })).status, 401);
  assert.equal((await request('/api/trials/TS-proof', 'PUT', trial)).status, 401);
  assert.equal((await request('/api/session', 'POST', { shop: 'alpha', key }, 'https://wrong.invalid')).status, 403);
  const login = await request('/api/session', 'POST', { shop: 'alpha', key });
  assert.equal(login.status, 200);
  const header = login.headers.get('set-cookie');
  assert.match(header, /HttpOnly/);
  assert.match(header, /Secure/);
  assert.match(header, /SameSite=Strict/);
  cookie = header.split(';')[0];
  assert.deepEqual(await (await request('/api/setups')).json(), { setups: [], provider: 'test' });
  assert.equal((await request('/api/briefs', 'POST', { ...setup, shop: 'beta', memory: 'on' })).status, 403);
  assert.equal((await request('/api/trials/TS-proof', 'PUT', { ...trial, shop: 'beta' })).status, 403);
  assert.equal((await request('/api/trials/TS-proof', 'PUT', trial)).status, 200);
  assert.equal((await request('/api/trials/TS-proof', 'PUT', trial)).status, 200);
  assert.equal((await request('/api/trials/TS-proof', 'PUT', { ...trial, result: 'pass' })).status, 409);
  assert.equal(retains, 1);
  assert.deepEqual((await (await request('/api/setups')).json()).setups, [setup]);
  const waiting = await request('/api/briefs', 'POST', { ...setup, memory: 'on' });
  assert.equal(waiting.status, 200);
  assert.equal((await waiting.json()).status, 'awaiting-recall');
  const limited = await request('/api/briefs', 'POST', { ...setup, memory: 'on' });
  assert.equal(limited.status, 429);
  assert.ok(Number(limited.headers.get('retry-after')) > 0);
  assert.equal(recalls, 1);
  assert.equal((await request('/api/sign-out', 'POST')).status, 200);
  assert.equal((await request('/api/setups')).status, 401);
});

test('rolling provider budgets survive opening a new ledger and expire at their window boundary', async () => {
  const folder = await mkdtemp(join(tmpdir(), 'toolswap-budget-'));
  const file = join(folder, 'trials.sqlite');
  const now = 1_000_000_000;
  let ledger;
  try {
    ledger = trialLedger(file);
    assert.equal(ledger.reserveUsage('handover', now, 1, 2), 0);
    assert.equal(ledger.reserveUsage('trial', now, 1), 0);
    ledger.close();
    ledger = trialLedger(file);
    assert.equal(ledger.reserveUsage('handover', now + 1000, 1, 2), 59_000);
    assert.equal(ledger.reserveUsage('trial', now + 1000, 1), 59_000);
    assert.equal(ledger.reserveUsage('handover', now + 60_000, 1, 2), 0);
    assert.equal(ledger.reserveUsage('handover', now + 120_000, 1, 2), 86_280_000);
    assert.equal(ledger.reserveUsage('handover', now + 86_400_000, 1, 2), 0);
  } finally {
    ledger?.close();
    await rm(folder, { recursive: true, force: true });
  }
});

test('a failed provider write can be retried after restart without replacing its original outcome', async () => {
  const folder = await mkdtemp(join(tmpdir(), 'toolswap-ledger-'));
  const file = join(folder, 'trials.sqlite');
  const trial = { shop: 'alpha', id: 'TS-durable', line: 'P1', format: 'Box', fixture: 'Guide', result: 'fail' };
  let ledger;
  let successfulWrites = 0;
  try {
    ledger = trialLedger(file);
    await assert.rejects(ledger.save(trial, { async retain() { throw new Error('timeout'); } }), /timeout/);
    assert.deepEqual(ledger.setups(trial.shop), []);
    ledger.close();
    ledger = trialLedger(file);
    const memory = { async retain() { successfulWrites++; } };
    assert.equal(await ledger.save({ ...trial, result: 'pass' }, memory), false);
    assert.equal(await ledger.save(trial, memory), true);
    ledger.close();
    ledger = trialLedger(file);
    assert.equal(await ledger.save(trial, memory), true);
    assert.equal(successfulWrites, 1);
  } finally {
    ledger?.close();
    await rm(folder, { recursive: true, force: true });
  }
});
