"""Proposal review operations for a trusted backend interface."""

from dataclasses import dataclass
from datetime import datetime, timezone
import sqlite3

from app.backend.proposals import error


@dataclass(frozen=True)
class TrustedReviewer:
    """Identity supplied by server-side code after authentication and authorization."""

    reviewer_id: str


def _valid_target(proposal_id: str, version: int) -> bool:
    return (
        isinstance(proposal_id, str) and bool(proposal_id.strip())
        and type(version) is int and 1 <= version <= 2**63 - 1
    )


def approve_proposal(
    connection: sqlite3.Connection,
    proposal_id: str,
    version: int,
    decision: str,
    *,
    reviewer: TrustedReviewer | None = None,
    comments: str | None = None,
) -> dict:
    """Record one human review decision for the current proposal version."""
    if (
        not isinstance(reviewer, TrustedReviewer)
        or not isinstance(reviewer.reviewer_id, str)
        or not reviewer.reviewer_id.strip()
    ):
        return error("unauthorized_reviewer", "An authorized reviewer is required.")
    if not _valid_target(proposal_id, version):
        return error("invalid_arguments", "Provide a proposal ID and a positive integer version.")
    if decision not in ("approve", "request_revision"):
        return error("invalid_arguments", "Choose approve or request_revision.")
    if comments is not None and not isinstance(comments, str):
        return error("invalid_arguments", "Review comments must be text.")

    # Take the same write lock as save_proposal before checking the current version.
    with connection:
        connection.execute("BEGIN IMMEDIATE")
        latest = connection.execute("""
            SELECT version, status FROM proposal_versions
            WHERE proposal_id = ? ORDER BY version DESC LIMIT 1
        """, (proposal_id,)).fetchone()
        if latest is None or version > latest[0]:
            return error("proposal_not_found", "The proposal or requested version was not found.")
        if version != latest[0]:
            return error("version_conflict", "Review the current proposal version.")

        review = connection.execute("""
            SELECT decision, reviewer_id, comments, reviewed_at FROM proposal_reviews
            WHERE proposal_id = ? AND version = ?
        """, (proposal_id, version)).fetchone()
        if review is not None:
            if tuple(review[:3]) != (decision, reviewer.reviewer_id, comments):
                return error("review_conflict", "This version already has a review decision.")
            reviewed_at = review[3]
            status = latest[1]
        else:
            if latest[1] not in ("drafting", "awaiting_approval"):
                return error("invalid_proposal_status", "This version is unavailable for review.")
            reviewed_at = datetime.now(timezone.utc).isoformat()
            status = "approved" if decision == "approve" else "drafting"
            connection.execute("""
                INSERT INTO proposal_reviews
                    (proposal_id, version, decision, reviewer_id, reviewed_at, comments)
                VALUES (?, ?, ?, ?, ?, ?)
            """, (proposal_id, version, decision, reviewer.reviewer_id, reviewed_at, comments))
            connection.execute("""
                UPDATE proposal_versions SET status = ?
                WHERE proposal_id = ? AND version = ?
            """, (status, proposal_id, version))

    return {
        "proposal_id": proposal_id, "version": version, "status": status,
        "decision": decision, "reviewer_id": reviewer.reviewer_id,
        "reviewed_at": reviewed_at, "comments": comments,
    }


def is_delivery_eligible(connection: sqlite3.Connection, proposal_id: str, version: int) -> bool:
    """Check that the exact current version has a persisted human approval."""
    if not _valid_target(proposal_id, version):
        return False
    latest = connection.execute("""
        SELECT p.version, p.status, r.decision
        FROM proposal_versions AS p
        LEFT JOIN proposal_reviews AS r USING (proposal_id, version)
        WHERE p.proposal_id = ?
        ORDER BY p.version DESC LIMIT 1
    """, (proposal_id,)).fetchone()
    return latest is not None and tuple(latest) == (version, "approved", "approve")
