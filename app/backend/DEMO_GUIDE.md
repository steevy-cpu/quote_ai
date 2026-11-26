# QuoteAI backend demonstration guide

Plan for about three minutes. Share your terminal from the repository root.
The walkthrough creates its own temporary SQLite database and starts the
backend itself. You can run it again from scratch at any point.

## Before presenting

1. Run `git branch --show-current`. It should print `jorge-backend`.
2. If you have never set up the project on this computer, use the installation
   commands in the [backend README](README.md).
3. Rehearse with the exact presentation command below. Confirm the final line
   says `DEMO PASSED`.

## What to do and say

Start with “I built the QuoteAI backend. It lets the agent request quotes and
save proposals, while the review decision stays with a human.”

Run this command, then walk through the output from top to bottom.

```sh
.venv/bin/python -m app.backend.demo
```

| Point to this output | Say this |
| --- | --- |
| **MCP tools discovered** | “A separate client starts the server and asks what tools are available. The requests use the same MCP connection Vanessa's agent can use.” |
| **Mock knowledge source** | “The backend receives a passage and its citation. This fictional guide stands in for Steeve's retriever.” |
| **SQLite pricing** | “The catalog rate is four cents per square foot. For 2,500 square feet, Python calculates exactly $100.00 and saves the numbers used for that quote.” |
| **Version 1 saved** and **Version 2 saved** | “I can retrieve the original proposal after editing it. The old approval cannot deliver the revised proposal, and the newer version needs its own approval.” |
| **Version 2 approved** | “A simulated reviewer approves the exact version through a separate backend function. The outbox records one message even when the client repeats the send. The attachment is a text substitute while Oleksii's PDF integration is pending.” |
| **Follow-up scheduled** and **MCP server restarted** | “SQLite remembers the reminder after the server process stops and starts. This demo uses a 30-second interval and advances the worker's clock in code.” |
| **Synthetic reply recorded** and **DEMO PASSED** | “The synthetic customer replied first, so the worker canceled the reminder. The outbox has one proposal message and zero reminders.” |

Close with “The MCP server, pricing, versioning, approval checks, outbox, and
scheduler are implemented. This demonstration uses synthetic data, a mock
retriever, scripted client calls, a simulated reviewer, and a text attachment.
The next team integration step is connecting the agent, live retriever, PDF
renderer, and authenticated review UI.”

## If something goes wrong

- If the command cannot find the virtual environment or a module, rerun the
  installation steps in the README from the repository root.
- If the command exits before `DEMO PASSED`, read the first error and rerun the
  walkthrough. Each run creates a fresh database.
- If someone asks to see the automated checks, use the three test commands in
  the README. The end-to-end test runs the same presentation command.
