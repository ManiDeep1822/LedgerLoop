import { configuredMemory } from './memory.mjs';
import { setups } from './fixtures.mjs';
import { brief } from './brief.mjs';

const groups = [
  [setups[0], 'TS-104'],
  [setups[1], 'TS-082'],
  [setups[2], 'TS-076'],
  [setups[3], 'TS-221'],
  [{ ...setups[0], line: 'P99' }, null],
  [{ ...setups[1], fixture: 'Fixture Z9' }, null],
  [{ ...setups[2], format: 'Film 950' }, null],
  [{ ...setups[3], fixture: 'Guide F1' }, null],
];

const memory = configuredMemory();
const scores = {};
for (const mode of ['off', 'on']) {
  let matches = 0;
  let unknown = 0;
  let validCitations = 0;
  for (const [setup, expected] of groups) {
    const result = await brief(memory, setup, mode);
    const ids = [...result.draft.matchAll(/\[([^\]]+)\]/g)].map(match => match[1]);
    if (expected && result.evidence.exact[0]?.id === expected && ids.includes(expected)) matches++;
    if (!expected && !ids.length && result.status !== 'unavailable' && !result.evidence.exact.length) unknown++;
    if (ids.every(id => result.evidence.exact.some(trial => trial.id === id))) validCitations++;
  }
  scores[mode] = { matchedTrial: matches + '/4', unknownWithoutCitation: unknown + '/4', validCitations: validCitations + '/8' };
  if (mode === 'on' && (matches !== 4 || unknown !== 4 || validCitations !== 8)) process.exitCode = 1;
}
console.log(JSON.stringify({ memory: memory.mode, generation: process.env.GROQ_API_KEY ? 'Groq with fallback' : 'template', scores }, null, 2));
