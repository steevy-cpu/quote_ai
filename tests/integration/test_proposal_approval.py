"""Exercise approval with simulated authentication and a real MCP agent boundary."""

from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import unittest

from mcp import StdioServerParameters
from mcp.client import Client
from mcp.shared.exceptions import MCPError

from app.backend.approval import TrustedReviewer, approve_proposal, is_delivery_eligible
from app.backend.pricing import initialize_catalog
from app.backend.proposals import initialize_storage


ROOT = Path(__file__).resolve().parents[2]
TEST_REVIEWER = TrustedReviewer("synthetic-reviewer")


class ProposalApprovalTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.database = Path(self.enterContext(TemporaryDirectory())) / "pricing.sqlite3"
        with closing(sqlite3.connect(self.database)) as connection:
            initialize_catalog(connection)
        self.server = StdioServerParameters(
            command=sys.executable,
            args=["-m", "app.backend.mcp_server", "--database", str(self.database)],
            cwd=ROOT,
        )

    async def call(self, client, name, arguments):
        result = await client.call_tool(name, arguments, read_timeout_seconds=5)
        self.assertFalse(result.is_error, result.structured_content)
        return result.structured_content

    async def create_proposal(self, client):
        quote = await self.call(client, "calculate_quote", {"items": [
            {"service_id": "lawn_mowing", "unit": "sq_ft", "quantity": "2500"},
        ]})
        draft = {
            "request_id": "synthetic-request",
            "customer_request": {
                "schema_version": "0.1", "request_id": "synthetic-request",
                "customer_name": "Demo Customer", "customer_email": "customer@example.com",
                "message": "Mow a 2,500-square-foot lawn.",
            },
            "quote_id": quote["quote_id"], "title": "Synthetic quote",
            "scope": "Mow the lawn.", "exclusions": [], "citations": [],
        }
        saved = await self.call(client, "save_proposal", draft)
        return saved["proposal_id"], draft

    def _simulate_review(self, proposal_id, version=1, decision="approve", **options):
        """Supply simulated server-side identity exclusively in the test process."""
        options.setdefault("reviewer", TEST_REVIEWER)
        with closing(sqlite3.connect(self.database)) as connection:
            initialize_storage(connection)
            return approve_proposal(connection, proposal_id, version, decision, **options)

    def eligible(self, proposal_id, version):
        with closing(sqlite3.connect(self.database)) as connection:
            return is_delivery_eligible(connection, proposal_id, version)

    async def test_valid_approval_persists_and_exact_retry_returns_original_review(self):
        async with Client(self.server) as client:
            proposal_id, _ = await self.create_proposal(client)
            self.assertFalse(self.eligible(proposal_id, 1))
            first = self._simulate_review(proposal_id, comments="Reviewed synthetic scope.")
            repeated = self._simulate_review(proposal_id, comments="Reviewed synthetic scope.")
            self.assertEqual(first, repeated)
            self.assertEqual(first["status"], "approved")
            self.assertEqual(first["reviewer_id"], TEST_REVIEWER.reviewer_id)
            self.assertEqual(datetime.fromisoformat(first["reviewed_at"]).utcoffset(), timedelta(0))
            conflict = self._simulate_review(proposal_id, decision="request_revision")
            self.assertEqual(conflict["error"]["code"], "review_conflict")

        async with Client(self.server) as client:
            saved = await self.call(client, "get_proposal", {"proposal_id": proposal_id})
            self.assertEqual(saved["status"], "approved")
            self.assertEqual(saved["review"], {
                "decision": "approve", "comments": first["comments"], "reviewed_at": first["reviewed_at"],
            })
            self.assertTrue(self.eligible(proposal_id, 1))
            with closing(sqlite3.connect(self.database)) as connection:
                rows = connection.execute("SELECT reviewer_id FROM proposal_reviews").fetchall()
                self.assertEqual(rows, [(TEST_REVIEWER.reviewer_id,)])

    async def test_agent_and_untrusted_reviewer_cannot_approve(self):
        async with Client(self.server) as client:
            proposal_id, _ = await self.create_proposal(client)
            listing = await client.list_tools()
            self.assertNotIn("approve_proposal", {tool.name for tool in listing.tools})
            with self.assertRaisesRegex(MCPError, "Unknown tool"):
                await client.call_tool("approve_proposal", {
                    "proposal_id": proposal_id, "version": 1,
                    "reviewer_id": TEST_REVIEWER.reviewer_id, "decision": "approve",
                }, read_timeout_seconds=5)
            for reviewer in (None, TEST_REVIEWER.reviewer_id, {"reviewer_id": TEST_REVIEWER.reviewer_id}):
                response = self._simulate_review(proposal_id, reviewer=reviewer)
                self.assertEqual(response["error"]["code"], "unauthorized_reviewer")
            self.assertFalse(self.eligible(proposal_id, 1))
            proposal = await self.call(client, "get_proposal", {"proposal_id": proposal_id})
            self.assertEqual(proposal["status"], "awaiting_approval")
            self.assertNotIn("review", proposal)

    async def test_revision_request_records_comments_and_requires_new_version(self):
        async with Client(self.server) as client:
            proposal_id, draft = await self.create_proposal(client)
            review = self._simulate_review(proposal_id, decision="request_revision", comments="Clarify edging.")
            self.assertEqual(review["status"], "drafting")
            self.assertFalse(self.eligible(proposal_id, 1))
            saved = await self.call(client, "get_proposal", {"proposal_id": proposal_id})
            self.assertEqual(saved["review"]["comments"], "Clarify edging.")
            self.assertEqual(self._simulate_review(proposal_id)["error"]["code"], "review_conflict")
            await self.call(client, "save_proposal", draft | {
                "proposal_id": proposal_id, "expected_version": 1, "scope": "Mow and edge the lawn.",
            })
            self.assertFalse(self.eligible(proposal_id, 2))
            self.assertEqual(self._simulate_review(proposal_id, 2)["status"], "approved")
            self.assertTrue(self.eligible(proposal_id, 2))

    async def test_edit_invalidates_approved_version_and_stale_reviews_are_blocked(self):
        async with Client(self.server) as client:
            proposal_id, draft = await self.create_proposal(client)
            self._simulate_review(proposal_id)
            await self.call(client, "save_proposal", draft | {
                "proposal_id": proposal_id, "expected_version": 1, "scope": "Updated synthetic scope.",
            })
            self.assertFalse(self.eligible(proposal_id, 1))
            self.assertFalse(self.eligible(proposal_id, 2))
            self.assertEqual(self._simulate_review(proposal_id)["error"]["code"], "version_conflict")
            self.assertEqual(self._simulate_review(proposal_id, 3)["error"]["code"], "proposal_not_found")
            self.assertEqual(self._simulate_review("unknown")["error"]["code"], "proposal_not_found")
            self.assertEqual(self._simulate_review(proposal_id, True)["error"]["code"], "invalid_arguments")
            self.assertEqual(self._simulate_review(proposal_id, 2, "send")["error"]["code"], "invalid_arguments")
            original = await self.call(client, "get_proposal", {"proposal_id": proposal_id, "version": 1})
            self.assertEqual(original["status"], "approved")
            self.assertEqual(self._simulate_review(proposal_id, 2)["status"], "approved")
            self.assertTrue(self.eligible(proposal_id, 2))
