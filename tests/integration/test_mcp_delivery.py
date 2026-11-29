"""Test simulated delivery through MCP and the local worker with a fake clock."""

from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import unittest

from mcp import StdioServerParameters
from mcp.client import Client

from app.backend.approval import TrustedReviewer, approve_proposal
from app.backend.followups import record_customer_response, run_due_followups
from app.backend.pricing import initialize_catalog
from app.backend.proposals import initialize_storage


ROOT = Path(__file__).resolve().parents[2]
TEST_REVIEWER = TrustedReviewer("synthetic-delivery-reviewer")


def mock_pdf_renderer(proposal):
    """Exercise the renderer interface with a labeled, test-only PDF byte stub."""
    assert proposal["quote"]["total_cents"] == 10000
    return {
        "artifact_id": "test-pdf-artifact",
        "proposal_id": proposal["proposal_id"],
        "version": proposal["version"],
        "pdf_bytes": b"%PDF-1.4\n% TEST BYTE STUB\n",
    }


def mock_mismatched_renderer(proposal):
    proposal["version"] += 1
    return mock_pdf_renderer(proposal)


class MCPDeliveryTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.database = Path(self.enterContext(TemporaryDirectory())) / "pricing.sqlite3"
        with closing(sqlite3.connect(self.database)) as connection:
            initialize_catalog(connection)

    def client(self, renderer=None):
        args = [
            "-m", "app.backend.mcp_server", "--database", str(self.database),
            "--followup-seconds", "60",
        ]
        if renderer:
            args.extend(["--pdf-renderer", renderer])
        return Client(StdioServerParameters(command=sys.executable, args=args, cwd=ROOT))

    async def call(self, client, tool, arguments, *, error=None):
        result = await client.call_tool(tool, arguments, read_timeout_seconds=5)
        self.assertEqual(result.is_error, error is not None, result.structured_content)
        if error is not None:
            self.assertEqual(result.structured_content["error"]["code"], error)
        return result.structured_content

    async def draft(self, client, request_id="synthetic-delivery-request"):
        quote = await self.call(client, "calculate_quote", {"items": [
            {"service_id": "lawn_mowing", "unit": "sq_ft", "quantity": "2500"},
        ]})
        draft = {
            "request_id": request_id,
            "customer_request": {
                "schema_version": "0.1", "request_id": request_id,
                "customer_name": "Demo Customer", "customer_email": "customer@example.com",
                "message": "Mow a 2,500-square-foot lawn.",
            },
            "quote_id": quote["quote_id"], "title": "Synthetic mowing quote",
            "scope": "Mow the lawn.", "exclusions": [], "citations": [],
        }
        saved = await self.call(client, "save_proposal", draft)
        return saved["proposal_id"], draft

    def approve(self, proposal_id, version=1):
        with closing(sqlite3.connect(self.database)) as connection:
            initialize_storage(connection)
            result = approve_proposal(connection, proposal_id, version, "approve", reviewer=TEST_REVIEWER)
        self.assertEqual(result["status"], "approved")

    def rows(self, query, parameters=()):
        with closing(sqlite3.connect(self.database)) as connection:
            return connection.execute(query, parameters).fetchall()

    def run_worker(self, now):
        with closing(sqlite3.connect(self.database)) as connection:
            return run_due_followups(connection, clock=lambda: now)

    async def test_delivery_and_retries_use_one_outbox_row(self):
        async with self.client() as client:
            tools = {tool.name for tool in (await client.list_tools()).tools}
            self.assertTrue({"send_proposal", "schedule_followup"} <= tools)
            proposal_id, _ = await self.draft(client)
            self.approve(proposal_id)
            arguments = {"proposal_id": proposal_id, "version": 1, "idempotency_key": "send-1"}
            first = await self.call(client, "send_proposal", arguments)
            self.assertEqual(first["status"], "sent")
            sent = await self.call(client, "get_proposal", {"proposal_id": proposal_id})
            self.assertEqual(sent["status"], "sent")

        async with self.client() as client:
            self.assertEqual(await self.call(client, "send_proposal", arguments), first)
            await self.call(
                client, "send_proposal", arguments | {"version": 2}, error="idempotency_conflict",
            )
            await self.call(
                client, "send_proposal", arguments | {"idempotency_key": "new-key"},
                error="already_delivered",
            )

        rows = self.rows("SELECT message_id, recipient, attachment_type, attachment FROM email_outbox")
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0][:3], (first["delivery_id"], "customer@example.com", "text/plain"))
        self.assertIn(b"TEST SUBSTITUTE", rows[0][3])

    async def test_unapproved_and_stale_versions_cannot_send_or_schedule(self):
        async with self.client() as client:
            proposal_id, draft = await self.draft(client)
            arguments = {"proposal_id": proposal_id, "version": 1, "idempotency_key": "send-1"}
            await self.call(client, "send_proposal", arguments | {"approved": True}, error="invalid_arguments")
            await self.call(client, "send_proposal", arguments, error="delivery_not_eligible")
            self.approve(proposal_id)
            await self.call(
                client, "schedule_followup", {"delivery_id": proposal_id}, error="delivery_not_found",
            )
            await self.call(client, "save_proposal", draft | {
                "proposal_id": proposal_id, "expected_version": 1, "scope": "Mow and edge.",
            })
            await self.call(client, "send_proposal", arguments, error="delivery_not_eligible")
            await self.call(client, "send_proposal", arguments | {"version": 2}, error="delivery_not_eligible")
        self.assertEqual(self.rows("SELECT message_id FROM email_outbox"), [])

    async def test_configured_renderer_and_failed_renderer_retry(self):
        async with self.client("app.presentation.missing:render") as client:
            proposal_id, _ = await self.draft(client)
            self.approve(proposal_id)
            arguments = {"proposal_id": proposal_id, "version": 1, "idempotency_key": "render-test"}
            await self.call(client, "send_proposal", arguments, error="render_failed")
            self.assertEqual(self.rows("SELECT message_id FROM email_outbox"), [])

        async with self.client("tests.integration.test_mcp_delivery:mock_mismatched_renderer") as client:
            await self.call(client, "send_proposal", arguments, error="render_failed")
            self.assertEqual(self.rows("SELECT message_id FROM email_outbox"), [])

        async with self.client("tests.integration.test_mcp_delivery:mock_pdf_renderer") as client:
            await self.call(client, "send_proposal", arguments)
        self.assertEqual(
            self.rows("SELECT artifact_id, attachment_type FROM email_outbox"),
            [("test-pdf-artifact", "application/pdf")],
        )

    async def test_followup_persists_and_runs_once_at_configured_interval(self):
        async with self.client() as client:
            proposal_id, _ = await self.draft(client)
            self.approve(proposal_id)
            delivery = await self.call(client, "send_proposal", {
                "proposal_id": proposal_id, "version": 1, "idempotency_key": "send-1",
            })
            arguments = {"delivery_id": delivery["delivery_id"]}
            job = await self.call(client, "schedule_followup", arguments)
            await self.call(
                client, "schedule_followup", arguments | {"due_at": "2030-01-01T00:00:00"},
                error="invalid_due_at",
            )
            created_at = datetime.fromisoformat(self.rows("SELECT created_at FROM email_outbox")[0][0])
            due = datetime.fromisoformat(job["due_at"])
            self.assertEqual(due - created_at, timedelta(seconds=60))

        async with self.client() as client:
            self.assertEqual(await self.call(client, "schedule_followup", arguments), job)
        self.assertEqual(self.run_worker(due - timedelta(microseconds=1)), {"sent": 0, "canceled": 0})
        self.assertEqual(self.run_worker(due), {"sent": 1, "canceled": 0})
        self.assertEqual(self.run_worker(due + timedelta(days=1)), {"sent": 0, "canceled": 0})
        self.assertEqual(self.rows("SELECT kind FROM email_outbox ORDER BY kind"), [("followup",), ("proposal",)])
        self.assertEqual(self.rows("SELECT status FROM followup_jobs"), [("sent",)])

    async def test_customer_response_cancels_pending_job_and_blocks_new_job(self):
        due = datetime.fromisoformat("2030-01-01T00:00:00+00:00")
        async with self.client() as client:
            for index, response in enumerate(("replied", "declined")):
                proposal_id, _ = await self.draft(client, f"synthetic-response-{index}")
                self.approve(proposal_id)
                delivery = await self.call(client, "send_proposal", {
                    "proposal_id": proposal_id, "version": 1, "idempotency_key": f"send-{index}",
                })
                arguments = {"delivery_id": delivery["delivery_id"], "due_at": due.isoformat()}
                if index == 0:
                    await self.call(client, "schedule_followup", arguments)
                with closing(sqlite3.connect(self.database)) as connection:
                    recorded = record_customer_response(
                        connection, delivery["delivery_id"], response, clock=lambda: due - timedelta(days=1),
                    )
                self.assertEqual(recorded["response"], response)
                if index == 0:
                    canceled = await self.call(client, "schedule_followup", arguments)
                    self.assertEqual(canceled["status"], "canceled")
                else:
                    await self.call(client, "schedule_followup", arguments, error="followup_not_eligible")
        self.assertEqual(self.run_worker(due), {"sent": 0, "canceled": 0})
        self.assertEqual(self.rows("SELECT kind FROM email_outbox"), [("proposal",), ("proposal",)])

    async def test_worker_cancels_when_a_new_version_supersedes_the_delivery(self):
        due = datetime.fromisoformat("2030-01-01T00:00:00+00:00")
        async with self.client() as client:
            proposal_id, draft = await self.draft(client)
            self.approve(proposal_id)
            delivery = await self.call(client, "send_proposal", {
                "proposal_id": proposal_id, "version": 1, "idempotency_key": "send-1",
            })
            await self.call(client, "schedule_followup", {
                "delivery_id": delivery["delivery_id"], "due_at": due.isoformat(),
            })
            await self.call(client, "save_proposal", draft | {
                "proposal_id": proposal_id, "expected_version": 1, "scope": "Mow and edge.",
            })
        self.assertEqual(self.run_worker(due), {"sent": 0, "canceled": 1})
        self.assertEqual(self.rows("SELECT status FROM followup_jobs"), [("canceled",)])
