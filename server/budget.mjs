import { z } from 'zod';

const count = (value, fallback, max) => z.coerce.number().int().min(1).max(max).parse(value || fallback);

export function usageBudget(env = process.env, now = Date.now) {
  const minute = count(env.TOOLSWAP_HANDOVERS_PER_MINUTE, 6, 60_000);
  const day = count(env.TOOLSWAP_HANDOVERS_PER_DAY, 60, 1_000_000);
  const writes = count(env.TOOLSWAP_TRIALS_PER_MINUTE, 10, 60_000);
  const times = { handover: [], trial: [] };

  return (operation, res) => {
    const time = now();
    const events = times[operation].filter(at => at > time - (operation === 'trial' ? 60_000 : 86_400_000));
    times[operation] = events;
    const recent = events.filter(at => at > time - 60_000);
    const waitMinute = recent.length >= (operation === 'trial' ? writes : minute)
      ? recent[0] + 60_000 - time : 0;
    const waitDay = operation === 'handover' && events.length >= day ? events[0] + 86_400_000 - time : 0;
    const wait = Math.max(waitMinute, waitDay);
    if (wait > 0) {
      res.set('Retry-After', String(Math.ceil(wait / 1000)));
      res.status(429).json({ error: 'Workspace usage limit reached. Try again after ' + Math.ceil(wait / 1000) + ' seconds.' });
      return false;
    }
    events.push(time);
    return true;
  };
}
