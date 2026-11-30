# QuoteAI backend

## Installation and quick demo

From the repository root, use Python 3.13, the version tested for this backend.
Create a virtual environment if you do not already have one, install the pinned
direct dependencies, and run the walkthrough.

```sh
python3 -m venv .venv
.venv/bin/python -m pip install -r app/backend/requirements.txt
.venv/bin/python -m app.backend.demo
```

The demo uses a fresh temporary database, starts a real MCP server subprocess,
and removes its database on exit. [Presentation guide](DEMO_GUIDE.md)

## Architecture

Vanessa's client launches `mcp_server.py` over standard input and output.
The server validates tool arguments and calls the Python modules below.

| Module | Responsibility |
| --- | --- |
| `pricing.py` | Looks up synthetic service rates in SQLite and calculates totals in integer cents. |
| `knowledge_adapter.py` | Calls the configured retriever and returns passages with source references. |
| `proposals.py` | Stores customer requests, quote snapshots, and numbered proposal versions. |
| `approval.py` | Records human review decisions through a trusted backend interface. |
| `delivery.py` | Checks the approval and stages one simulated message for the version in SQLite. |
| `followups.py` | Persists reminder jobs, stages eligible reminders, and records synthetic responses. |

The local database holds the catalog, proposals, reviews, outbox, and queue.
Approval and response recording are separate trusted backend operations.
The demo uses a mock retriever, a text attachment substitute, and a simulated
reviewer. The full team integration still depends on Steeve's retriever,
Oleksii's PDF renderer and authenticated review interface, and Vanessa's agent.

## Pricing conventions

The pricing engine uses Python's standard library, including SQLite and unittest.
All rates in `synthetic_rates.json` are fictional. The generated database lives
under the ignored `data/generated/` folder.

Call `calculate_quote(connection, items)` with a connection to the seeded
database. Each item needs a service ID, a positive decimal quantity written as
a string (such as `"2500"`), and the catalog unit. The optional `options`
object must be empty. Quantity strings are limited to 64 characters. Prices are
in USD cents. Each line is rounded half up to
a whole cent before summing, and demo tax is zero. The function returns the
quote snapshot to the caller. A successful MCP call also saves that snapshot
under its quote ID.

## Start the MCP server

Run these commands from the repository root using the virtual environment
created above.

```sh
.venv/bin/python -m app.backend.pricing data/generated/pricing.sqlite3
.venv/bin/python -m app.backend.mcp_server
```

MCP gives a client a standard way to discover and call tools. This server uses
`stdio`, so a client starts it as a separate process and exchanges messages
through standard input and output. It can look idle when started in a terminal.
Press Ctrl+C to stop a manual launch. Configure an MCP client to launch
`.venv/bin/python -m app.backend.mcp_server` with the repository root as its
working directory. Pass `--database PATH` to read a different seeded catalog.

The client discovers `calculate_quote`, `search_knowledge`, `save_proposal`,
`get_proposal`, `send_proposal`, and `schedule_followup`. To quote the
synthetic lawn mowing service, call `calculate_quote` with these arguments.

```json
{"items": [{"service_id": "lawn_mowing", "quantity": "2500", "unit": "sq_ft"}]}
```

Read the result from `structured_content` in the Python SDK. The quote returns
`total_cents: 10000` in USD ($100.00). For a rejected input, the result has
`is_error: true` and structured content such as the following.

```json
{"error": {"code": "invalid_quantity", "message": "Provide a quantity greater than zero.", "retryable": false}}
```

## MCP input and output schemas

Field names below match the JSON payloads. Fields are required unless marked
optional. IDs are nonblank strings and versions are positive integers.
Successful results are JSON objects in the SDK's `structured_content`.

| Tool | Input | Successful output |
| --- | --- | --- |
| `calculate_quote` | `items` array with `service_id`, decimal-string `quantity`, `unit`, optional empty `options` object | Quote snapshot described below. |
| `search_knowledge` | Nonblank `query` string, positive integer `limit` | `chunks` array of passages, possibly empty. |
| `save_proposal` | `request_id`, `quote_id`, `title`, `scope`, string array `exclusions`, passage array `citations`. Include `customer_request` on first use of a request ID. Include both `proposal_id` and `expected_version` for a revision. | `proposal_id`, `version`, `status`. |
| `get_proposal` | `proposal_id`, optional `version` | `proposal_id`, `version`, `request_id`, `quote_id`, `title`, `scope`, `exclusions`, `citations`, `status`, UTC `created_at`, `customer_request`, `quote`, and optional `review`. |
| `send_proposal` | `proposal_id`, `version`, `idempotency_key` | `delivery_id`, `status` (`sent` in the local outbox). |
| `schedule_followup` | `delivery_id`, optional offset-aware ISO 8601 `due_at` | `job_id`, `status` (`pending`, `sent`, or `canceled`), UTC `due_at`. |

