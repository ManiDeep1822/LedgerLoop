import { z } from 'zod';

const count = (value, fallback, max) => z.coerce.number().int().min(1).max(max).parse(value || fallback);

export function usageBudget(ledger, env = process.env, now = Date.now) {
  const minute = count(env.TOOLSWAP_HANDOVERS_PER_MINUTE, 6, 60_000);
  const day = count(env.TOOLSWAP_HANDOVERS_PER_DAY, 60, 1_000_000);
  const writes = count(env.TOOLSWAP_TRIALS_PER_MINUTE, 10, 60_000);

  return (operation, res) => {
    const wait = operation === 'trial'
      ? ledger.reserveUsage(operation, now(), writes)
      : ledger.reserveUsage(operation, now(), minute, day);
    if (wait > 0) {
      res.set('Retry-After', String(Math.ceil(wait / 1000)));
      res.status(429).json({ error: 'Workspace usage limit reached. Try again after ' + Math.ceil(wait / 1000) + ' seconds.' });
      return false;
    }
    return true;
  };
}
