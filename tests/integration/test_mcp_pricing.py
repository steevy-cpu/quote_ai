"""Test pricing as an independent client over a real MCP connection."""

from contextlib import closing
import json
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory
import unittest

from mcp import StdioServerParameters
from mcp.client import Client

from app.backend.pricing import initialize_catalog


ROOT = Path(__file__).resolve().parents[2]
MOWING = {"service_id": "lawn_mowing", "quantity": "2500", "unit": "sq_ft"}


class MCPPricingTests(unittest.IsolatedAsyncioTestCase):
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

    async def test_discovers_tool_and_quotes_mowing(self):
        async with Client(self.server) as client:
            listing = await client.list_tools()
            tools = {tool.name: tool for tool in listing.tools}
            self.assertEqual(tools["calculate_quote"].input_schema["required"], ["items"])

            result = await client.call_tool(
                "calculate_quote", {"items": [MOWING]}, read_timeout_seconds=5,
            )
            self.assertFalse(result.is_error)
            quote = result.structured_content
            self.assertEqual(json.loads(result.content[0].text), quote)
            self.assertTrue(quote["quote_id"])
            self.assertEqual(quote["pricing_version"], 1)
            self.assertEqual(quote["currency"], "USD")
            self.assertEqual(quote["items"][0]["unit_price_cents"], 4)
            self.assertEqual(quote["subtotal_cents"], 10000)
            self.assertEqual(quote["tax_cents"], 0)
            self.assertEqual(quote["total_cents"], 10000)

    async def test_invalid_inputs_return_structured_tool_errors(self):
        cases = [
            ({}, "invalid_arguments"),
            ({"items": [MOWING], "extra": True}, "invalid_arguments"),
            ({"items": "invalid"}, "invalid_items"),
            ({"items": []}, "invalid_items"),
            ({"items": [None]}, "invalid_item"),
            ({"items": [dict(MOWING, quantity=2500)]}, "invalid_quantity"),
            ({"items": [dict(MOWING, quantity="0")]}, "invalid_quantity"),
            ({"items": [dict(MOWING, quantity="9" * 5000)]}, "invalid_quantity"),
            ({"items": [dict(MOWING, unit="hour")]}, "invalid_unit"),
            ({"items": [dict(MOWING, service_id="painting")]}, "unsupported_service"),
            ({"items": [dict(MOWING, options={"discount": 10})]}, "unsupported_options"),
        ]
        async with Client(self.server) as client:
            for arguments, code in cases:
                with self.subTest(arguments=arguments):
                    result = await client.call_tool(
                        "calculate_quote", arguments, read_timeout_seconds=5,
                    )
                    self.assertTrue(result.is_error)
                    self.assertEqual(json.loads(result.content[0].text), result.structured_content)
                    error = result.structured_content["error"]
                    self.assertEqual(error["code"], code)
                    self.assertTrue(error["message"])
                    self.assertFalse(error["retryable"])