- A **quote snapshot** contains `quote_id`, `pricing_version`, `currency`,
  `items`, `subtotal_cents`, `tax_cents`, and `total_cents`. Each item echoes
  the input fields and adds `unit_price_cents` and `line_total_cents`.
- A **passage** contains four strings named `document_id`, `chunk_id`, `text`,
  and `source`.
- A **customer request** contains strings named `schema_version` (currently
  `"0.1"`), `request_id`, `customer_name`, `customer_email`, and `message`.
  The optional `service_address` string is saved alongside the message for staff review and the proposal PDF.
- **Review metadata** contains `decision`, UTC `reviewed_at`, and `comments`
  (a string or null). The backend keeps the reviewer identity in SQLite.

Tool failures set `is_error: true` and return
`{"error": {"code": "...", "message": "...", "retryable": false}}`.
Read the error code before deciding whether to retry or ask for a correction.

## Connect Steeve's knowledge retrieval

**Steeve** can point the server at a synchronous Python function that accepts
`query` and `limit` as keyword arguments. It should return a list of dictionaries
in relevance order, up to `limit` passages, with four nonempty string fields per
passage: `document_id`, `chunk_id`, `text`, and `source`. Return an empty list
when there are no matches. If a service call fails temporarily, raise
`ConnectionError` or `TimeoutError` and set any service timeouts in the retriever.

For example, if the function is named `retrieve` in
`app/knowledge/retrieval.py`, start the server with the following command.
Replace the module and function names with the ones Steeve actually provides.

```sh
.venv/bin/python -m app.backend.mcp_server --retriever app.knowledge.retrieval:retrieve
```

**Vanessa** can pass that same `--retriever` option in her MCP client's server
launch settings. Call `search_knowledge` with a nonblank query and a positive
integer limit.

```json
{"query": "What is included in a mowing visit?", "limit": 3}
```

Read `structured_content.chunks` from the tool result. Each chunk includes the
retrieved text and its source reference. Treat the text as evidence and cite
its source. An empty `chunks` list means the search found no supporting
evidence. A failed search sets `is_error` and returns the usual error envelope.
`retrieval_unavailable` with `retryable: true` means a temporary service outage
or timeout. With no retriever configured, searches return
`retrieval_unavailable` with `retryable: false` and pricing remains available.
The fake retriever is used only by the knowledge integration tests.

## Save and retrieve proposals

The server stores customer requests, quote snapshots, and proposal versions in
the same local SQLite file as the pricing catalog. Keep using the same database
path across restarts. Use synthetic customer information during development.

**Vanessa** can call `calculate_quote` and copy the returned `quote_id` into
`save_proposal`. On first use of a request ID, include `customer_request` using
the earlier v0.1 request shape. Later saves can use the existing `request_id`.
Use the passages returned by `search_knowledge` as citations, or an empty
list when there is no supporting evidence.

```json
{
  "request_id": "demo-request-001",
  "customer_request": {
    "schema_version": "0.1",
    "request_id": "demo-request-001",
    "customer_name": "Demo Customer",
    "customer_email": "customer@example.com",
    "message": "Please quote mowing a 2,500-square-foot lawn."
  },
  "quote_id": "replace-with-calculate-quote-result",
  "title": "Demo lawn mowing proposal",
  "scope": "Mow the lawn.",
  "exclusions": ["Clipping removal"],
  "citations": []
}
```

`save_proposal` returns `proposal_id`, `version`, and `status`. New proposals
start at version 1 with status `awaiting_approval`. For a revision, call
`save_proposal` with the full draft fields, the saved `proposal_id`, and
`expected_version` set to the current version, for example `1`. Keep the
original `request_id`. Revisions append a version in `drafting` status.
If another edit was saved first, retrieve the latest version before revising
again. The server assigns status and takes all prices from the stored quote.

**Oleksii** can call `get_proposal` with the proposal ID and an explicit
version when rendering a specific draft. Omit `version` to read the latest.

```json
{"proposal_id": "replace-with-save-proposal-result", "version": 1}
```

The response's `structured_content` includes the saved request, proposal
fields, citations, UTC `created_at`, and the nested `quote` with the original
line items and totals. These tools are available over MCP stdio.

## Human review and delivery eligibility

**Oleksii** should show the exact proposal version being reviewed. The future
review UI can submit a payload like this to a trusted backend review endpoint.

```json
{"proposal_id": "saved-proposal-id", "version": 1, "decision": "request_revision", "comments": "Clarify whether edging is included."}
```

The endpoint still needs production authentication and authorization. It must
verify the signed-in session, confirm that the human has permission to review
the proposal, and build `TrustedReviewer` from that session's stable identity
on the server. The backend endpoint then calls
`approval.approve_proposal(connection, proposal_id, version, decision, reviewer=reviewer, comments=comments)`
using a connection prepared with `proposals.initialize_storage`. That Python
value carries an identity the endpoint has already verified.

