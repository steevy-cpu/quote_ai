"""Exercise knowledge search over MCP with a synthetic test-only retriever."""

import json
from pathlib import Path
import sys
import unittest

from mcp import StdioServerParameters
from mcp.client import Client


ROOT = Path(__file__).resolve().parents[2]
MOCK_RETRIEVER = "tests.integration.test_mcp_knowledge:mock_retrieve"
MOCK_CHUNKS = [
    {
        "document_id": "mock-landscaping-policy",
        "chunk_id": "mock-001",
        "text": "Synthetic policy: a mowing visit includes edging.",
        "source": "Mock landscaping handbook, section 1",
    },
    {
        "document_id": "mock-landscaping-policy",
        "chunk_id": "mock-002",
        "text": "Synthetic policy: clear the lawn before a mowing visit.",
        "source": "Mock landscaping handbook, section 2",
    },
]


def mock_retrieve(*, query, limit):
    """Return scripted data for tests without running a RAG pipeline."""
    if query == "mowing":
        return MOCK_CHUNKS[:limit]
    if query == "simulate outage":
        raise ConnectionError("Internal test details that must stay private.")
    if query == "missing source":
        return [{"text": "An uncited test passage"}]
    return []


class MCPKnowledgeTests(unittest.IsolatedAsyncioTestCase):
    def client(self, retriever=MOCK_RETRIEVER):
        args = ["-m", "app.backend.mcp_server"]
        if retriever is not None:
            args.extend(["--retriever", retriever])
        return Client(StdioServerParameters(command=sys.executable, args=args, cwd=ROOT))

    async def test_discovers_tool_and_returns_relevant_passages_with_sources(self):
        async with self.client() as client:
            tools = {tool.name: tool for tool in (await client.list_tools()).tools}
            self.assertEqual(tools["search_knowledge"].input_schema["required"], ["query", "limit"])
            result = await client.call_tool(
                "search_knowledge", {"query": " mowing ", "limit": 1}, read_timeout_seconds=5,
            )
            self.assertFalse(result.is_error)
            self.assertEqual(result.structured_content, {"chunks": MOCK_CHUNKS[:1]})
            self.assertEqual(json.loads(result.content[0].text), result.structured_content)

    async def test_no_matching_passages_is_an_empty_success(self):
        async with self.client() as client:
            result = await client.call_tool(
                "search_knowledge", {"query": "painting", "limit": 2}, read_timeout_seconds=5,
            )
            self.assertFalse(result.is_error)
            self.assertEqual(result.structured_content, {"chunks": []})

    async def test_invalid_inputs_return_structured_errors(self):
        cases = [
            ({"query": "mowing"}, "invalid_arguments"),
            ({"query": "mowing", "limit": 1, "extra": True}, "invalid_arguments"),
            ({"query": " ", "limit": 1}, "invalid_query"),
            ({"query": 123, "limit": 1}, "invalid_query"),
            ({"query": "mowing", "limit": 0}, "invalid_limit"),
            ({"query": "mowing", "limit": True}, "invalid_limit"),
            ({"query": "mowing", "limit": "2"}, "invalid_limit"),
        ]
        async with self.client() as client:
            for arguments, code in cases:
                with self.subTest(arguments=arguments):
                    result = await client.call_tool("search_knowledge", arguments, read_timeout_seconds=5)
                    self.assert_tool_error(result, code, retryable=False)

    async def test_unconfigured_or_missing_retriever_returns_an_error(self):
        for retriever in (None, "app.knowledge.missing_module:retrieve"):
            with self.subTest(retriever=retriever):
                async with self.client(retriever) as client:
                    result = await client.call_tool(
                        "search_knowledge", {"query": "mowing", "limit": 1}, read_timeout_seconds=5,
                    )
                    self.assert_tool_error(result, "retrieval_unavailable", retryable=False)

    async def test_service_outage_returns_a_retryable_error_without_private_details(self):
        async with self.client() as client:
            result = await client.call_tool(
                "search_knowledge", {"query": "simulate outage", "limit": 1}, read_timeout_seconds=5,
            )
            self.assert_tool_error(result, "retrieval_unavailable", retryable=True)
            self.assertNotIn("Internal test details", result.content[0].text)

    async def test_retriever_passages_without_sources_are_rejected(self):
        async with self.client() as client:
            result = await client.call_tool(
                "search_knowledge", {"query": "missing source", "limit": 1}, read_timeout_seconds=5,
            )
            self.assert_tool_error(result, "invalid_retrieval_result", retryable=False)

    def assert_tool_error(self, result, code, *, retryable):
        self.assertTrue(result.is_error)
        self.assertEqual(json.loads(result.content[0].text), result.structured_content)
        error = result.structured_content["error"]
        self.assertEqual(error["code"], code)
        self.assertIs(error["retryable"], retryable)
        self.assertTrue(error["message"])
