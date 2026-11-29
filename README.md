# QuoteAI

QuoteAI is an AI quote and proposal generator for service businesses. It will use MCP, RAG, and an agentic workflow to find company information, look up pricing, and help create customer proposals.

## Team

| Person | Responsibility | Folder |
| --- | --- | --- |
| Oleksii Kundenko | User interface and PDF presentation | frontend/, app/presentation/ |
| Steeve A. Celestin | Company knowledge and RAG | app/knowledge/ |
| Jorge Diaz | MCP server and backend operations | app/backend/ |
| Vanessa Guzman | Agentic pipeline | app/agent/ |
| Everyone | Shared contracts and testing | app/contracts/, tests/ |

## Setup

Clone the repository:

```bash
git clone https://github.com/steevy-cpu/quote_ai.git
cd quote_ai
```

## Structure

```text
quote_ai/
├── frontend/
├── app/
│   ├── presentation/
│   ├── knowledge/
│   ├── backend/
│   ├── agent/
│   └── contracts/
├── tests/
│   ├── unit/
│   ├── integration/
│   └── end_to_end/
├── data/
│   └── samples/
├── docs/
├── .env.example
├── .gitignore
└── README.md
```

Empty `.gitkeep` files keep the folders visible in GitHub.

## Run the connected Greenview workspace

For PR review, run `git switch integration/browser-customer-journey` after cloning.

From the repository root, use Python 3.13 with venv, Node 22.12+ with npm, and the SQLite CLI for inspection. Install the Python dependencies, then follow the [one-time MiniLM download and SHA-256 check](app/knowledge/SEMANTIC.md#model-and-setup). If you already have the verified export, the Python server reuses it offline. For a custom directory, export `QUOTEAI_MODEL_DIR` pointing to the folder containing `model.onnx` and `tokenizer.json`.

```sh
python3.13 -m venv .venv
. .venv/bin/activate
python -m pip install -r app/web/requirements.txt
(cd frontend && npm ci && npm run build)
python -m app.backend.pricing data/generated/pricing.sqlite3
python -m app.web --database data/generated/pricing.sqlite3
```

Set a local staff review key at the terminal prompt. Python serves both pages, initializes proposal and outbox tables, and launches the MCP server with the local MiniLM model and PDF renderer. The customer intake uses local rules and needs no LLM credential.

### Two-window demo

1. Open the [Greenview customer form](http://127.0.0.1:8000/) in one window. Enter a synthetic name and email and request lawn mowing. The optional service address appears in staff review and on the approved PDF. When asked for the mowable area, reply “Okay it’s 400 square feet.” The receipt summarizes the request. Close this window.
2. In a separate window, open the [QuoteAI staff workspace](http://127.0.0.1:8000/staff) and unlock it with the terminal key. Open the newest pending request by customer name. Review the $16.00 per-visit draft and SG-02 mowing policy. To revise the title or scope, save a new version before approving it.
3. Approve the displayed version, choose **Stage in local outbox**, then **Open staged PDF**. **Retry staging** returns the same version’s receipt. The PDF is stored in SQLite. **Lock workspace** clears the browser’s staff key.

Inspect the outbox and PDF signature (`255044462D` is `%PDF-`) in another terminal:

```sh
sqlite3 -header -column data/generated/pricing.sqlite3 \
  "SELECT proposal_id, version, recipient, attachment_name, attachment_type, length(attachment) AS bytes, hex(substr(attachment,1,5)) AS signature FROM email_outbox WHERE kind='proposal';"
```

For acceptance testing, install `python -m pip install -r tests/end_to_end/requirements.txt`. Run `python -m unittest discover -s tests/end_to_end -p test_browser_api.py -v` for API/MCP checks. Run `python -m playwright install chromium`, then `python tests/end_to_end/browser_smoke.py` for the actual browser journey. Each check creates its own temporary database.