Use `approve` to approve the current version or `request_revision` to return it
to `drafting`. Comments are optional. SQLite records the decision, reviewer ID,
and UTC timestamp. An exact repeat by the same reviewer returns the original
decision and timestamp. A different decision for the same version requires
a new proposal version. If a version is stale, reload the latest proposal and
ask the human to review it.

**Vanessa** can read `status` and, when present, `review.decision`,
`review.comments`, and `review.reviewed_at` from `get_proposal`. When review
requests changes, use the comments to prepare a revision and send
`expected_version` with `save_proposal`. Only the trusted backend review
interface can record a decision. `send_proposal` checks
`approval.is_delivery_eligible(connection, proposal_id, version)` before
staging the message. The check is true only if the exact current version has
a saved approval. Approval of an older version is kept for history.

The approval integration tests supply a **test-only simulated reviewer**
directly from Python against a temporary database. This exercises the backend
workflow and the MCP boundary. Production reviewer authentication is pending.

## Simulated delivery and follow-ups

Use synthetic recipients throughout this demo. A `sent` response means the
message was saved to the local SQLite `email_outbox` table. The outbox stores
the recipient from the saved customer request, the message, and any attachment.
Both the MCP server and the local worker use the same `--database` path.

**Vanessa** can call `send_proposal` after the human review step.

```json
{"proposal_id": "saved-proposal-id", "version": 1, "idempotency_key": "demo-send-001"}
```

Use a unique key for each intended delivery and reuse it when retrying the
same request. A successful call returns `delivery_id` and `status: "sent"`.
A repeated call returns the original ID. The backend rejects a new key for a
version already delivered, a reused key for a different version, and any
version that lacks current human approval.

Then call `schedule_followup` with the returned ID.

```json
{"delivery_id": "returned-delivery-id"}
```

By default the due time is three days after delivery. To choose a specific due
time, include `"due_at": "2030-01-01T12:00:00Z"` with an ISO 8601 UTC offset.
An already-due job can run on the next worker check. For a clearly labeled
accelerated demo, start the MCP server with `--followup-seconds 30`.
Scheduling returns `job_id`, `status`, and the UTC `due_at`. Each delivery
can have one follow-up job. The server returns the existing job on retry.

**Oleksii** can provide a synchronous Python renderer that accepts the saved
proposal dictionary, including its quote snapshot, ID, and version. Return a
dictionary with `artifact_id`, `proposal_id`, `version`, and `pdf_bytes` (PDF
content as Python bytes). Set `--pdf-renderer app.presentation.pdf:render_pdf`
using the actual module and function names. The default demo attachment is a
clearly labeled text substitute while the real renderer is pending.

Run the local worker from the repository root to process due jobs once, or add
`--poll-seconds 5` after `run-due` to keep checking until Ctrl+C.

```sh
.venv/bin/python -m app.backend.followups run-due
.venv/bin/python -m app.backend.followups record-response returned-delivery-id replied
```

The response command is for a trusted local operator simulating a customer
event. It accepts `replied`, `accepted`, or `declined`. The first recorded
response cancels a pending reminder and prevents a new one. The worker also
rechecks approval and version before staging each reminder. Jobs remain in
SQLite while the worker is stopped and are picked up when it runs again.

## Test the server

```sh
.venv/bin/python -m unittest discover -s tests/integration -v
.venv/bin/python -m unittest discover -s tests/unit -v
.venv/bin/python -m unittest discover -s tests/end_to_end -v
```

The integration clients start separate server processes. The pricing and
proposal tests use temporary SQLite files. The proposal tests close and
restart the server with the same database to check persistence. The knowledge
tests use scripted fictional passages and simulate empty results, invalid
inputs, and service failures. Delivery tests use a temporary outbox, a
simulated reviewer, and a simulated worker clock.

## Troubleshooting

| Symptom | What to check |
| --- | --- |
| `ModuleNotFoundError: mcp` or `jsonschema` | Install the backend requirements with `.venv/bin/python -m pip` and run commands from the repository root. |
| Server appears idle | With stdio, a client normally launches the server and sends protocol messages. Run the demo to see a complete conversation. |
| `pricing_unavailable` or storage error | Seed the catalog and confirm the server and worker use the same writable database path. |
| `retrieval_unavailable` or `{"chunks": []}` | Check the configured `module:function` and distinguish a setup failure from a successful search with no supporting evidence. |
| `delivery_not_eligible` | Get the latest version and verify that the trusted reviewer approved that exact version. |
| `render_failed` | Check the renderer import path and verify its output identifies the same version and contains PDF bytes. |
| Follow-up remains pending | Check the UTC due time, confirm a worker ran against the same database, and check whether a reply or newer proposal version made it ineligible. |

This backend is designed for trusted local stdio integration and synthetic
data. Keep local credentials out of source files, keep private data under an
ignored location, and review the prospective Git changes before committing.
