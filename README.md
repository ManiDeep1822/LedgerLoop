# ToolSwap

ToolSwap helps a packaging supervisor review prior fixture trials before writing a shift handover. Each handover compares a fresh draft with a draft grounded in that shop's verified trial records. All included cases are synthetic.

## Run locally

Use Node.js 24. The default mode uses a persistent local demo file and a deterministic draft template.

```sh
npm ci
npm run build
npm start
```

Open http://127.0.0.1:4173. During development, run `npm start` and `npm run dev` in separate terminals and use the Vite URL.

## Run with Hindsight and Groq

Copy `.env.example` to `.env`. Set `HINDSIGHT_API_KEY` and `GROQ_API_KEY` locally. Set a distinct `HINDSIGHT_BANK_PREFIX` for your demo. Run `npm run seed` once, then restart the server. The app labels the memory provider at the top. If generation fails, the app displays a summary based on retrieved evidence and labels the fallback.

Hindsight retains each verified trial as a dated document using its trial ID. The app recalls raw memories from the selected demo shop's bank, resolves their source documents, validates the returned records, and separates exact and related setups. The newest exact trial appears first. The memory-off path skips recall. Groq receives the same setup and only the evidence selected for that mode. Its citations are checked against the submitted evidence. A bank is a demo data boundary. Shop selection is available to everyone using this localhost prototype.

## Judge demo

1. Compare Meridian / P2 / Carton 250 / Guide G14. Memory-on should show the earlier pass for Guide G21 and the failed Guide G18 trial.
2. Record a new failed trial for Guide G21. Use a note such as “The carton drifted sideways after the spacer change.” Compare again and show the new result and the earlier pass.
3. Reopen the site in a fresh session and repeat the same comparison. Switch to Harbor and show that its evidence comes from its own bank.

## Verification

```sh
npm run typecheck
npm test
npm run eval
npm run build
```

Initial local fixture evaluation retrieved and cited the expected source in 4/4 known cases with memory on and 0/4 with memory off. Both modes avoided citations in 4/4 unknown cases. Live Cloud and Groq verification requires credentials. Run the live evaluation against a freshly seeded bank before entering judge-demo outcomes.

See [collaboration and submission](docs/collaboration.md) for the Band handoff and demo materials.
