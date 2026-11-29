"""Run the QuoteAI backend demo against an isolated synthetic SQLite database."""

import asyncio
from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory

from mcp import StdioServerParameters
from mcp.client import Client

from app.backend.approval import TrustedReviewer, approve_proposal
from app.backend.delivery import initialize_delivery_storage
from app.backend.followups import record_customer_response, run_due_followups
from app.backend.pricing import initialize_catalog
from app.backend.proposals import initialize_storage


ROOT = Path(__file__).resolve().parents[2]


def demo_retrieve(*, query, limit):
    """Provide one fictional source in place of Steeve's RAG component."""
    if "mowing" not in query.lower():
        return []
    return [{
        "document_id": "demo-service-guide",
        "chunk_id": "demo-mowing-policy",
        "text": "Fictional policy for the demo. Lawn mowing includes edging.",
        "source": "Mock landscaping guide, section 1",
    }][:limit]


def check(condition, message):
    if not condition:
        raise RuntimeError(message)


async def call(client, tool, arguments, *, expected_error=None):
    result = await client.call_tool(tool, arguments, read_timeout_seconds=5)
    payload = result.structured_content
    if expected_error is None:
        check(not result.is_error, f"{tool} failed with {payload}")
    else:
        check(result.is_error and payload["error"]["code"] == expected_error,
              f"{tool} did not return the expected {expected_error} error")
    return payload


async def demonstrate(database):
    server = StdioServerParameters(
        command=sys.executable,
        args=[
            "-m", "app.backend.mcp_server", "--database", str(database),
            "--retriever", "app.backend.demo:demo_retrieve", "--followup-seconds", "30",
        ],
        cwd=ROOT,
    )
    print("QuoteAI demo using synthetic data, a mock retriever, simulated review, and a local outbox.")
    async with Client(server) as client:
        listing = await client.list_tools()
        print("MCP tools discovered — " + ", ".join(tool.name for tool in listing.tools))

        knowledge = await call(client, "search_knowledge", {"query": "What does mowing include?", "limit": 1})
        citations = knowledge["chunks"]
        check(len(citations) == 1, "The mock source was not returned.")
        print(f"Mock knowledge source — {citations[0]['source']}")

        quote = await call(client, "calculate_quote", {"items": [
            {"service_id": "lawn_mowing", "quantity": "2500", "unit": "sq_ft"},
        ]})
        check(quote["total_cents"] == 10000, "Expected the saved quote to total $100.00.")
        print("SQLite pricing — 2,500 square feet at $0.04 is $100.00.")

        draft = {
            "request_id": "demo-request-001",
            "customer_request": {
                "schema_version": "0.1", "request_id": "demo-request-001",
                "customer_name": "Demo Customer", "customer_email": "customer@example.com",
                "message": "Please quote mowing a 2,500-square-foot lawn.",
            },
            "quote_id": quote["quote_id"], "title": "Demo mowing proposal",
            "scope": "Mow the lawn.", "exclusions": ["Clipping removal"], "citations": citations,
        }
        first = await call(client, "save_proposal", draft)
        target = {"proposal_id": first["proposal_id"], "version": 1}
        send = target | {"idempotency_key": "demo-send-v1"}
        check(first["version"] == 1 and first["status"] == "awaiting_approval", "Version 1 should await review.")
        await call(client, "send_proposal", send, expected_error="delivery_not_eligible")
        print("Version 1 saved. Delivery before review was blocked.")

        # This fixture stands in for the future authenticated human review interface.
        reviewer = TrustedReviewer("demo-reviewer")
        with closing(sqlite3.connect(database)) as connection:
            initialize_storage(connection)
            review = approve_proposal(connection, **target, decision="approve", reviewer=reviewer)
        check(review.get("status") == "approved", "The simulated reviewer could not approve version 1.")

        second = await call(client, "save_proposal", draft | {
            "proposal_id": target["proposal_id"], "expected_version": 1, "scope": "Mow and edge the lawn.",
        })
        original = await call(client, "get_proposal", target)
        check(second["version"] == 2 and original["scope"] == draft["scope"], "Version history was lost.")
        await call(client, "send_proposal", send, expected_error="delivery_not_eligible")
        target["version"] = 2
        send = target | {"idempotency_key": "demo-send-v2"}
        await call(client, "send_proposal", send, expected_error="delivery_not_eligible")
        print("Version 2 saved. The original is still readable, and both sends were blocked until fresh review.")

        with closing(sqlite3.connect(database)) as connection:
            initialize_storage(connection)
            review = approve_proposal(connection, **target, decision="approve", reviewer=reviewer)
        check(review.get("status") == "approved", "The simulated reviewer could not approve version 2.")
        delivery = await call(client, "send_proposal", send)
        check(await call(client, "send_proposal", send) == delivery, "A send retry changed the delivery ID.")
        print("Version 2 approved by the simulated reviewer and recorded once in the outbox with a text substitute.")

        schedule = {"delivery_id": delivery["delivery_id"]}
        job = await call(client, "schedule_followup", schedule)
        check(job["status"] == "pending", "Expected a pending follow-up.")
        print("Follow-up scheduled. The demo uses an accelerated 30-second delay.")

    async with Client(server) as client:
        check(await call(client, "schedule_followup", schedule) == job, "The follow-up did not survive restart.")
        print("MCP server restarted. The same follow-up was still pending.")
        due = datetime.fromisoformat(job["due_at"])
        with closing(sqlite3.connect(database)) as connection:
            initialize_storage(connection)
            initialize_delivery_storage(connection)
            response = record_customer_response(
                connection, delivery["delivery_id"], "replied", clock=lambda: due - timedelta(seconds=1),
            )
            worker = run_due_followups(connection, clock=lambda: due)
            counts = dict(connection.execute("SELECT kind, COUNT(*) FROM email_outbox GROUP BY kind"))
        canceled = await call(client, "schedule_followup", schedule)
        check(response.get("response") == "replied" and canceled["status"] == "canceled",
              "The simulated reply did not cancel the follow-up.")
        check(worker["sent"] == 0 and counts == {"proposal": 1}, "The canceled reminder reached the outbox.")
        print("Synthetic reply recorded. At the simulated due time, the job was canceled and no reminder was staged.")

    print("DEMO PASSED — one simulated proposal delivery and zero follow-up messages.")


def main():
    with TemporaryDirectory(prefix="quoteai-demo-") as folder:
        database = Path(folder) / "demo.sqlite3"
        with closing(sqlite3.connect(database)) as connection:
            initialize_catalog(connection)
        asyncio.run(demonstrate(database))


if __name__ == "__main__":
    main()
