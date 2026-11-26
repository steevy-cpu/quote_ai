"""Run and manage the persistent, local-only follow-up queue."""

import argparse
from contextlib import closing
from datetime import datetime, timedelta
import json
from pathlib import Path
import sqlite3
from time import sleep
from uuid import uuid4

from jsonschema import Draft202012Validator

from app.backend.delivery import initialize_delivery_storage, timestamp, utc_now
from app.backend.proposals import TEXT, error, initialize_storage, object_schema


DEFAULT_INTERVAL_SECONDS = 3 * 24 * 60 * 60
RESPONSE_TYPES = ("replied", "accepted", "declined")
SCHEDULE_SCHEMA = object_schema({"delivery_id": TEXT, "due_at": TEXT}, ["delivery_id"])
SCHEDULE_VALIDATOR = Draft202012Validator(SCHEDULE_SCHEMA)


def _delivered_proposal(connection, delivery_id):
    return connection.execute("""
        SELECT e.proposal_id, e.version, e.recipient, e.created_at, e.customer_response,
               (p.status = 'sent' AND r.decision = 'approve' AND p.version = (
                   SELECT MAX(version) FROM proposal_versions WHERE proposal_id = e.proposal_id
               )) AS is_current_and_approved
        FROM email_outbox AS e
        JOIN proposal_versions AS p USING (proposal_id, version)
        LEFT JOIN proposal_reviews AS r USING (proposal_id, version)
        WHERE e.message_id = ? AND e.kind = 'proposal'
    """, (delivery_id,)).fetchone()


def schedule_followup(connection, arguments, *, interval_seconds=DEFAULT_INTERVAL_SECONDS):
    if not SCHEDULE_VALIDATOR.is_valid(arguments):
        return error("invalid_arguments", "Provide a delivery ID and an optional ISO 8601 due time.")

    due_at = None
    if "due_at" in arguments:
        try:
            value = datetime.fromisoformat(arguments["due_at"])
            if value.utcoffset() is None:
                raise ValueError("A UTC offset is required.")
            due_at = timestamp(value)
        except (ValueError, OverflowError):
            return error("invalid_due_at", "Provide an ISO 8601 timestamp with a UTC offset.")

    delivery_id = arguments["delivery_id"]
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        delivery = _delivered_proposal(connection, delivery_id)
        if delivery is None:
            return error("delivery_not_found", "Schedule follow-ups using a successful proposal delivery ID.")

        previous = connection.execute("""
            SELECT job_id, status, due_at FROM followup_jobs WHERE delivery_id = ?
        """, (delivery_id,)).fetchone()
        if previous is not None:
            if due_at is not None and due_at != previous[2]:
                return error("followup_conflict", "This delivery already has a follow-up job.")
            return {"job_id": previous[0], "status": previous[1], "due_at": previous[2]}

        _, _, _, sent_at, customer_response, eligible = delivery
        if not eligible or customer_response is not None:
            return error("followup_not_eligible", "Follow-ups require a current approved delivery without a response.")
        if due_at is None:
            try:
                due_at = timestamp(datetime.fromisoformat(sent_at) + timedelta(seconds=interval_seconds))
            except OverflowError:
                return error("invalid_due_at", "The configured follow-up interval produces an invalid due time.")

        job_id = str(uuid4())
        connection.execute("""
            INSERT INTO followup_jobs (job_id, delivery_id, due_at, status)
            VALUES (?, ?, ?, 'pending')
        """, (job_id, delivery_id, due_at))
    return {"job_id": job_id, "status": "pending", "due_at": due_at}


def record_customer_response(connection, delivery_id, response, *, clock=utc_now):
    """Record the first response through a trusted local backend interface."""
    if not isinstance(delivery_id, str) or not delivery_id.strip() or response not in RESPONSE_TYPES:
        return error("invalid_arguments", "Provide a delivery ID and a replied, accepted, or declined response.")

    with connection:
        connection.execute("BEGIN IMMEDIATE")
        delivery = _delivered_proposal(connection, delivery_id)
        if delivery is None:
            return error("delivery_not_found", "The proposal delivery was not found.")
        recorded_response = delivery[4]
        if recorded_response is None:
            recorded_response = response
            connection.execute("""
                UPDATE email_outbox SET customer_response = ?, responded_at = ? WHERE message_id = ?
            """, (response, timestamp(clock()), delivery_id))
        connection.execute("""
            UPDATE followup_jobs SET status = 'canceled' WHERE delivery_id = ? AND status = 'pending'
        """, (delivery_id,))
    return {"delivery_id": delivery_id, "response": recorded_response}


def run_due_followups(connection, *, clock=utc_now):
    """Stage due reminders once, or cancel them if the delivery is no longer eligible."""
    now = timestamp(clock())
    counts = {"sent": 0, "canceled": 0}
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        jobs = connection.execute("""
            SELECT job_id, delivery_id FROM followup_jobs
            WHERE status = 'pending' AND due_at <= ? ORDER BY due_at, job_id
        """, (now,)).fetchall()
        for job_id, delivery_id in jobs:
            proposal_id, version, recipient, _, response, eligible = _delivered_proposal(connection, delivery_id)
            if response is not None or not eligible:
                connection.execute("UPDATE followup_jobs SET status = 'canceled' WHERE job_id = ?", (job_id,))
                counts["canceled"] += 1
                continue

            message_id = str(uuid4())
            connection.execute("""
                INSERT INTO email_outbox (
                    message_id, kind, proposal_id, version, recipient, subject, body, created_at
                ) VALUES (?, 'followup', ?, ?, ?, ?, ?, ?)
            """, (message_id, proposal_id, version, recipient, "QuoteAI proposal follow-up",
                  "Simulated reminder about your proposal.", now))
            connection.execute("""
                UPDATE followup_jobs SET status = 'sent', followup_message_id = ? WHERE job_id = ?
            """, (message_id, job_id))
            counts["sent"] += 1
    return counts


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description="Manage the simulated QuoteAI follow-up queue.")
    parser.add_argument("--database", type=Path, default=Path("data/generated/pricing.sqlite3"))
    commands = parser.add_subparsers(dest="command", required=True)
    worker_command = commands.add_parser("run-due", help="Process due follow-ups.")
    worker_command.add_argument("--poll-seconds", type=int, help="Keep checking at this interval")
    response_command = commands.add_parser("record-response", help="Record a synthetic customer response.")
    response_command.add_argument("delivery_id")
    response_command.add_argument("response", choices=RESPONSE_TYPES)
    args = parser.parse_args()
    poll_seconds = getattr(args, "poll_seconds", None)
    if poll_seconds is not None and poll_seconds < 1:
        parser.error("--poll-seconds must be positive")
    database_uri = f"{args.database.resolve().as_uri()}?mode=rw"
    with closing(sqlite3.connect(database_uri, uri=True)) as database:
        initialize_storage(database)
        initialize_delivery_storage(database)
        if args.command == "run-due":
            try:
                while True:
                    result = run_due_followups(database)
                    if poll_seconds is None:
                        break
                    if any(result.values()):
                        print(json.dumps(result), flush=True)
                    sleep(poll_seconds)
            except KeyboardInterrupt:
                raise SystemExit(0) from None
        else:
            result = record_customer_response(database, args.delivery_id, args.response)
    print(json.dumps(result))
    raise SystemExit(1 if "error" in result else 0)
