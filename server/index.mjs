import express from 'express';
import { resolve } from 'node:path';
import { fileURLToPath } from 'node:url';
import { z } from 'zod';
import { brief, outcomeSchema, setupSchema } from './brief.mjs';
import { fixtures, setups } from './fixtures.mjs';
import { configuredMemory } from './memory.mjs';
import { privateAccess } from './access.mjs';
import { usageBudget } from './budget.mjs';
import { trialLedger } from './trials.mjs';

const draftSchema = setupSchema.extend({ memory: z.enum(['on', 'off']) });

export function createApp(memory = configuredMemory(), access = privateAccess(), {
  ledger = access && trialLedger(process.env.TOOLSWAP_TRIAL_DB),
  budget = access && usageBudget(ledger),
} = {}) {
  const app = express();
  app.disable('x-powered-by');
  app.use(express.json({ limit: '16kb' }));
  if (access) access.install(app);
  else app.get('/api/session', (_req, res) => res.json({ private: false, shop: null }));
  app.get('/api/setups', (_req, res) => res.json({
    setups: access ? ledger.setups(res.locals.shop.id) : setups,
    provider: memory.mode,
  }));
  app.post('/api/briefs', async (req, res) => {
    const parsed = draftSchema.safeParse(req.body);
    if (!parsed.success) return res.status(400).json({ error: 'Choose a shop and specify the line, format and fixture.' });
    const { memory: mode, ...setup } = parsed.data;
    if (access ? setup.shop !== res.locals.shop.id : !setups.some(item => item.shop === setup.shop)) {
      return res.status(403).json({ error: 'This shop is outside your workspace.' });
    }
    if (budget && mode === 'on' && !budget('handover', res)) return;
    res.json(await brief(memory, setup, mode, () => ledger?.latestId(setup)));
  });
  app.put('/api/trials/:id', async (req, res) => {
    const parsed = outcomeSchema.safeParse(req.body);
    const id = req.params.id;
    if (!parsed.success || !/^TS-[a-z0-9-]{2,70}$/i.test(id) || fixtures.some(item => item.id === id)) {
      return res.status(400).json({ error: 'Provide a valid new trial ID, timestamp and complete outcome.' });
    }
    const trial = { ...parsed.data, id };
    if (access ? trial.shop !== res.locals.shop.id : !setups.some(item => item.shop === trial.shop)) {
      return res.status(403).json({ error: 'This shop is outside your workspace.' });
    }
    if (budget && !budget('trial', res)) return;
    try {
      if (ledger) {
        if (!await ledger.save(trial, memory)) {
          return res.status(409).json({ error: 'This trial ID belongs to an earlier submission that may already be stored. To save the edited details, start a new trial.' });
        }
      } else {
        await memory.retain(trial);
      }
      res.json({ saved: true, trial, provider: memory.mode });
    } catch {
      res.status(503).json({ error: 'The memory service could not confirm the save. Retry this trial.' });
    }
  });
  app.use('/api', (_req, res) => res.status(404).json({ error: 'Unknown API endpoint.' }));
  app.use(express.static(resolve('dist')));
  app.use((error, _req, res, _next) => {
    const status = error.status === 400 || error.status === 413 ? error.status : 500;
    res.status(status).json({ error: status === 500 ? 'Unexpected server error.' : 'Invalid request body.' });
  });
  return app;
}

if (process.argv[1] && resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  const port = Number(process.env.PORT || 4173);
  createApp().listen(port, process.env.TOOLSWAP_HOST || '127.0.0.1', () => console.log('ToolSwap listening on port ' + port));
}
