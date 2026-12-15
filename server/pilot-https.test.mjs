import assert from 'node:assert/strict';
import { createHash } from 'node:crypto';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { test } from 'node:test';
import { privateAccess } from './access.mjs';
import { createApp } from './index.mjs';
import { trialLedger } from './trials.mjs';
import { validationCertificate, withValidationHttps } from './validation-tls.mjs';

test('private pilot saves and recalls through verified HTTPS in a fresh session', async t => {
  const folder = await mkdtemp(join(tmpdir(), 'toolswap-pilot-'));
  t.after(() => rm(folder, { recursive: true, force: true }));
  const groqKey = process.env.GROQ_API_KEY;
  delete process.env.GROQ_API_KEY;
  t.after(() => {
    if (groqKey !== undefined) process.env.GROQ_API_KEY = groqKey;
  });
  const certificate = await validationCertificate(folder);
  const key = 'c'.repeat(64);
  const env = {
    TOOLSWAP_MODE: 'production', HINDSIGHT_BANK_PREFIX: 'tls-test',
    HINDSIGHT_API_KEY: 'test-only', GROQ_API_KEY: 'test-only',
    TOOLSWAP_SHOPS: JSON.stringify([{
      id: 'pilot', name: 'Pilot', keyHash: createHash('sha256').update(key).digest('hex'),
    }]),
  };
  const setup = { shop: 'pilot', line: 'P1', format: 'Carton 250', fixture: 'Guide G14' };
  const trial = { ...setup, id: 'TS-tls', date: '2026-12-15T10:00:00Z', substitute: 'G21', result: 'fail', note: 'Misaligned.' };
  const records = new Map();

  async function run(action) {
    const ledger = trialLedger(join(folder, 'pilot.sqlite'));
    const memory = {
      mode: 'simulated-provider',
      async retain(record) { records.set(record.id, record); },
      async recall() { return [...records.values()]; },
    };
    try {
      return await withValidationHttps(certificate, origin =>
        createApp(memory, privateAccess({ ...env, TOOLSWAP_ORIGIN: origin }), { ledger }), action);
    } finally {
      ledger.close();
    }
  }

  async function signIn(send) {
    const response = await send('/api/session', 'POST', { shop: setup.shop, key });
    assert.equal(response.status, 200);
    const cookie = response.headers['set-cookie'][0];
    assert.match(cookie, /^__Host-toolswap=/);
    assert.match(cookie, /; Secure(?:;|$)/);
    return cookie.split(';')[0];
  }

  const firstCookie = await run(async send => {
    const cookie = await signIn(send);
    assert.equal((await send('/api/trials/' + trial.id, 'PUT', trial, cookie)).status, 200);
    return cookie;
  });
  await run(async send => {
    assert.equal((await send('/api/setups', 'GET', undefined, firstCookie)).status, 401);
    const secondCookie = await signIn(send);
    assert.notEqual(secondCookie, firstCookie);
    assert.deepEqual((await send('/api/setups', 'GET', undefined, secondCookie)).json().setups, [setup]);
    const response = await send('/api/briefs', 'POST', { ...setup, memory: 'on' }, secondCookie);
    assert.equal(response.status, 200);
    const handover = response.json();
    assert.equal(handover.status, 'simulated-provider');
    assert.deepEqual(handover.evidence.exact, [trial]);
    assert.match(handover.draft, /\[TS-tls\]/);
  });
});
