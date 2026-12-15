import { mkdir, readFile, rename, writeFile } from 'node:fs/promises';
import { dirname } from 'node:path';
import { createHash } from 'node:crypto';
import { HindsightClient } from '@vectorize-io/hindsight-client';
import { fixtures } from './fixtures.mjs';

export function localMemory(file = '.data/trials.json') {
  let writes = Promise.resolve();

  async function read() {
    try {
      return JSON.parse(await readFile(file, 'utf8'));
    } catch (error) {
      if (error.code === 'ENOENT') return fixtures;
      throw error;
    }
  }

  return {
    mode: 'local',
    async recall(setup) {
      await writes;
      return (await read()).filter(trial => trial.shop === setup.shop);
    },
    retain(trial) {
      const task = writes.then(async () => {
        const current = await read();
        const next = current.filter(item => item.id !== trial.id || item.shop !== trial.shop);
        await mkdir(dirname(file), { recursive: true });
        await writeFile(file + '.tmp', JSON.stringify([...next, trial], null, 2));
        await rename(file + '.tmp', file);
      });
      writes = task.catch(() => {});
      return task;
    },
  };
}

export function hindsightMemory(env = process.env) {
  const client = new HindsightClient({
    baseUrl: env.HINDSIGHT_BASE_URL || 'https://api.hindsight.vectorize.io',
    apiKey: env.HINDSIGHT_API_KEY,
  });
  const bank = shop => (env.HINDSIGHT_BANK_PREFIX || 'toolswap-demo') + '-' + shop;
  const timeout = () => AbortSignal.timeout(25_000);
  const privateMode = env.TOOLSWAP_MODE === 'production';
  const setupTag = item => 'setup-' + createHash('sha256')
    .update(JSON.stringify([item.line, item.format, item.fixture]))
    .digest('hex');

  return {
    mode: 'hindsight',
    async create(shop) {
      await client.createBank(bank(shop), { name: 'ToolSwap ' + shop, signal: timeout() });
    },
    async retain(trial) {
      const result = await client.retain(bank(trial.shop), JSON.stringify(trial), {
        documentId: trial.id,
        context: 'Verified packaging changeover trial with its original supervisor note',
        timestamp: trial.date,
        ...(privateMode ? { tags: [setupTag(trial)] } : {}),
        async: false,
        signal: timeout(),
      });
      if (!result.success || result.async || result.items_count !== 1) {
        throw new Error('Hindsight did not confirm the trial write.');
      }
    },
    async recall(setup) {
      const bankId = bank(setup.shop);
      const query = ['Verified substitute trial outcomes', setup.line, setup.format, setup.fixture].join(' ');
      const recall = options => client.recall(bankId, query, {
        types: ['world', 'experience'], maxTokens: 2400, signal: timeout(), ...options,
      });
      let result = privateMode
        ? await recall({ tags: [setupTag(setup)], tagsMatch: 'all_strict' })
        : await recall();
      if (privateMode && !result.results.some(item => item.document_id)) result = await recall();
      const ids = [...new Set(result.results.map(item => item.document_id).filter(Boolean))].slice(0, 6);
      const records = [];
      let incomplete = false;
      for (let start = 0; start < ids.length; start += 3) {
        const batch = await Promise.allSettled(ids.slice(start, start + 3).map(async id => {
          const doc = await client.getDocument(bankId, id, { signal: timeout() });
          return JSON.parse(doc.original_text);
        }));
        for (const item of batch) {
          if (item.status === 'fulfilled') records.push(item.value);
          else incomplete = true;
        }
      }
      if (incomplete && !records.length) throw new Error('Recalled source documents could not be loaded.');
      return incomplete ? { records, incomplete } : records;
    },
  };
}

export const configuredMemory = () =>
  process.env.HINDSIGHT_API_KEY ? hindsightMemory() : localMemory();
