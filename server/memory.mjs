import { mkdir, readFile, rename, writeFile } from 'node:fs/promises';
import { dirname } from 'node:path';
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

  return {
    mode: 'hindsight',
    async create(shop) {
      await client.createBank(bank(shop), { name: 'ToolSwap ' + shop, signal: timeout() });
    },
    async retain(trial) {
      await client.retain(bank(trial.shop), JSON.stringify(trial), {
        documentId: trial.id,
        context: 'Verified packaging changeover trial with its original supervisor note',
        timestamp: trial.date,
        async: false,
        signal: timeout(),
      });
    },
    async recall(setup) {
      const bankId = bank(setup.shop);
      const query = ['Verified substitute trial outcomes', setup.line, setup.format, setup.fixture].join(' ');
      const result = await client.recall(bankId, query, {
        types: ['world', 'experience'], maxTokens: 2400, signal: timeout(),
      });
      const ids = [...new Set(result.results.map(item => item.document_id).filter(Boolean))].slice(0, 12);
      return Promise.all(ids.map(async id => {
        const doc = await client.getDocument(bankId, id, { signal: timeout() });
        return JSON.parse(doc.original_text);
      }));
    },
  };
}

export const configuredMemory = () =>
  process.env.HINDSIGHT_API_KEY ? hindsightMemory() : localMemory();
