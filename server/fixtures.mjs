export const setups = [
  { shop: 'meridian', line: 'P2', format: 'Carton 250', fixture: 'Guide G14' },
  { shop: 'meridian', line: 'P1', format: 'Tray 500', fixture: 'Rail R08' },
  { shop: 'meridian', line: 'P2', format: 'Pouch 100', fixture: 'Fence F03' },
  { shop: 'harbor', line: 'P2', format: 'Carton 250', fixture: 'Guide G14' },
];

export const fixtures = [
  { ...setups[0], id: 'TS-104', date: '2026-11-18T09:00:00Z', substitute: 'Guide G21', result: 'pass', note: 'Ten empty cartons passed the alignment check after fitting spacer S2.' },
  { ...setups[0], id: 'TS-099', date: '2026-11-12T14:00:00Z', substitute: 'Guide G18', result: 'fail', note: 'The carton edge caught at the infeed during the empty-carton trial.' },
  { ...setups[1], id: 'TS-082', date: '2026-11-10T09:00:00Z', substitute: 'Rail R11', result: 'pass', note: 'Tray alignment passed on the empty-line test.' },
  { ...setups[2], id: 'TS-076', date: '2026-11-08T09:00:00Z', substitute: 'Fence F09', result: 'fail', note: 'Pouches drifted toward the edge of the guide.' },
  { ...setups[3], id: 'TS-221', date: '2026-11-20T09:00:00Z', substitute: 'Guide G99', result: 'pass', note: 'Harbor validated this guide on its own packaging line.' },
];

export const sameSetup = (a, b) =>
  ['shop', 'line', 'format', 'fixture'].every(key => a[key] === b[key]);
