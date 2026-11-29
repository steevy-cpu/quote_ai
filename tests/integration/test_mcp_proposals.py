"""Exercise proposal storage through an independent MCP client."""

from contextlib import closing
from datetime import datetime, timedelta
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import unittest

from mcp import StdioServerParameters
from mcp.client import Client

from app.backend.pricing import initialize_catalog


ROOT = Path(__file__).resolve().parents[2]
REQUEST = {
    "schema_version": "0.1",
    "request_id": "demo-proposal-request",
    "customer_name": "Demo Customer",
    "customer_email": "customer@example.com",
    "message": "Please quote mowing a 2,500-square-foot lawn.",
}
CITATION = {
    "document_id": "mock-handbook",
    "chunk_id": "mock-mowing",
    "text": "Synthetic example: mowing includes edging.",
    "source": "Mock landscaping handbook, section 1",
}


class MCPProposalTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        directory = self.enterContext(TemporaryDirectory())
        database = Path(directory) / "pricing.sqlite3"
        with closing(sqlite3.connect(database)) as connection:
            initialize_catalog(connection)
        self.server = StdioServerParameters(
            command=sys.executable,
            args=["-m", "app.backend.mcp_server", "--database", str(database)],
            cwd=ROOT,
        )

    async def call(self, client, tool, arguments, error=None):
        result = await client.call_tool(tool, arguments, read_timeout_seconds=5)
        self.assertEqual(result.is_error, error is not None, result.structured_content)
        if error is not None:
            self.assertEqual(result.structured_content["error"]["code"], error)
        return result.structured_content

    async def quote(self, client, quantity="2500"):
        return await self.call(client, "calculate_quote", {"items": [
            {"service_id": "lawn_mowing", "unit": "sq_ft", "quantity": quantity}
        ]})

    def draft(self, quote):
        return {
            "request_id": REQUEST["request_id"],
            "customer_request": REQUEST,
            "quote_id": quote["quote_id"],
            "title": "Synthetic mowing proposal",
            "scope": "Mow and edge the lawn.",
            "exclusions": ["Clipping removal"],
            "citations": [CITATION],
        }

    async def test_create_and_retrieve_saved_proposal(self):
        async with Client(self.server) as client:
            tools = {tool.name for tool in (await client.list_tools()).tools}
            self.assertTrue({"save_proposal", "get_proposal"} <= tools)
            quote = await self.quote(client)
            draft = self.draft(quote)
            saved = await self.call(client, "save_proposal", draft)
            self.assertEqual((saved["version"], saved["status"]), (1, "awaiting_approval"))
            proposal = await self.call(client, "get_proposal", {"proposal_id": saved["proposal_id"]})

        for key, value in (draft | saved).items():
            self.assertEqual(proposal[key], value)
        self.assertEqual(proposal["quote"], quote)
        self.assertEqual(proposal["quote"]["total_cents"], 10000)
        self.assertEqual(datetime.fromisoformat(proposal["created_at"]).utcoffset(), timedelta(0))

    async def test_revisions_preserve_prior_versions_and_reject_stale_edits(self):
        async with Client(self.server) as client:
            quote = await self.quote(client)
            draft = self.draft(quote)
            saved = await self.call(client, "save_proposal", draft)
            identity = {"proposal_id": saved["proposal_id"]}
            old = await self.call(client, "get_proposal", identity)
            new_quote = await self.quote(client, "3000")
            revision = draft | identity | {
                "expected_version": 1, "scope": "Mow a larger area.", "quote_id": new_quote["quote_id"],
            }
            del revision["customer_request"]
            await self.call(client, "save_proposal", revision | {"status": "approved"}, "invalid_arguments")
            revised = await self.call(client, "save_proposal", revision)
            self.assertEqual(revised, identity | {"version": 2, "status": "drafting"})
            latest = await self.call(client, "get_proposal", identity)
            self.assertEqual(latest["quote"]["total_cents"], 12000)
            self.assertEqual(latest["scope"], revision["scope"])
            self.assertEqual(await self.call(client, "get_proposal", identity | {"version": 1}), old)
            await self.call(client, "save_proposal", revision, "version_conflict")
            await self.call(client, "get_proposal", identity | {"version": 3}, "proposal_not_found")

    async def test_rejects_invalid_or_missing_records(self):
        async with Client(self.server) as client:
            quote = await self.quote(client)
            draft = self.draft(quote)
            for changes, code in [
                ({"title": " "}, "invalid_arguments"),
                ({"citations": [{"text": "Missing source"}]}, "invalid_arguments"),
                ({"total_cents": 1}, "invalid_arguments"),
                ({"status": "approved"}, "invalid_arguments"),
                ({"quote_id": "unknown"}, "quote_not_found"),
                ({"customer_request": REQUEST | {"request_id": "wrong"}}, "invalid_customer_request"),
                ({"proposal_id": "unknown", "expected_version": 1}, "proposal_not_found"),
                ({"proposal_id": "unknown"}, "invalid_arguments"),
            ]:
                with self.subTest(changes=changes):
                    await self.call(client, "save_proposal", draft | changes, code)
            del draft["customer_request"]
            await self.call(client, "save_proposal", draft, "request_not_found")
            await self.call(client, "get_proposal", {"proposal_id": "unknown"}, "proposal_not_found")
            await self.call(
                client, "get_proposal", {"proposal_id": "unknown", "version": True}, "invalid_arguments",
            )

    async def test_quotes_and_proposals_survive_server_restarts(self):
        async with Client(self.server) as client:
            quote = await self.quote(client)

        async with Client(self.server) as client:
            saved = await self.call(client, "save_proposal", self.draft(quote))
            key = {"proposal_id": saved["proposal_id"], "version": 1}
            before_restart = await self.call(client, "get_proposal", key)

        async with Client(self.server) as client:
            self.assertEqual(await self.call(client, "get_proposal", key), before_restart)
