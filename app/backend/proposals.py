"""Store immutable quote and proposal snapshots in the local SQLite database."""

from datetime import datetime, timezone
import json
import sqlite3
from uuid import uuid4

from jsonschema import Draft202012Validator

from app.backend.knowledge_adapter import CHUNK_FIELDS


TEXT = {"type": "string", "pattern": r"\S"}
VERSION = {"type": "integer", "minimum": 1}


def object_schema(properties, required=None):
    return {
        "type": "object",
        "properties": properties,
        "required": list(properties) if required is None else required,
        "additionalProperties": False,
    }


REQUEST = object_schema({
    "schema_version": {"const": "0.1"},
    "request_id": TEXT,
    "customer_name": TEXT,
    "customer_email": TEXT,
    "service_address": TEXT,
    "message": TEXT,
}, ["schema_version", "request_id", "customer_name", "customer_email", "message"])
SAVE_SCHEMA = object_schema({
    "request_id": TEXT,
    "quote_id": TEXT,
    "title": TEXT,
    "scope": TEXT,
    "exclusions": {"type": "array", "items": TEXT},
    "citations": {"type": "array", "items": object_schema(dict.fromkeys(CHUNK_FIELDS, TEXT))},
    "customer_request": REQUEST,
    "proposal_id": TEXT,
    "expected_version": VERSION,
}, ["request_id", "quote_id", "title", "scope", "exclusions", "citations"])
GET_SCHEMA = object_schema({"proposal_id": TEXT, "version": VERSION}, ["proposal_id"])
SAVE_VALIDATOR = Draft202012Validator(SAVE_SCHEMA)
GET_VALIDATOR = Draft202012Validator(GET_SCHEMA)


def error(code, message):
    return {"error": {"code": code, "message": message, "retryable": False}}


def initialize_storage(connection: sqlite3.Connection) -> None:
    connection.execute("PRAGMA foreign_keys = ON")
    connection.executescript("""
        CREATE TABLE IF NOT EXISTS customer_requests (
            request_id TEXT PRIMARY KEY,
            snapshot TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS quote_snapshots (
            quote_id TEXT PRIMARY KEY,
            snapshot TEXT NOT NULL
        );
        CREATE TABLE IF NOT EXISTS proposal_versions (
            proposal_id TEXT NOT NULL,
            version INTEGER NOT NULL CHECK (version > 0),
            request_id TEXT NOT NULL REFERENCES customer_requests(request_id),
            quote_id TEXT NOT NULL REFERENCES quote_snapshots(quote_id),
            title TEXT NOT NULL,
            scope TEXT NOT NULL,
            exclusions TEXT NOT NULL,
            citations TEXT NOT NULL,
            status TEXT NOT NULL,
            created_at TEXT NOT NULL,
            PRIMARY KEY (proposal_id, version)
        );
        CREATE TABLE IF NOT EXISTS proposal_reviews (
            proposal_id TEXT NOT NULL,
            version INTEGER NOT NULL,
            decision TEXT NOT NULL CHECK (decision IN ('approve', 'request_revision')),
            reviewer_id TEXT NOT NULL,
            reviewed_at TEXT NOT NULL,
            comments TEXT,
            PRIMARY KEY (proposal_id, version),
            FOREIGN KEY (proposal_id, version)
                REFERENCES proposal_versions(proposal_id, version)
        );
    """)


def store_quote(connection: sqlite3.Connection, quote: dict) -> None:
    with connection:
        connection.execute(
            "INSERT INTO quote_snapshots (quote_id, snapshot) VALUES (?, ?)",
            (quote["quote_id"], json.dumps(quote)),
        )


