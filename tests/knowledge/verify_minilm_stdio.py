"""Run in the combined worktree with PYTHONPATH=. python -B tests/knowledge/verify_minilm_stdio.py."""

import asyncio
import json
import os
from pathlib import Path
import sys

from mcp import StdioServerParameters
from mcp.client import Client

from app.knowledge import retrieval, semantic
from evaluate_dev import CASES, verify_citation


ROOT = Path(__file__).resolve().parents[2]


async def main():
    heldout = json.loads(Path(__file__).with_name("heldout_cases.json").read_text(encoding="utf-8"))
    photo = next(case["message"] for case in heldout if case["id"] == "Q6")
    queries = [
        ("Garden visits and Friday", CASES[7].question, 3, ["SG-04", "VQ-02"]),
        ("ZIP coverage", CASES[9].question, 3, []),
        ("Photos", photo, 3, ["SG-04"]),
    ]
    args = ["-B", "-m", "app.backend.mcp_server", "--retriever", "app.knowledge.semantic:retrieve"]
    env = {"QUOTEAI_MODEL_DIR": os.environ.get("QUOTEAI_MODEL_DIR", str(semantic.DEFAULT_MODEL_DIR))}
    params = StdioServerParameters(command=sys.executable, args=args, cwd=ROOT, env=env)
    async with Client(params) as client:
        tools = {tool.name: tool for tool in (await client.list_tools()).tools}
        schema = tools["search_knowledge"].input_schema
        assert schema["required"] == ["query", "limit"] and schema["additionalProperties"] is False
        print("Discovered:", ", ".join(tools))
        print("search_knowledge schema:", json.dumps(schema, sort_keys=True))
        for label, query, limit, expected in queries:
            arguments = {"query": query, "limit": limit}
            direct = semantic.retrieve(**arguments)
            baseline = retrieval.retrieve(**arguments)
            result = await client.call_tool("search_knowledge", arguments, read_timeout_seconds=60)
            assert not result.is_error, result.structured_content
            assert result.structured_content == {"chunks": direct}
            assert json.loads(result.content[0].text) == result.structured_content
            chunks = result.structured_content["chunks"]
            for passage in chunks:
                verify_citation(passage)
            actual = [p["chunk_id"] for p in chunks]
            assert actual == expected, (label, actual)
            print(f"{label}: limit={limit}, MCP=direct={actual}, TF-IDF={[p['chunk_id'] for p in baseline]}, "
                  f"is_error={result.is_error}, exact citations={len(chunks)}")
        invalid = {"query": "mowing", "limit": 0}
        try:
            semantic.retrieve(**invalid)
        except ValueError as exc:
            print("Invalid direct input:", exc)
        else:
            raise AssertionError("Direct retrieval accepted a zero limit")
        result = await client.call_tool("search_knowledge", invalid, read_timeout_seconds=60)
        error = result.structured_content["error"]
        assert result.is_error and error["code"] == "invalid_limit" and error["retryable"] is False
        assert "chunks" not in result.structured_content and json.loads(result.content[0].text) == result.structured_content
        print("Invalid MCP input: is_error=True,", json.dumps(error, sort_keys=True))


if __name__ == "__main__":
    asyncio.run(main())
