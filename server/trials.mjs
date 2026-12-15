import { mkdirSync } from 'node:fs';
import { dirname } from 'node:path';
import { DatabaseSync } from 'node:sqlite';

export function trialLedger(file = '.data/private-trials.sqlite') {
  if (file !== ':memory:') mkdirSync(dirname(file), { recursive: true, mode: 0o700 });
  const db = new DatabaseSync(file);
  db.exec(`
    PRAGMA busy_timeout=3000;
    CREATE TABLE IF NOT EXISTS trials (
      shop TEXT NOT NULL, id TEXT NOT NULL, body TEXT NOT NULL, saved INTEGER NOT NULL DEFAULT 0,
      PRIMARY KEY (shop, id)
    );
    CREATE TABLE IF NOT EXISTS usage_events (operation TEXT NOT NULL, at INTEGER NOT NULL);
    CREATE INDEX IF NOT EXISTS usage_events_window ON usage_events (operation, at);
  `);
  const insert = db.prepare('INSERT OR IGNORE INTO trials (shop, id, body) VALUES (?, ?, ?)');
  const read = db.prepare('SELECT body, saved FROM trials WHERE shop = ? AND id = ?');
  const mark = db.prepare('UPDATE trials SET saved = 1 WHERE shop = ? AND id = ?');
  const latest = db.prepare(`
    SELECT id FROM trials WHERE shop = ? AND saved = 1
      AND json_extract(body, '$.line') = ?
      AND json_extract(body, '$.format') = ?
      AND json_extract(body, '$.fixture') = ?
    ORDER BY julianday(json_extract(body, '$.date')) DESC, id DESC LIMIT 1
  `);
  const recent = db.prepare(`
    SELECT json_extract(body, '$.line') AS line,
           json_extract(body, '$.format') AS format,
           json_extract(body, '$.fixture') AS fixture
    FROM trials WHERE shop = ? AND saved = 1
    GROUP BY line, format, fixture ORDER BY MAX(rowid) DESC LIMIT 10
  `);
  const clearUsage = db.prepare('DELETE FROM usage_events WHERE operation = ? AND at <= ?');
  const usageWindow = db.prepare('SELECT COUNT(*) AS count, MIN(at) AS oldest FROM usage_events WHERE operation = ? AND at > ?');
  const recordUsage = db.prepare('INSERT INTO usage_events (operation, at) VALUES (?, ?)');
  const inFlight = new Map();
  return {
    close: () => db.close(),
    setups: shop => recent.all(shop).map(record => ({ shop, ...record })),
    latestId: setup => latest.get(setup.shop, setup.line, setup.format, setup.fixture)?.id,
    reserveUsage(operation, now, perMinute, perDay) {
      db.exec('BEGIN IMMEDIATE');
      try {
        clearUsage.run(operation, now - (perDay ? 86_400_000 : 60_000));
        const minute = usageWindow.get(operation, now - 60_000);
        const day = perDay && usageWindow.get(operation, now - 86_400_000);
        const wait = Math.max(
          minute.count >= perMinute ? minute.oldest + 60_000 - now : 0,
          day && day.count >= perDay ? day.oldest + 86_400_000 - now : 0,
        );
        if (!wait) recordUsage.run(operation, now);
        db.exec('COMMIT');
        return wait;
      } catch (error) {
        db.exec('ROLLBACK');
        throw error;
      }
    },
    async save(trial, memory) {
      const { shop, id } = trial;
      const body = JSON.stringify(trial);
      insert.run(shop, id, body);
      const record = read.get(shop, id);
      if (record.body !== body) return false;
      if (record.saved) return true;

      const key = shop + '/' + id;
      if (!inFlight.has(key)) {
        const pending = Promise.resolve().then(async () => {
          await memory.retain(trial);
          mark.run(shop, id);
        }).finally(() => inFlight.delete(key));
        inFlight.set(key, pending);
      }
      await inFlight.get(key);
      return true;
    },
  };
}