def save_proposal(connection: sqlite3.Connection, arguments: dict, *, adjusted_quote=None) -> dict:
    if not SAVE_VALIDATOR.is_valid(arguments):
        return error("invalid_arguments", "Provide valid proposal fields and use only the advertised arguments.")

    proposal_id = arguments.get("proposal_id")
    expected_version = arguments.get("expected_version")
    if (proposal_id is None) != (expected_version is None):
        return error("invalid_arguments", "Provide proposal_id and expected_version together for a revision.")
    if expected_version is not None and type(expected_version) is not int:
        return error("invalid_arguments", "Provide expected_version as a positive integer.")

    request_id = arguments["request_id"]
    request = arguments.get("customer_request")
    if request is not None and request["request_id"] != request_id:
        return error("invalid_customer_request", "The customer request ID must match request_id.")

    # Serialize revision checks and writes so two clients cannot revise the same version.
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        version = 1
        status = "awaiting_approval"
        if proposal_id is None:
            proposal_id = str(uuid4())
        else:
            latest = connection.execute("""
                SELECT version, request_id, status FROM proposal_versions
                WHERE proposal_id = ? ORDER BY version DESC LIMIT 1
            """, (proposal_id,)).fetchone()
            if latest is None:
                return error("proposal_not_found", "The proposal was not found.")
            if latest[0] != expected_version:
                return error("version_conflict", "Retrieve the latest version before revising.")
            if adjusted_quote is not None and latest[2] == "sent":
                return error("already_staged", "Create a new draft version before adjusting a staged proposal.")
            if latest[1] != request_id:
                return error("invalid_customer_request", "A revision must keep the original request ID.")
            version = latest[0] + 1
            status = "drafting"

        quote_id = arguments["quote_id"]
        if adjusted_quote is None and connection.execute(
            "SELECT 1 FROM quote_snapshots WHERE quote_id = ?", (quote_id,),
        ).fetchone() is None:
            return error("quote_not_found", "Calculate the quote through MCP before saving the proposal.")

        saved_request = connection.execute(
            "SELECT snapshot FROM customer_requests WHERE request_id = ?", (request_id,),
        ).fetchone()
        if saved_request is None:
            if request is None:
                return error("request_not_found", "Include customer_request the first time this request ID is used.")
            connection.execute(
                "INSERT INTO customer_requests (request_id, snapshot) VALUES (?, ?)",
                (request_id, json.dumps(request)),
            )
        elif request is not None and request != json.loads(saved_request[0]):
            return error("request_conflict", "This request ID already belongs to a different customer request.")

        if adjusted_quote is not None:
            connection.execute("INSERT INTO quote_snapshots VALUES (?, ?)", (quote_id, json.dumps(adjusted_quote)))

        connection.execute("""
            INSERT INTO proposal_versions (
                proposal_id, version, request_id, quote_id, title, scope,
                exclusions, citations, status, created_at
            ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            proposal_id, version, request_id, quote_id, arguments["title"], arguments["scope"],
            json.dumps(arguments["exclusions"]), json.dumps(arguments["citations"]),
            status, datetime.now(timezone.utc).isoformat(),
        ))
    return {"proposal_id": proposal_id, "version": version, "status": status}


def get_proposal(connection: sqlite3.Connection, arguments: dict) -> dict:
    version = arguments.get("version")
    if not GET_VALIDATOR.is_valid(arguments) or (version is not None and type(version) is not int):
        return error("invalid_arguments", "Provide a proposal ID and, optionally, a positive integer version.")

    # SQLite integers have a signed 64-bit range.
    if version is not None and version > 2**63 - 1:
        return error("proposal_not_found", "The proposal or requested version was not found.")

    cursor = connection.execute("""
        SELECT p.*, r.snapshot AS customer_request, q.snapshot AS quote,
               review.decision AS review_decision, review.reviewed_at, review.comments
        FROM proposal_versions AS p
        JOIN customer_requests AS r USING (request_id)
        JOIN quote_snapshots AS q USING (quote_id)
        LEFT JOIN proposal_reviews AS review USING (proposal_id, version)
        WHERE p.proposal_id = ? AND (? IS NULL OR p.version = ?)
        ORDER BY p.version DESC LIMIT 1
    """, (arguments["proposal_id"], version, version))
    cursor.row_factory = sqlite3.Row
    row = cursor.fetchone()
    if row is None:
        return error("proposal_not_found", "The proposal or requested version was not found.")

    proposal = dict(row)
    decision = proposal.pop("review_decision")
    reviewed_at = proposal.pop("reviewed_at")
    comments = proposal.pop("comments")
    if decision is not None:
        proposal["review"] = {"decision": decision, "reviewed_at": reviewed_at, "comments": comments}
    for key in ("customer_request", "quote", "exclusions", "citations"):
        proposal[key] = json.loads(proposal[key])
    return proposal
