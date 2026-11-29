"""Expose QuoteAI backend operations over local MCP."""

import argparse
import asyncio
from contextlib import closing
import json
from pathlib import Path
import sqlite3

from mcp import types
from mcp.server import Server
from mcp.server.stdio import stdio_server
from mcp.shared.exceptions import MCPError

from app.backend.knowledge_adapter import search_knowledge
from app.backend.pricing import MAX_QUANTITY_LENGTH, calculate_quote
from app.backend import delivery, followups, proposals


QUOTE_TOOL = types.Tool(
    name="calculate_quote",
    description="Calculate a USD quote using the synthetic QuoteAI service catalog.",
    input_schema={
        "type": "object",
        "properties": {
            "items": {
                "type": "array",
                "minItems": 1,
                "items": {
                    "type": "object",
                    "properties": {
                        "service_id": {"type": "string"},
                        "quantity": {
                            "type": "string",
                            "maxLength": MAX_QUANTITY_LENGTH,
                            "description": 'A positive decimal quantity such as "2500".',
                        },
                        "unit": {"type": "string", "enum": ["sq_ft", "hour", "visit"]},
                        "options": {"type": "object", "maxProperties": 0},
                    },
                    "required": ["service_id", "quantity", "unit"],
                    "additionalProperties": False,
                },
            },
        },
        "required": ["items"],
        "additionalProperties": False,
    },
)


KNOWLEDGE_TOOL = types.Tool(
    name="search_knowledge",
    description="Find relevant company document passages and their source references.",
    input_schema={
        "type": "object",
        "properties": {
            "query": {"type": "string", "minLength": 1},
            "limit": {"type": "integer", "minimum": 1},
        },
        "required": ["query", "limit"],
        "additionalProperties": False,
    },
)


SAVE_TOOL = types.Tool(
    name="save_proposal",
    description="Save a new proposal or append a revision using a saved pricing snapshot.",
    input_schema=proposals.SAVE_SCHEMA,
)
GET_TOOL = types.Tool(
    name="get_proposal",
    description="Retrieve the latest proposal or a specific saved version.",
    input_schema=proposals.GET_SCHEMA,
)


SEND_TOOL = types.Tool(
    name="send_proposal",
    description="Stage an approved proposal in the simulated local email outbox.",
    input_schema=delivery.SEND_SCHEMA,
)
FOLLOWUP_TOOL = types.Tool(
    name="schedule_followup",
    description="Schedule a simulated follow-up for a successful local delivery.",
    input_schema=followups.SCHEDULE_SCHEMA,
)


def create_server(
    database_path: Path,
    retriever_path: str | None = None,
    *,
    renderer_path: str | None = None,
    followup_seconds: int = followups.DEFAULT_INTERVAL_SECONDS,
) -> Server:
    database_uri = f"{database_path.resolve().as_uri()}?mode=rw"

    async def list_tools(context, params):
        return types.ListToolsResult(tools=[
            QUOTE_TOOL, KNOWLEDGE_TOOL, SAVE_TOOL, GET_TOOL, SEND_TOOL, FOLLOWUP_TOOL,
        ])

    async def call_tool(context, params: types.CallToolRequestParams):
        arguments = params.arguments or {}
        if params.name == KNOWLEDGE_TOOL.name:
            payload = await asyncio.to_thread(search_knowledge, arguments, retriever_path)
        elif params.name == QUOTE_TOOL.name:
            payload = await asyncio.to_thread(quote, arguments)
        elif params.name in (SAVE_TOOL.name, GET_TOOL.name):
            payload = await asyncio.to_thread(proposal_operation, params.name, arguments)
        elif params.name in (SEND_TOOL.name, FOLLOWUP_TOOL.name):
            payload = await asyncio.to_thread(delivery_operation, params.name, arguments)
        else:
            raise MCPError(types.INVALID_PARAMS, "Unknown tool.")

        return types.CallToolResult(
            content=[types.TextContent(type="text", text=json.dumps(payload))],
            structured_content=payload,
            is_error="error" in payload,
        )

    def quote(arguments: dict) -> dict:
        if arguments.keys() != {"items"}:
            return {"error": {
                "code": "invalid_arguments",
                "message": "Provide items as the only tool argument.",
                "retryable": False,
            }}
        try:
            with closing(sqlite3.connect(database_uri, uri=True)) as connection:
                payload = calculate_quote(connection, arguments["items"])
                if "error" not in payload:
                    proposals.initialize_storage(connection)
                    proposals.store_quote(connection, payload)
                return payload
        except sqlite3.Error:
            return {"error": {
                "code": "pricing_unavailable",
                "message": "The pricing catalog could not be read. Check the backend setup.",
                "retryable": False,
            }}

    def proposal_operation(name: str, arguments: dict) -> dict:
        try:
            with closing(sqlite3.connect(database_uri, uri=True)) as connection:
                proposals.initialize_storage(connection)
                operation = proposals.save_proposal if name == SAVE_TOOL.name else proposals.get_proposal
                return operation(connection, arguments)
        except sqlite3.Error:
            return proposals.error("proposal_storage_unavailable", "The proposal database could not be accessed.")

    def delivery_operation(name: str, arguments: dict) -> dict:
        try:
            with closing(sqlite3.connect(database_uri, uri=True)) as connection:
                proposals.initialize_storage(connection)
                delivery.initialize_delivery_storage(connection)
                if name == SEND_TOOL.name:
                    return delivery.send_proposal(connection, arguments, renderer_path=renderer_path)
                return followups.schedule_followup(connection, arguments, interval_seconds=followup_seconds)
        except sqlite3.Error:
            return proposals.error("delivery_storage_unavailable", "The local delivery database could not be accessed.")

    return Server("QuoteAI", on_list_tools=list_tools, on_call_tool=call_tool)


async def serve(
    database_path: Path,
    retriever_path: str | None = None,
    *,
    renderer_path: str | None = None,
    followup_seconds: int = followups.DEFAULT_INTERVAL_SECONDS,
) -> None:
    server = create_server(
        database_path, retriever_path, renderer_path=renderer_path, followup_seconds=followup_seconds,
    )
    async with stdio_server() as (read_stream, write_stream):
        await server.run(read_stream, write_stream, server.create_initialization_options())


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Run the local QuoteAI MCP server.")
    parser.add_argument("--database", type=Path, default=Path("data/generated/pricing.sqlite3"))
    parser.add_argument("--retriever", help="Knowledge retrieval callable as module:function")
    parser.add_argument("--pdf-renderer", help="Proposal PDF renderer as module:function")
    parser.add_argument("--followup-seconds", type=int, default=followups.DEFAULT_INTERVAL_SECONDS,
                        help="Default follow-up delay from simulated delivery, in seconds")
    args = parser.parse_args()
    if args.followup_seconds < 1:
        parser.error("--followup-seconds must be positive")
    asyncio.run(serve(
        args.database,
        args.retriever,
        renderer_path=args.pdf_renderer,
        followup_seconds=args.followup_seconds,
    ))
