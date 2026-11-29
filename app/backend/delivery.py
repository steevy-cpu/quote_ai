"""Stage simulated proposal email in a local SQLite outbox."""

from datetime import datetime, timezone
from importlib import import_module
import sqlite3
from uuid import uuid4

from jsonschema import Draft202012Validator

from app.backend.approval import is_delivery_eligible
from app.backend.proposals import TEXT, VERSION, error, get_proposal, object_schema


SEND_SCHEMA = object_schema({"proposal_id": TEXT, "version": VERSION, "idempotency_key": TEXT})
SEND_VALIDATOR = Draft202012Validator(SEND_SCHEMA)


def utc_now():
    return datetime.now(timezone.utc)


def timestamp(value):
    return value.astimezone(timezone.utc).isoformat(timespec="microseconds")


def initialize_delivery_storage(connection: sqlite3.Connection) -> None:
    """Create the outbox and follow-up queue after initializing proposal storage."""
    connection.executescript("""
        CREATE TABLE IF NOT EXISTS email_outbox (
            message_id TEXT PRIMARY KEY,
            kind TEXT NOT NULL CHECK (kind IN ('proposal', 'followup')),
            proposal_id TEXT NOT NULL,
            version INTEGER NOT NULL,
            idempotency_key TEXT UNIQUE,
            recipient TEXT NOT NULL,
            subject TEXT NOT NULL,
            body TEXT NOT NULL,
            created_at TEXT NOT NULL,
            artifact_id TEXT,
            attachment_name TEXT,
            attachment_type TEXT,
            attachment BLOB,
            customer_response TEXT,
            responded_at TEXT,
            UNIQUE (kind, proposal_id, version),
            FOREIGN KEY (proposal_id, version)
                REFERENCES proposal_versions(proposal_id, version)
        );
        CREATE TABLE IF NOT EXISTS followup_jobs (
            job_id TEXT PRIMARY KEY,
            delivery_id TEXT NOT NULL UNIQUE REFERENCES email_outbox(message_id),
            due_at TEXT NOT NULL,
            status TEXT NOT NULL CHECK (status IN ('pending', 'sent', 'canceled')),
            followup_message_id TEXT REFERENCES email_outbox(message_id)
        );
    """)


def _render_attachment(proposal, renderer_path):
    if renderer_path is None:
        text = (
            "TEST SUBSTITUTE ONLY. This is not a PDF.\n"
            f"Proposal: {proposal['proposal_id']}, version {proposal['version']}\n"
        )
        return f"test-{uuid4()}", "test-placeholder.txt", "text/plain", text.encode("utf-8")

    module, function = renderer_path.split(":", 1)
    proposal_id, version = proposal["proposal_id"], proposal["version"]
    artifact = getattr(import_module(module), function)(proposal)
    attachment = artifact["pdf_bytes"]
    if (
        artifact["proposal_id"] != proposal_id
        or type(artifact["version"]) is not int or artifact["version"] != version
        or not isinstance(artifact["artifact_id"], str) or not artifact["artifact_id"].strip()
        or not isinstance(attachment, bytes) or not attachment.startswith(b"%PDF-")
    ):
        raise ValueError("The renderer must return a PDF artifact for the requested proposal version.")
    return artifact["artifact_id"], "proposal.pdf", "application/pdf", attachment


def send_proposal(connection, arguments, *, renderer_path=None, clock=utc_now):
    if (
        not SEND_VALIDATOR.is_valid(arguments)
        or type(arguments["version"]) is not int
        or arguments["version"] > 2**63 - 1
    ):
        return error("invalid_arguments", "Provide a proposal ID, positive integer version, and idempotency key.")

    proposal_id = arguments["proposal_id"]
    version = arguments["version"]
    key = arguments["idempotency_key"]
    # Hold the same write lock as review and revision until staging the message.
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        previous = connection.execute("""
            SELECT message_id, proposal_id, version FROM email_outbox WHERE idempotency_key = ?
        """, (key,)).fetchone()
        if previous is not None:
            if (proposal_id, version) != tuple(previous[1:]):
                return error("idempotency_conflict", "This key belongs to a different delivery request.")
            return {"delivery_id": previous[0], "status": "sent"}

        if not is_delivery_eligible(connection, proposal_id, version):
            sent_version = connection.execute("""
                SELECT 1 FROM email_outbox WHERE kind = 'proposal' AND proposal_id = ? AND version = ?
            """, (proposal_id, version)).fetchone()
            if sent_version is not None:
                return error("already_delivered", "This version was already delivered with another key.")
            return error("delivery_not_eligible", "Only the exact current approved proposal version can be delivered.")

        proposal = get_proposal(connection, {"proposal_id": proposal_id, "version": version})
        recipient = proposal["customer_request"]["customer_email"]
        subject = f"QuoteAI proposal: {proposal['title']}"
        try:
            artifact = _render_attachment(proposal, renderer_path)
        except Exception:
            return error("render_failed", "The configured renderer could not produce the proposal attachment.")

        delivery_id = str(uuid4())
        connection.execute("""
            INSERT INTO email_outbox (
                message_id, kind, proposal_id, version, idempotency_key, recipient,
                subject, body, created_at, artifact_id, attachment_name, attachment_type, attachment
            ) VALUES (?, 'proposal', ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """, (
            delivery_id, proposal_id, version, key, recipient, subject,
            "Simulated proposal delivery. See the attached proposal.", timestamp(clock()), *artifact,
        ))
        connection.execute("""
            UPDATE proposal_versions SET status = 'sent' WHERE proposal_id = ? AND version = ?
        """, (proposal_id, version))

    return {"delivery_id": delivery_id, "status": "sent"}
