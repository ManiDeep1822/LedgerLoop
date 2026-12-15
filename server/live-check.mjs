import assert from 'node:assert/strict';
import { createHash, randomBytes } from 'node:crypto';
import { mkdtemp, rm } from 'node:fs/promises';
import { once } from 'node:events';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { setTimeout } from 'node:timers/promises';
import { privateAccess } from './access.mjs';
import { createApp } from './index.mjs';
import { hindsightMemory } from './memory.mjs';
import { trialLedger } from './trials.mjs';

if (!process.env.HINDSIGHT_API_KEY || !process.env.GROQ_API_KEY) {
  console.error('Live verification requires HINDSIGHT_API_KEY and GROQ_API_KEY in the local environment.');
  process.exit(1);
}

const run = randomBytes(6).toString('hex');
const shop = 'validation';
const key = randomBytes(32).toString('hex');
const origin = 'https://toolswap-live-check.invalid';
const env = {
  ...process.env,
  TOOLSWAP_MODE: 'production',
  TOOLSWAP_ORIGIN: origin,
  TOOLSWAP_SHOPS: JSON.stringify([{ id: shop, name: 'Synthetic verification shop', keyHash: createHash('sha256').update(key).digest('hex') }]),
  HINDSIGHT_BANK_PREFIX: 'toolswap-live-check-' + run,
};
const setup = { shop, line: 'Line QA-' + run, format: 'Carton 250', fixture: 'Guide G14' };
const id = 'TS-' + run;
const trial = { ...setup, substitute: 'Guide G21', result: 'fail',
  note: 'Synthetic validation trial. Empty cartons drifted at the infeed.', date: new Date().toISOString() };
const folder = await mkdtemp(join(tmpdir(), 'toolswap-live-'));
const file = join(folder, 'trials.sqlite');

async function withSession(action) {
  const ledger = trialLedger(file);
  const memory = hindsightMemory(env);
  const server = createApp(memory, privateAccess(env), { ledger }).listen(0, '127.0.0.1');
  await once(server, 'listening');
  const base = 'http://127.0.0.1:' + server.address().port;
  async function send(path, method, body, cookie) {
    return fetch(base + path, {
      method, headers: { origin, 'content-type': 'application/json', ...(cookie ? { cookie } : {}) },
      body: body && JSON.stringify(body),
    });
  }
  try {
    const login = await send('/api/session', 'POST', { shop, key });
    assert.equal(login.status, 200, 'Login failed');
    const cookie = login.headers.get('set-cookie')?.split(';')[0];
    assert.ok(cookie);
    return await action((path, method, body) => send(path, method, body, cookie), memory, cookie);
  } finally {
    await new Promise((resolve, reject) => server.close(error => error ? reject(error) : resolve()));
    ledger.close();
  }
}

try {
  console.log('Creating isolated synthetic Hindsight bank: ' + env.HINDSIGHT_BANK_PREFIX + '-' + shop);
  const oldCookie = await withSession(async (send, memory, cookie) => {
    await memory.create(shop);
    assert.equal((await send('/api/trials/' + id, 'PUT', trial)).status, 200, 'Live save failed');
    assert.equal((await send('/api/trials/' + id, 'PUT', trial)).status, 200, 'Identical retry failed');
    return cookie;
  });
  await withSession(async (send, memory, cookie) => {
    assert.notEqual(cookie, oldCookie, 'Expected a new authenticated session');
    let found = false;
    for (let attempt = 0; attempt < 4 && !found; attempt++) {
      if (attempt) await setTimeout(5000);
      const result = await memory.recall(setup);
      found = (Array.isArray(result) ? result : result.records).some(item => item.id === id);
    }
    assert.ok(found, 'The saved trial did not appear in Hindsight recall within the check window');
    const response = await send('/api/briefs', 'POST', { ...setup, memory: 'on' });
    assert.equal(response.status, 200);
    const brief = await response.json();
    assert.equal(brief.status, 'hindsight', 'Expected Hindsight evidence');
    assert.equal(brief.evidence.exact[0]?.id, id, 'Expected newly saved trial first');
    assert.equal(brief.evidence.exact[0]?.result, 'fail');
    assert.equal(brief.generation, 'groq', 'Groq must succeed without fallback');
    assert.ok(brief.draft.includes('[' + id + ']'), 'Groq draft must cite the saved trial');
    console.log(JSON.stringify({ result: 'passed', newAuthenticatedSession: true, trialId: id, quota: brief.quota }));
  });
} catch (error) {
  console.error('Live verification failed:', error.code === 'ERR_ASSERTION' ? error.message : (error.name || 'Error'));
  process.exitCode = 1;
} finally {
  await rm(folder, { recursive: true, force: true });
}
