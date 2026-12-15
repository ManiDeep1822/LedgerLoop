import { privateAccess } from './access.mjs';
import { hindsightMemory } from './memory.mjs';

const access = privateAccess();
if (!access) throw new Error('Set TOOLSWAP_MODE=production and configure private shops first.');
const memory = hindsightMemory();
for (const shop of access.shops) {
  await memory.create(shop.id);
  console.log('Hindsight bank provisioned for ' + shop.id);
}
