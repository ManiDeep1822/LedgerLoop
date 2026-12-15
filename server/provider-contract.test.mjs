import assert from 'node:assert/strict';
import { once } from 'node:events';
import { createServer } from 'node:http';
import { test } from 'node:test';
import { brief } from './brief.mjs';
import { hindsightMemory } from './memory.mjs';

const setup = { shop: 'alpha', line: 'P1', format: 'Carton 250', fixture: 'Guide G14' };
const trial = {
  ...setup, id: 'TS-contract', date: '2026-12-15T10:00:00Z',
  substitute: 'Guide G21', result: 'fail', note: 'Misaligned at the infeed.',
};

test('Hindsight SDK retains an exact setup tag and a fresh adapter recalls its original trial', async t => {
  const bankPath = '/v1/default/banks/contract-alpha';
  const requests = [];
  let document;
  let failSource = false;
  const server = createServer(async (req, res) => {
    const chunks = [];
    for await (const chunk of req) chunks.push(chunk);
    const body = chunks.length ? JSON.parse(Buffer.concat(chunks)) : null;
    requests.push({ url: req.url, method: req.method, body, auth: req.headers.authorization });
    res.setHeader('content-type', 'application/json');
    if (req.method === 'POST' && req.url === bankPath + '/memories') {
      [document] = body.items;
      return res.end(JSON.stringify({ success: true, bank_id: 'contract-alpha', items_count: 1, async: false }));
    }
    if (req.method === 'POST' && req.url === bankPath + '/memories/recall') {
      const matches = document && body.tags?.includes(document.tags[0]);
      const results = matches ? [{ id: 'fact', text: trial.note, document_id: document.document_id }] : [];
      if (matches && failSource) results.push({ id: 'unavailable', text: 'Another source', document_id: 'TS-missing' });
      return res.end(JSON.stringify({ results }));
    }
    if (req.method === 'GET' && req.url === bankPath + '/documents/' + trial.id && document) {
      return res.end(JSON.stringify({ id: trial.id, original_text: document.content }));
    }
    res.statusCode = 404;
    res.end(JSON.stringify({ detail: 'Source unavailable' }));
  }).listen(0, '127.0.0.1');
  await once(server, 'listening');
  t.after(() => new Promise(resolve => server.close(resolve)));
  const env = {
    TOOLSWAP_MODE: 'production', HINDSIGHT_BANK_PREFIX: 'contract', HINDSIGHT_API_KEY: 'contract-only',
    HINDSIGHT_BASE_URL: 'http://127.0.0.1:' + server.address().port,
  };

  await hindsightMemory(env).retain(trial);
  assert.equal(document.document_id, trial.id);
  assert.equal(requests[0].body.async, false);
  assert.match(document.tags[0], /^setup-[0-9a-f]{64}$/);
  const fresh = hindsightMemory(env);
  assert.deepEqual(await fresh.recall(setup), [trial]);
  assert.deepEqual(requests[1].body.tags, document.tags);
  assert.equal(requests[1].body.tags_match, 'all_strict');
  assert.ok(requests.every(item => item.auth === 'Bearer contract-only'));

  failSource = true;
  const partial = await brief(fresh, setup, 'on');
  assert.equal(partial.status, 'partial');
  assert.equal(partial.generation, 'skipped');
  assert.deepEqual(partial.evidence.exact, [trial]);
});

test('Groq receives a bounded request, reports numeric quota, and rejects unrelated citations', async t => {
  const previous = process.env.GROQ_API_KEY;
  process.env.GROQ_API_KEY = 'contract-only';
  t.after(() => {
    if (previous === undefined) delete process.env.GROQ_API_KEY;
    else process.env.GROQ_API_KEY = previous;
  });
  let question = 'Can the next shift confirm the alignment record?';
  const fetch = t.mock.method(globalThis, 'fetch', async (url, options) => {
    assert.equal(url, 'https://api.groq.com/openai/v1/chat/completions');
    const body = JSON.parse(options.body);
    assert.equal(body.max_completion_tokens, 450);
    assert.deepEqual(JSON.parse(body.messages[1].content).verifiedTrials, [trial]);
    return Response.json({
      choices: [{ message: { content: question } }],
    }, { headers: {
      'x-ratelimit-limit-requests': '100', 'x-ratelimit-remaining-requests': '42',
      'x-ratelimit-limit-tokens': '8000', 'x-ratelimit-remaining-tokens': '7000',
    } });
  });
  const memory = { mode: 'hindsight', async recall() { return [trial]; } };
  assert.equal((await brief(memory, setup, 'off')).generation, 'template');
  const waiting = await brief(memory, setup, 'on', () => 'TS-newer');
  assert.equal(waiting.status, 'awaiting-recall');
  assert.equal(waiting.draft, '');
  assert.deepEqual(waiting.evidence.exact, [trial]);
  assert.equal(fetch.mock.callCount(), 0);
  const result = await brief(memory, setup, 'on', () => trial.id);
  assert.equal(result.generation, 'groq');
  assert.match(result.draft, /failed in the latest matching trial \[TS-contract\]/);
  assert.match(result.draft, /Follow-up: Can the next shift confirm the alignment record\?/);
  assert.deepEqual(result.quota, {
    limitRequestsPerDay: '100', remainingRequestsPerDay: '42',
    limitTokensPerMinute: '8000', remainingTokensPerMinute: '7000',
  });
  question = 'Should we use the previously approved guide [TS-unrelated]?';
  const fallback = await brief(memory, setup, 'on');
  assert.equal(fallback.generation, 'fallback');
  assert.match(fallback.draft, /\[TS-contract\]/);
});
