# Vanessa → QuoteAI team handoff

**Contribution:** `app/agent/` agentic orchestration for quote intake, clarification, RAG evidence, pricing, proposal generation, human approval and post-approval delivery.

## Integration steps

1. Add this package's `app/agent/` files into a fresh team repository checkout on **your own branch**, then run tests.
2. Read Steeve's exact `steeve/rag/app/knowledge/README.md`; implement `retrieve_company_evidence` adapter using its actual callable and mapping its results to `Evidence`.
3. Read Jorge's MCP server tool schema; implement `request_pricing` and `request_delivery` with actual tool names. Do not invent backend tool names or replace Jorge's backend.
4. Connect Oleksii's UI to the intake/update flow, draft display, and authenticated business-only approval action.
5. Use the demo to prove delivery is blocked until approval. Run integration/end-to-end tests on the actual services and review how retries are handled.

## Five-sentence presentation explanation

'I built the agentic pipeline for QuoteAI. It reads the customer's request and asks for missing details instead of guessing. Once the request is complete, it calls the pricing tools built by Jorge and retrieves supporting company information through Steeve's RAG system. It creates a proposal with itemized pricing and cited source information, but it does not deliver anything yet. Only after a business representative reviews and approves that exact draft can the system request delivery.'

## Unverified dependencies

I could access the public **main repository README**, which identifies `app/agent/` as Vanessa's area. I could not open the linked Google Drive design or the branch-specific knowledge handoff README in this environment. Confirm their contracts before describing this as integrated with the team's deployed services.
