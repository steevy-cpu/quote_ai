# QuoteAI

QuoteAI turns landscaping requests into priced proposals for Greenview Services. Customers describe the work through a shareable form. Staff review the price and supporting company policies, approve a version, and stage its PDF in the local outbox.

![QuoteAI staff dashboard showing customer requests, review status, and the local outbox](docs/images/staff-dashboard.png)

## Team

| Person | Responsibility | Folder |
| --- | --- | --- |
| Oleksii Kundenko | User interface and PDF presentation | frontend/, app/presentation/ |
| Steeve A. Celestin | Company knowledge and RAG | app/knowledge/ |
| Jorge Diaz | MCP server and backend operations | app/backend/ |
| Vanessa Guzman | Agentic pipeline | app/agent/ |
| Everyone | Shared contracts and testing | app/contracts/, tests/ |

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



## Run the connected Greenview workspace

On a Mac with Git, Python 3.13, and Node.js 22.12+ with npm installed, run these commands once. The integration branch contains the presentation build while PR #5 is open.

```sh
git clone --branch integration/browser-customer-journey https://github.com/steevy-cpu/quote_ai.git
cd quote_ai
python3.13 -m venv .venv
source .venv/bin/activate
python -m pip install -r app/web/requirements.txt
(cd frontend && npm ci && npm run build)
```

Download and verify the CPU retrieval model once (internet required):

```sh
(
  set -eu
  model_store="$HOME/.cache/chroma/onnx_models/all-MiniLM-L6-v2"
  mkdir -p "$model_store"
  cd "$model_store"
  curl --fail --location --retry 2 -o onnx.tar.gz https://chroma-onnx-models.s3.amazonaws.com/all-MiniLM-L6-v2/onnx.tar.gz
  echo '913d7300ceae3b2dbc2c50d1de4baacab4be7b9380491c27fab7418616a16ec3  onnx.tar.gz' | shasum -a 256 -c -
  tar -xzf onnx.tar.gz onnx/model.onnx onnx/tokenizer.json
)
```

Initialize the catalog and start the app:

```sh
python -m app.backend.pricing data/generated/pricing.sqlite3
python -m app.web --database data/generated/pricing.sqlite3
```

On later runs, from the repository root, use `.venv/bin/python -m app.web --database data/generated/pricing.sqlite3`. Each teammate has a separate local database.

Set a local staff review key at the terminal prompt. Python serves both pages, initializes proposal and outbox tables, and launches the MCP server with the local MiniLM model and PDF renderer. The customer intake uses local rules and needs no LLM credential.

### Share the Greenview quote form

Unlock `/staff` and choose **Share quote form** on the dashboard or **Tools → Quote form**. **Copy link** and **Open form** use the displayed customer URL. Under **Add it to your website**, copy the button or iframe HTML into your site. The iframe uses the same form, scrolls on small screens, and includes a full-page link.

For a deployment, set the Python server environment variable to the public HTTPS origin that serves this app, then restart the server. For example:

```sh
export QUOTEAI_PUBLIC_BASE_URL=https://quotes.greenview.example
python -m app.web --database data/generated/pricing.sqlite3
```

Replace the example domain with yours. Route that hostname through your HTTPS reverse proxy to the loopback app, including `/`, `/assets/`, and `/api/intake`. Use an HTTPS page for the embedding website as well. If the proxy sets framing headers, allow the public form to be framed by your website and preserve the app’s framing restrictions on `/staff`. With the setting unset, the sharing screen uses the current app origin. A localhost link is a preview on the same computer.

### Two-window demo

1. Open the [Greenview customer form](http://127.0.0.1:8000/). Submit “I need landscaping for a 2,500 sq. ft. property.” Leave the clarification open.
2. In a separate window, unlock the [QuoteAI staff workspace](http://127.0.0.1:8000/staff) with the terminal key. The old `/?demo` URL opens the same staff sign-in. **Requests** shows the original message as **Awaiting clarification**. In the customer window, reply “Only 400 sq. ft. needs mowing.” Refresh Requests and open the same row, now **Ready for review**. At the initial mowing rate its draft is $16.00 per visit with SG-02.
3. Approve the displayed version and choose **Stage in local outbox**. Open the saved PDF under **Local outbox**. **Retry staging** returns the existing receipt. **Tools → Integrations** checks the live connections. External email and automatic three-day follow-ups are coming soon.
4. **Tools → Pricing** changes a service’s USD rate for future quotes. To change a single proposal, open its review, select **Adjust draft price**, enter a unit rate and reason, preview the total, and save the new version. Staff must approve that version before staging. Unit rates accept up to six decimal places and each line rounds half-up to cents.

Inspect the outbox and PDF signature (`255044462D` is `%PDF-`) in another terminal:

```sh
sqlite3 -header -column data/generated/pricing.sqlite3 \
  "SELECT proposal_id, version, recipient, attachment_name, attachment_type, length(attachment) AS bytes, hex(substr(attachment,1,5)) AS signature FROM email_outbox WHERE kind='proposal';"
```

For acceptance testing, install `python -m pip install -r tests/end_to_end/requirements.txt`. Run `python -m unittest discover -s tests/end_to_end -p test_browser_api.py -v` for API/MCP checks. Run `python -m playwright install chromium`, then `python tests/end_to_end/browser_smoke.py` for the actual browser journey. Each check creates its own temporary database.

To verify clipboard sharing and cross-origin embedding on a phone-sized viewport, run `python tests/end_to_end/browser_smoke.py --sharing` with the same browser test setup.
