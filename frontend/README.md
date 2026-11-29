# QuoteAI frontend · v0.1 (local demonstration)

A responsive React + TypeScript interface adapted from the approved QuoteAI SVG design v1.0.

## Run locally

You need Git and Node.js 22.12+ (Node.js 26 LTS recommended). npm comes with Node.js.

```bash
# From your existing quote_ai repository
cd quote_ai/frontend
npm install
npm run dev
```

Open **http://localhost:5173/**. Press `Ctrl+C` in the terminal to stop the server.

The app will run **only on your own computer**. `npm install` needs an internet connection the first time to download packages; the site itself does not need a deployed server.

## Try the first user journey

1. Open **Requests** and select *Emily Carter* or create a manual request.
2. In **Create proposal**, fill the **specific work scope**. Customer name, email, service and property area are mandatory.
3. Select **Generate sample draft**. This uses only synthetic sample rates in `src/demoData.ts`; **no AI or database lookup occurs**.
4. In **Proposal editor**, edit the rate, quantity or line items. Every edit resets approval.
5. Check the manual review confirmation, then select **Approve local preview**.
6. Open **PDF preview** → **Print / Save PDF** → select your browser's **Save as PDF** destination.
7. **Follow-ups** shows that no messages are scheduled. Sending and automation remain disabled until the team backend exists.

Draft and company settings are automatically stored in **this browser's localStorage**, not a database. They are not synced to GitHub. Browser data can be cleared or unavailable in private mode. Avoid entering real customer data in this demo.

## Where to make changes

| File | Purpose |
| --- | --- |
| `src/App.tsx` | Screens, navigation, editable quote workflow |
| `src/components.tsx` | Shared input, badge, card and button-related UI helpers |
| `src/styles.css` | Figma-inspired tokens, desktop/mobile responsiveness, print styles |
| `src/demoData.ts` | Synthetic requests and sample prices |
| `src/types.ts` | Shared UI data types |
| `public/favicon.svg` | Brand icon |

For a production version, move network data and mutations behind a well-defined API client. Until the backend is agreed, the source of truth is explicitly **demo data**.

## Git workflow — do not lose previous versions

Create a feature branch from `main`, then copy the supplied `frontend/` folder into your cloned team repository. Do not overwrite the team's existing frontend without comparing it first.

```bash
git status
# Do not switch branches with uncommitted team work.
git switch -c feature/frontend-v1

git add frontend/
git commit -m "feat(frontend): add responsive quote workflow demo"
git push -u origin feature/frontend-v1
```

Each time we finish a feature:

```bash
git status
git diff
git add frontend/
git commit -m "feat(frontend): describe exactly what changed"
git push
```

To inspect prior versions: `git log --oneline`. To undo a *committed* change safely in a shared repository, use `git revert <commit-sha>` (rather than resetting a pushed branch).

## Build validation

```bash
npm run build
npm test
```

This invokes TypeScript checking and a Vite production build, then runs the small pricing/validation unit tests. Do both before opening a Pull Request.

## Limitations and integration boundaries

- No AI API calls, MCP service, RAG retrieval, production price verification, email send, or actual follow-up scheduling.
- Demo source rates are **fictional**; never treat them as real company rates.
- The PDF is a browser-printable HTML proposal, not a server-generated PDF.
- No user sign-in; demo settings persist only in the browser.
- No real quote history or inbox synchronization.
- Email sending UI remains disabled even after local approval.

The team needs to agree on request, pricing/provenance, quote draft, PDF, send and follow-up API contracts before connecting the UI.

## Design reference

Figma-ready SVG designs are in the separate `quoteai_design_v1_complete.zip` package. The frontend follows the navy/teal colors and screen map, with responsive layouts instead of scaled screenshots.
