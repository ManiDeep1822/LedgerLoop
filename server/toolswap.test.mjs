import { test } from 'node:test';
import assert from 'node:assert/strict';
import { mkdtemp, rm } from 'node:fs/promises';
import { tmpdir } from 'node:os';
import { join } from 'node:path';
import { once } from 'node:events';
import { createApp } from './index.mjs';
import { localMemory } from './memory.mjs';
import { setups } from './fixtures.mjs';
import { brief, selectEvidence } from './brief.mjs';

test('HTTP handover persists across app instances, isolates shops and retries by ID', async t => {
  const folder = await mkdtemp(join(tmpdir(), 'toolswap-'));
  t.after(() => rm(folder, { recursive: true, force: true }));
  const file = join(folder, 'trials.json');
  const setup = setups[0];
  const id = 'TS-CORRECTION';
  const record = { ...setup, substitute: 'Guide G21', result: 'fail', note: 'Trial failed alignment.', date: '2026-12-15T10:00:00Z' };

  async function withApp(action) {
    const server = createApp(localMemory(file)).listen(0, '127.0.0.1');
    await once(server, 'listening');
    try {
      await action(async (path, body, method = 'POST') => {
        const response = await fetch('http://127.0.0.1:' + server.address().port + path, {
          method, headers: { 'Content-Type': 'application/json' }, body: JSON.stringify(body),
        });
        return [response.status, await response.json()];
      });
    } finally {
      await new Promise((resolve, reject) => server.close(error => error ? reject(error) : resolve()));
    }
  }

  await withApp(async send => {
    const [, off] = await send('/api/briefs', { ...setup, memory: 'off' });
    assert.deepEqual(off.evidence.exact, []);
    const [, on] = await send('/api/briefs', { ...setup, memory: 'on' });
    assert.equal(on.evidence.exact[0].id, 'TS-104');
    assert.equal(on.evidence.exact.some(trial => trial.shop === 'harbor'), false);
    assert.equal((await send('/api/trials/' + id, record, 'PUT'))[0], 200);
    assert.equal((await send('/api/trials/' + id, record, 'PUT'))[0], 200);
    assert.equal((await send('/api/trials/TS-104', record, 'PUT'))[0], 400);
  });

  await withApp(async send => {
    const [, on] = await send('/api/briefs', { ...setup, memory: 'on' });
    assert.equal(on.evidence.exact[0].result, 'fail');
    assert.equal(on.evidence.exact.filter(trial => trial.id === id).length, 1);
    assert.match(on.verifiedSummary, /earlier pass/);
    const [, unknown] = await send('/api/briefs', { ...setup, format: 'New format', memory: 'on' });
    assert.equal(unknown.status, 'no-match');
    assert.equal((await send('/api/briefs', { ...setup, memory: 'invalid' }))[0], 400);
  });
});

test('evidence rejects malformed and cross-shop documents and sorts exact matches first', () => {
  const record = { ...setups[0], id: 'A1', date: '2026-12-15T10:00:00Z', substitute: 'Guide G21', result: 'revoked', note: 'Superseded by inspection.' };
  const result = selectEvidence(setups[0], [null, { ...record, shop: 'harbor' }, { ...record, line: 'P3', id: 'R1' }, record]);
  assert.deepEqual(result.exact.map(trial => trial.id), ['A1']);
  assert.deepEqual(result.related.map(trial => trial.id), ['R1']);
});

test('an unavailable memory provider produces neither a draft nor a no-match claim', async () => {
  const memory = {
    async recall() { throw new Error('Provider unavailable'); },
  };
  assert.deepEqual(await brief(memory, setups[0], 'on'), {
    draft: '',
    generation: 'skipped',
    status: 'unavailable',
    evidence: { exact: [], related: [] },
    verifiedSummary: '',
  });
});
