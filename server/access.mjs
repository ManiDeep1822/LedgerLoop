import { createHash, randomBytes, timingSafeEqual } from 'node:crypto';
import { z } from 'zod';

export const shopId = z.string().regex(/^[a-z0-9][a-z0-9-]{0,39}$/);
const shopSchema = z.object({
  id: shopId,
  name: z.string().trim().min(1).max(100),
  keyHash: z.string().regex(/^[a-f0-9]{64}$/),
});
const loginSchema = z.object({ shop: shopId, key: z.string().min(32).max(256) });
const cookie = '__Host-toolswap';
const sessionMs = 8 * 60 * 60 * 1000;
const digest = value => createHash('sha256').update(value).digest('hex');

export function privateAccess(env = process.env) {
  if (env.TOOLSWAP_MODE !== 'production') return undefined;
  if (!env.HINDSIGHT_API_KEY || !env.GROQ_API_KEY || !env.HINDSIGHT_BANK_PREFIX ||
      /demo/i.test(env.HINDSIGHT_BANK_PREFIX)) {
    throw new Error('Private mode requires Hindsight and Groq keys and a dedicated non-demo bank prefix.');
  }
  const origin = new URL(env.TOOLSWAP_ORIGIN);
  if (origin.protocol !== 'https:' || origin.origin !== env.TOOLSWAP_ORIGIN) {
    throw new Error('TOOLSWAP_ORIGIN must be the exact HTTPS deployment origin.');
  }
  const shops = z.array(shopSchema).min(1).max(100).parse(JSON.parse(env.TOOLSWAP_SHOPS || '[]'));
  const entries = new Map(shops.map(shop => [shop.id, shop]));
  if (entries.size !== shops.length) throw new Error('Shop IDs must be unique.');

  const sessions = new Map();
  const options = { secure: true, httpOnly: true, sameSite: 'strict', path: '/' };
  const token = req => req.headers.cookie?.match(/(?:^|;\s*)__Host-toolswap=([a-f0-9]{64})(?:;|$)/)?.[1];
  function session(req) {
    const value = token(req);
    if (!value) return undefined;
    const key = digest(value);
    const state = sessions.get(key);
    if (state && state.expires > Date.now()) return entries.get(state.shop);
    sessions.delete(key);
  }

  function install(app) {
    app.use('/api', (req, res, next) => {
      res.set('Cache-Control', 'no-store');
      if (!['GET', 'HEAD'].includes(req.method) && req.get('origin') !== origin.origin) {
        return res.status(403).json({ error: 'Request origin is not allowed.' });
      }
      next();
    });
    app.get('/api/session', (req, res) => {
      const shop = session(req);
      res.json({ private: true, shop: shop ? { id: shop.id, name: shop.name } : null });
    });
    app.post('/api/session', (req, res) => {
      const parsed = loginSchema.safeParse(req.body);
      const shop = parsed.success && entries.get(parsed.data.shop);
      if (!shop || !timingSafeEqual(Buffer.from(shop.keyHash), Buffer.from(digest(parsed.data.key)))) {
        return res.status(401).json({ error: 'Shop ID or access key is incorrect.' });
      }
      const now = Date.now();
      for (const [key, state] of sessions) if (state.expires <= now) sessions.delete(key);
      const oldToken = token(req);
      if (oldToken) sessions.delete(digest(oldToken));
      if (sessions.size >= 1000) return res.status(503).json({ error: 'Too many active sessions. Try again later.' });
      const value = randomBytes(32).toString('hex');
      sessions.set(digest(value), { shop: shop.id, expires: now + sessionMs });
      res.cookie(cookie, value, { ...options, maxAge: sessionMs });
      res.json({ private: true, shop: { id: shop.id, name: shop.name } });
    });
    app.post('/api/sign-out', (req, res) => {
      const value = token(req);
      if (value) sessions.delete(digest(value));
      res.clearCookie(cookie, options).json({ signedOut: true });
    });
    app.use('/api', (req, res, next) => {
      const shop = session(req);
      if (!shop) return res.status(401).json({ error: 'Sign in to your shop to continue.' });
      res.locals.shop = shop;
      next();
    });
  }

  return { install, shops };
}
