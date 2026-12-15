import { fixtures } from './fixtures.mjs';
import { hindsightMemory } from './memory.mjs';

if (!process.env.HINDSIGHT_API_KEY) throw new Error('Set HINDSIGHT_API_KEY in .env first.');
const memory = hindsightMemory();
for (const shop of new Set(fixtures.map(trial => trial.shop))) await memory.create(shop);
for (const trial of fixtures) await memory.retain(trial);
console.log('Seeded ' + fixtures.length + ' synthetic trials in Hindsight.');
