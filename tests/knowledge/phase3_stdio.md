# Greenview MiniLM over Jorge’s MCP server

## Integration setup

The local `steeve/rag` checkpoint is `50e98a20289ef53a036641c1d585d7c7b40113e3`. Only the two reviewed held-out evaluation files were added in this commit. At inspection, GitHub `main` was `fe889ea6082f86764fb7f708925c43129e865a72` with only the backend placeholder. A detached worktree at the knowledge checkpoint used the complete `app/backend/` directory from `jorge-backend` at `6307a8e17ae0c08b5c0b72b81523c10d210f4bce`. All 13 backend files matched that commit byte for byte.

The run used Python 3.13.5 on arm64, the official MCP Python SDK and MCP Types at tag `v2.3.0`, JSON Schema 4.26.0, NumPy 2.3.3, ONNX Runtime 1.24.4 and Tokenizers 0.22.2. PyPI DNS was unavailable to the local shell. The temporary virtual environment loaded the two SDK packages directly from the tagged upstream runtime source. All 134 runtime files were verified against their Git blob hashes. Other dependencies came from installed packages and local caches, including HTTPX2 2.13.0, Pydantic 2.13.5, AnyIO 4.15.1, Starlette 1.0.0, SSE-Starlette 3.7.1, PyJWT 2.15.1 and OpenTelemetry API 1.45.2. [Official SDK release](https://github.com/modelcontextprotocol/python-sdk/releases/tag/v2.3.0)

The client and server both used the CPU export of `sentence-transformers/all-MiniLM-L6-v2`. The default model directory is `~/.cache/chroma/onnx_models/all-MiniLM-L6-v2/onnx/`; set `QUOTEAI_MODEL_DIR` for another location. The client passes the selected directory to the subprocess. Required files and SHA-256 values are:

| File | SHA-256 |
|---|---|
| `model.onnx` | `4f148ba8ae9c2c7fbee4af2b132db8d06c6a6545b47fc83bbb98c3d22b8393e6` |
| `tokenizer.json` | `da0e79933b9ed51798a3ae27893d3c5fa4a201126cef75586296df9b4d2c62a0` |

The generated passage vectors can be rebuilt locally in the worktree’s ignored `app/knowledge/.semantic-cache/`. The worktree must be writable there. The model setup guide has the one-time download and archive checksum. [Model setup](../../app/knowledge/SEMANTIC.md)

## Reproduction

From a checkout of the handoff branch, follow the separate-branch setup and verifier commands in the [knowledge README](../../app/knowledge/README.md#test-with-jorges-backend).

The real SDK client starts a separate process using the same interpreter and `-B -m app.backend.mcp_server --retriever app.knowledge.semantic:retrieve`. The verifier uses MCP tool discovery and calls only `search_knowledge`. TF-IDF runs directly at 0.20 for comparison. MiniLM uses its frozen 0.35 cutoff.

## Observed transport results

Discovery returned six tools. The discovered `search_knowledge` schema requires `query` (string, minimum length 1) and `limit` (integer, minimum 1), with additional properties disabled. For each valid call, `structured_content` equaled `{"chunks": direct_result}` in full. This includes array order, `document_id`, `chunk_id`, original section `text`, and `source`. Each JSON text payload also matched its structured payload.

| Input | Limit | MiniLM via MCP and direct | TF-IDF direct | MCP error |
|---|---:|---|---|---|
| How much for two garden visits? Can you confirm the first for Friday? | 3 | SG-04, VQ-02 | SG-04, SG-01 | false |
| Do you serve ZIP code 02139? | 3 | `[]` | `[]` | false |
| When someone checks my flower beds, will they text me photos of anything that looks unhealthy? | 3 | SG-04 | SG-04 | false |
| mowing | 0 | Direct Python raised `ValueError`. MCP returned `invalid_limit`, message `Provide a positive integer limit.`, `retryable=false`. | — | true |

Three valid payload comparisons passed. All three returned passages across those calls resolved to their exact Markdown sections. The invalid request had an error envelope and no chunks.

## Evidence for the customer questions

- **Garden visits and Friday.** SG-04 establishes the per-visit unit and visit scope. VQ-02 establishes that a quote does not reserve a date and that staff must confirm it. MiniLM supplied both policies. The numeric price requires `calculate_quote`, and Friday availability requires staff confirmation. TF-IDF omitted the date policy.
- **ZIP 02139.** The corpus has no ZIP coverage rule. The empty success supports leaving coverage unconfirmed.
- **Photos.** SG-04 establishes a visual check of existing beds. It gives no commitment to take or text photographs. The citation is exact and the photo policy is undocumented.

The run exercised retrieval and input validation. It made no pricing, proposal, email, or agent calls.

## Handoff verification

| Check | Result |
|---|---|
| Direct Python knowledge tests | 7/7 passed in a fresh checkout. |
| Held-out retrieval quality | All required passages at top three for MiniLM 3/5 and TF-IDF 1/5. Both recovered both passages on 0/2 multi-policy cases. Both returned SG-04 for the unsupported photo request. |
| Real stdio transport | All 3 valid MCP results matched direct MiniLM in full. ZIP coverage returned an empty success. The zero limit returned a non-retryable tool error. |

The handoff run used the pinned local SDK and dependencies, extracted the two model files from the checksum-verified cached archive, and rebuilt passage vectors in the fresh checkout. The shell could not resolve the package index or the model host. A first-time online installation and download remain unverified here. To check both on a connected machine, use a fresh virtual environment, run the linked one-time model download and checksum commands with an empty model directory, and run the three verification commands in the [handoff README](../../app/knowledge/README.md#test-with-jorges-backend).
