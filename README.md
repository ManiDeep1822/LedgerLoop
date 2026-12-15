# ToolSwap

ToolSwap helps packaging supervisors review prior fixture trials, write shift handovers, and record verified outcomes for the next shift. Private mode provides shop-scoped sign-in, recent setups, and Hindsight-backed evidence. The included fixture data is synthetic.

## Run locally

Use Node.js 24. The default mode uses a persistent local demo file and a deterministic draft template.

```sh
npm ci
npm run build
npm start
```

Open http://127.0.0.1:4173. During development, run `npm start` and `npm run dev` in separate terminals and use the Vite URL.

## Private shop deployment

1. Copy `.env.example` to `.env` and set `TOOLSWAP_MODE=production`, both provider credentials, the exact HTTPS origin in `TOOLSWAP_ORIGIN`, and a unique non-demo `HINDSIGHT_BANK_PREFIX`. Keep `.env` local or use your host's secret store.
2. Configure `TOOLSWAP_SHOPS` with an entry per shop. Each entry has an ID, display name, and SHA-256 hex digest of a randomly generated access key. Generate each key locally:

   ```sh
   node -e "const c=require('node:crypto'), k=c.randomBytes(32).toString('hex'); console.log('Access key:',k); console.log('keyHash:',c.createHash('sha256').update(k).digest('hex'))"
   ```

   Keep the access key in a password manager and copy only its hash into the shop configuration. Distribute keys privately to the intended supervisors. This MVP uses a shared key per shop and does not track individual supervisor accounts.
3. Run `npm run provision` to create the configured shops' empty Hindsight banks. Build and start ToolSwap behind a TLS reverse proxy that serves the exact configured origin. The server defaults to loopback. Set `TOOLSWAP_HOST` explicitly if the proxy is on a private container network.
4. Use one application instance with a persistent volume for `TOOLSWAP_TRIAL_DB` (default `.data/private-trials.sqlite`). The database holds save receipts, recent setups, and rolling request budgets. Back it up alongside your Hindsight data. Sessions reset when the server restarts. Rotate a shop key by replacing its hash and restarting to end existing sessions.

Private mode starts with a blank workspace. Hindsight receives the trial records and Groq receives the setup and recalled source excerpts for drafting; use shop data approved for these services. A draft is for supervisor review. Keep the original inspection record and make equipment decisions through your existing process.

### Usage and live acceptance

- Private mode defaults to six handovers per minute, 60 per rolling day, and ten save attempts per minute per server. Adjust these limits using `.env.example`. A handover uses at most one Groq generation, two Hindsight recall searches, and six source-document reads, before any SDK retries. It searches the exact setup tag first so other setups cannot crowd out that history. A partial source failure suppresses the draft and shows available evidence. Groq rate limiting displays a verified evidence summary.
- Check your exact [Groq organization limits](https://console.groq.com/settings/limits) and the billing or usage view in your [Hindsight Cloud console](https://ui.hindsight.vectorize.io/). Band's local usage estimates apply to the coding agents. They do not measure the app's provider calls.
- With both live credentials configured, run `npm run live:check`. It provisions a uniquely named synthetic bank, saves an outcome over certificate-verified loopback HTTPS, repeats the exact save, opens a fresh app and authenticated session, and requires a successful Groq draft citing that exact failed trial. It reports remaining Groq quota headers when present. The isolated synthetic bank remains in Hindsight for inspection and can be removed after verification.

### Product walkthrough

Sign in to a private shop. Pick a recent setup or enter the line, format, and fixture. Generate a handover and open the cited evidence. Record a verified outcome, then sign out. Sign in from a fresh browser session, select the recent setup, and show the newly saved outcome in the handover. If Hindsight has yet to recall the latest confirmed save, ToolSwap withholds the draft and offers a retry. For the hackathon walkthrough, use a dedicated synthetic shop configured in private mode.

## Optional fixture comparison

Use a separate `TOOLSWAP_MODE=demo` deployment and a dedicated fixture bank prefix. With live provider keys, `npm run seed` populates the synthetic shops. Without keys, the localhost sample uses local storage. If generation fails, the handover displays a labeled evidence summary.

Hindsight retains each verified trial as a dated document using its trial ID. The app recalls raw memories from the active shop's bank, resolves and validates source documents, then sorts retrieved exact matches by date. The memory-off baseline uses a template and skips both providers. Publicly expose only private mode.

## Judge demo

1. Compare Meridian / P2 / Carton 250 / Guide G14. Memory-on should show the earlier pass for Guide G21 and the failed Guide G18 trial.
2. Record a new failed trial for Guide G21. Use a note such as “The carton drifted sideways after the spacer change.” Compare again and show the new result and the earlier pass.
3. Reopen the site in a fresh session and repeat the same comparison. Switch to Harbor and show that its evidence comes from its own bank.

## Verification

The HTTPS verification uses OpenSSL to create an ephemeral loopback certificate trusted only by the test client. On Windows it can use Git for Windows’ OpenSSL. Set `OPENSSL_BIN` if OpenSSL is installed elsewhere.

```sh
npm run typecheck
npm test
npm run eval
npm run build
```

Initial local fixture evaluation retrieved and cited the expected source in 4/4 known cases with memory on and 0/4 with memory off. Both modes avoided citations in 4/4 unknown cases. Live Cloud and Groq verification requires credentials. Run the live evaluation against a freshly seeded bank before entering judge-demo outcomes.

### Live pilot verification

On 15 December 2026, the final live release check saved synthetic trial `TS-b08c9cbd5623` to Hindsight Cloud, accepted an identical retry, and retrieved that same failed trial after a fresh HTTPS sign-in. ToolSwap supplied the verified result and citation, and Groq generated a follow-up question without falling back. Antigravity signed off on the verification flow and durable quota controls in ToolSwap Development tasks #4 and #5. The run verified the product workflow on loopback HTTPS with synthetic data. A real shop still needs its own deployment origin, access key, and isolated Hindsight bank.

See [collaboration and submission](docs/collaboration.md) for the Band handoff and demo materials.
