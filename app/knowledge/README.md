# Greenview retrieval for Vanessa

Use `app.knowledge.semantic:retrieve` to select MiniLM for the agent’s MCP session. Its cosine cutoff is 0.35. The TF-IDF comparison entry point is `app.knowledge.retrieval:retrieve` with cutoff 0.20. Each result contains `document_id`, `chunk_id`, the exact section `text`, and a readable `source`.

The six passages cover the service menu (SG-01), mowing (SG-02), yard cleanup (SG-03), garden visits (SG-04), site access (VQ-01), and appointment confirmation (VQ-02). Each section includes its own qualifications. Current prices come from Jorge’s `calculate_quote`. [Service Guide](corpus/service_guide.md) · [Visit & Quote Policies](corpus/visit_quote_policies.md)

## Run a direct search

From the repository root, use Python 3.13 in an activated virtual environment. Install the CPU dependencies with `python -m pip install -r app/knowledge/requirements-semantic.txt`. On first setup, download the pinned `sentence-transformers/all-MiniLM-L6-v2` ONNX archive, verify its SHA-256 and extract the model and tokenizer using the [one-time setup commands](SEMANTIC.md#model-and-setup).

Both processes read `model.onnx` and `tokenizer.json` from `~/.cache/chroma/onnx_models/all-MiniLM-L6-v2/onnx/` or the directory named by `QUOTEAI_MODEL_DIR`. The loader verifies each file’s SHA-256 on startup. Searches run offline after setup. The first search builds the passage vectors under the writable, ignored `app/knowledge/.semantic-cache/`; subsequent searches reuse them.

```sh
python -B - <<'PY'
from app.knowledge.semantic import retrieve

request = {"query": "How much for two garden visits? Can you confirm the first for Friday?", "limit": 3}
print([p["chunk_id"] for p in retrieve(**request)])
PY
```

Expected order is `['SG-04', 'VQ-02']`. Those passages establish the unit and who confirms a date. Staff must confirm Friday, and the price requires a backend quote.

## Test with Jorge’s backend

Run these commands from the handoff checkout. They create a disposable combined worktree using the reviewed backend revision and a fresh virtual environment outside the repository. Complete the one-time model setup above for a machine with an empty cache.

```sh
git fetch origin jorge-backend
integration_dir=$(mktemp -d)
git worktree add --detach "$integration_dir/combined" HEAD
git -C "$integration_dir/combined" restore --source=6307a8e17ae0c08b5c0b72b81523c10d210f4bce --worktree -- app/backend
cd "$integration_dir/combined"
python3.13 -m venv "$integration_dir/venv"
. "$integration_dir/venv/bin/activate"
python -m pip install -r app/knowledge/requirements-semantic.txt -r app/backend/requirements.txt
python -B -m unittest discover -s tests/knowledge -v
PYTHONPATH=. python -B tests/knowledge/evaluate_heldout.py
PYTHONPATH=. python -B tests/knowledge/verify_minilm_stdio.py
```

In your MCP client, use the virtual environment’s Python executable as `command`, the combined repository root as `cwd`, and the following argument list. Pass `QUOTEAI_MODEL_DIR` in the subprocess environment if using a custom model location.

```json
["-B", "-m", "app.backend.mcp_server", "--retriever", "app.knowledge.semantic:retrieve"]
```

Call `search_knowledge` with the same `query` and positive integer `limit` as the direct example. Read `is_error` first, then the SDK’s `structured_content`. The [stdio verifier](../../tests/knowledge/verify_minilm_stdio.py) shows a working client.

## Use the evidence

1. A successful `{"chunks": []}` means the search found no supporting passage. Leave the fact unconfirmed.
2. A tool error has `is_error=true` and an `error` object. Inspect its `code` and `retryable` fields. A zero limit, for example, needs corrected input.
3. A nonempty result supports only what its text says. The photo question retrieves SG-04. A visual check of existing beds does not establish that anyone takes or texts photos.
