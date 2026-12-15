# ToolSwap collaboration and submission

## Band handoff

Open a private room named ToolSwap Development with Band-managed Codex and Antigravity agents. Enable both integrations in Band Desktop and run `band doctor` after signing in. Point Codex to the primary checkout and assign Antigravity a separate branch checkout based on the same scaffold commit.

Codex owns the API, Hindsight, Groq, fixtures, and integration. The first Antigravity task is now a frontend and workflow review, since the application was implemented locally while its sign-in was pending.

> Review the ToolSwap React frontend against README.md and the API contract below. Use synthetic cases only. Verify keyboard operation, narrow-screen layout, empty and provider-error states, retry behavior, and clarity of the memory comparison. Report issues with severity and reproduction steps in the Band room. If assigned fixes, commit them on your review branch and post the commit and checks.

Codex reviews and integrates the patch, repeats the checks, and posts acceptance results. GitHub Actions runs type-check, API tests, and the production build once a GitHub remote receives the workflow.

## API handoff

- `GET /api/setups` returns `{ setups, provider }`. A setup has `shop`, `line`, `format`, and `fixture`.
- `POST /api/briefs` accepts the setup plus `memory` set to `on` or `off`. It returns `draft`, `verifiedSummary`, `status`, `generation`, and `evidence` with `exact` and `related` trial arrays.
- `PUT /api/trials/:id` accepts the setup plus `substitute`, `result` (pass, fail, or revoked), `note`, and an ISO UTC `date`. Retry with the same ID and input. The app preserves the form on failure.

## Submission pack

- **Repository.** Publish the approved repository and include real live evaluation results in the README.
- **Demo video.** Record the comparison, new outcome, and fresh-session recall from the judge demo in README.md. Include the Hindsight provider indicator and the recalled source ID. Capture the same demo as a fallback for the live presentation.
- **Team article.** Each member can describe their contribution, the problem with shift handovers, how retain and recall work, and what the evaluation measured.
- **Social post draft.** “We built ToolSwap for HackwithHyderabad. It helps packaging supervisors see which fixture substitutions were tried on the previous shift and what happened. Our demo shows a new inspection result change the next handover through Hindsight memory.”
- **Member videos.** Each member can show their contribution on screen and narrate one step of the demo. Confirm organizer formats, posting requirements, and deadlines before submission.
