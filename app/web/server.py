"""Same-origin, loopback-only browser bridge for the Greenview class demo."""

from contextlib import asynccontextmanager, closing
from pathlib import Path
from datetime import datetime, timezone
import asyncio
import json
import os
import re
import secrets
import sqlite3
import sys
from urllib.parse import urlsplit
from uuid import UUID

import anyio
from mcp import StdioServerParameters
from mcp.client import Client
from starlette.applications import Starlette
from starlette.middleware import Middleware
from starlette.middleware.trustedhost import TrustedHostMiddleware
from starlette.requests import Request
from starlette.responses import FileResponse, JSONResponse, RedirectResponse, Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from app.agent.greenview import GreenviewAgent, GreenviewExtractor, GreenviewPorts
from app.agent.workflow import NoSupportingPassages
from app.backend import approval, delivery, pricing, proposals
from app.presentation.greenview import work_description


PDF_RENDERER = "app.presentation.pdf:render_pdf"
ROOT = Path(__file__).resolve().parents[2]


class Problem(Exception):
    def __init__(self, code, message, status=400, retryable=False):
        self.detail = {"code": code, "message": message, "retryable": retryable}
        self.status = status
        super().__init__(message)


def checked(payload):
    if "error" in payload:
        error = payload["error"]
        code = error["code"]
        status = 503 if code.endswith("unavailable") or code == "render_failed" else 409
        message = error["message"]
        if code == "retrieval_unavailable":
            message += " Check the MiniLM dependencies, model directory and pinned file hashes."
        raise Problem(code, message, status, error.get("retryable", False))
    return payload


async def call(request, name, arguments):
    try:
        result = await request.app.state.client.call_tool(name, arguments, read_timeout_seconds=60)
    except Exception as exc:
        raise Problem("mcp_unavailable", f"The MCP server could not complete {name}.", 503, True) from exc
    if not isinstance(result.structured_content, dict):
        raise Problem("invalid_tool_response", f"{name} returned no structured result.", 502)
    if result.is_error and "error" not in result.structured_content:
        raise Problem("tool_failed", f"{name} returned a tool error without details.", 502)
    return checked(result.structured_content)


async def body(request):
    if request.headers.get("content-type", "").split(";")[0] != "application/json":
        raise Problem("invalid_input", "Use a JSON request.", 415)
    try:
        value = await request.json()
    except (ValueError, UnicodeError):
        raise Problem("invalid_input", "Invalid JSON.")
    if not isinstance(value, dict):
        raise Problem("invalid_input", "Expected a JSON object.")
    return value


def text_field(value, name):
    if not isinstance(value, str) or not 0 < len(value.strip()) <= 2500:
        raise Problem("invalid_input", f"Provide {name} (up to 2500 characters).")
    return value.strip()


def ports_for(request):
    # Synchronous workflow ports run in an AnyIO worker. The client stays on
    # its owning event loop for the whole stdio session.
    return GreenviewPorts(lambda name, args: anyio.from_thread.run(call, request, name, args))


def receipt(proposal, status=200):
    work = [work_description(item) for item in proposal["quote"]["items"]]
    return JSONResponse({"receipt": {"work": work}}, status_code=status)


def staff_only(endpoint):
    async def authorized(request):
        key = request.headers.get("x-review-key", "")
        if not secrets.compare_digest(key.encode(), request.app.state.key.encode()):
            raise Problem("unauthorized_reviewer", "Enter the local staff review key.", 403)
        response = await endpoint(request)
        response.headers["Cache-Control"] = "no-store"
        return response
    return authorized


async def intake(request: Request):
    data = await body(request)
    name = text_field(data.get("name"), "a customer name")
    email = text_field(data.get("email"), "a customer email")
    messages = data.get("messages")
    if not isinstance(messages, list) or not 1 <= len(messages) <= 12:
        raise Problem("invalid_input", "Provide the customer message and up to eleven clarifications.")
    messages = [text_field(message, "a request or clarification") for message in messages]
    # The browser keeps this ID through clarification and a network retry. One
    # local server serializes first saves so a repeated submit reopens its draft.
    try:
        request_id = str(UUID(text_field(data.get("request_id"), "a request ID")))
    except ValueError as exc:
        raise Problem("invalid_input", "The request ID must be a UUID.") from exc
    snapshot = {"schema_version": "0.1", "request_id": request_id, "customer_name": name,
                "customer_email": email, "message": "\n".join(messages)}
    address = data.get("service_address", "")
    if not isinstance(address, str):
        raise Problem("invalid_input", "Enter the service address as text.")
    if address.strip():
        snapshot["service_address"] = text_field(address, "a service address")
    async with request.app.state.intake_lock:
        with closing(sqlite3.connect(request.app.state.database)) as db:
            saved = db.execute("SELECT proposal_id FROM proposal_versions WHERE request_id=? LIMIT 1",
                               (request_id,)).fetchone()
        if saved:
            proposal = await call(request, "get_proposal", {"proposal_id": saved[0]})
            if proposal["customer_request"] != snapshot:
                raise Problem("request_conflict", "Start a new request for changed customer details.", 409)
            return receipt(proposal)
        return await draft(request, snapshot, messages)


def record_intake(database, snapshot, messages, question):
    with closing(sqlite3.connect(database)) as db, db:
        db.execute("BEGIN IMMEDIATE")
        previous = db.execute("SELECT snapshot, messages FROM website_requests WHERE request_id=?",
                              (snapshot["request_id"],)).fetchone()
        if previous:
            old = json.loads(previous[0])
            history = json.loads(previous[1])
            if (messages[:len(history)] != history or
                    any(snapshot.get(key) != old.get(key) for key in ("customer_name", "customer_email", "service_address"))):
                raise Problem("request_conflict", "Start a new request for a different conversation.", 409)
        db.execute("""
            INSERT INTO website_requests (request_id, snapshot, messages, question, created_at) VALUES (?, ?, ?, ?, ?)
            ON CONFLICT(request_id) DO UPDATE SET snapshot=excluded.snapshot, messages=excluded.messages,
                question=excluded.question
        """, (snapshot["request_id"], json.dumps(snapshot), json.dumps(messages), question,
              datetime.now(timezone.utc).isoformat()))


async def draft(request, snapshot, messages):
    ports = ports_for(request)
    agent = GreenviewAgent(ports, request_id=snapshot["request_id"],
                           required_fields=("customer_name", "customer_contact", "service", "quantity", "scope"))
    try:
        agent.intake_update({"customer_name": snapshot["customer_name"], "customer_contact": snapshot["customer_email"]})
        for index, message in enumerate(messages):
            question = agent.handle_customer_message(message, GreenviewExtractor())
            if not question and index != len(messages) - 1:
                raise Problem("invalid_input", "A completed intake cannot accept another clarification.")
        record_intake(request.app.state.database, snapshot, messages, question)
        if question:
            return JSONResponse({"question": question})
        evidence_query = agent.intake.service.replace("_", " ") + " " + messages[-1]
        scope = await anyio.to_thread.run_sync(lambda: agent.prepare_draft(evidence_query=evidence_query))
    except NoSupportingPassages as exc:
        raise Problem("no_supporting_passages", str(exc), 422) from exc
    except ValueError as exc:
        raise Problem("invalid_intake", str(exc)) from exc
    i = agent.intake
    saved = await call(request, "save_proposal", {
        "request_id": agent.request_id, "quote_id": agent.pricing.quote_id,
        "title": i.service.replace("_", " ").capitalize(), "scope": scope, "exclusions": [],
        "citations": ports.chunks, "customer_request": snapshot,
    })
    proposal = await call(request, "get_proposal", {"proposal_id": saved["proposal_id"], "version": saved["version"]})
    return receipt(proposal, status=201)


async def list_proposals(request):
    with closing(sqlite3.connect(request.app.state.database)) as db:
        db.row_factory = sqlite3.Row
        db.execute("BEGIN")  # Keep the inbox and outbox on the same SQLite snapshot.
        rows = db.execute("""
            WITH latest AS (
                SELECT p.*, ROW_NUMBER() OVER (PARTITION BY request_id ORDER BY created_at DESC, version DESC) AS n
                FROM proposal_versions p
            ), inbox AS (
                SELECT request_id, snapshot, messages, question, created_at FROM website_requests
                UNION ALL
                SELECT r.request_id, r.snapshot, NULL, NULL, MIN(p.created_at)
                FROM customer_requests r JOIN proposal_versions p USING(request_id)
                WHERE NOT EXISTS (SELECT 1 FROM website_requests w WHERE w.request_id=r.request_id)
                GROUP BY r.request_id
            )
            SELECT i.*, p.proposal_id, p.status, q.snapshot AS quote
            FROM inbox i LEFT JOIN latest p ON p.request_id=i.request_id AND p.n=1
            LEFT JOIN quote_snapshots q ON q.quote_id=p.quote_id
            ORDER BY i.created_at DESC, i.request_id
        """)
        summaries = []
        for row in rows:
            customer = json.loads(row["snapshot"])
            quote = json.loads(row["quote"]) if row["quote"] else None
            messages = json.loads(row["messages"]) if row["messages"] else [customer["message"]]
            summaries.append({"proposal_id": row["proposal_id"], "request_id": row["request_id"],
                              "status": row["status"] or ("awaiting_clarification" if row["question"] else "pending_draft"),
                              "customer_name": customer["customer_name"], "messages": messages,
                              "question": row["question"], "work": [work_description(i) for i in quote["items"]] if quote else [],
                              "total_cents": quote["total_cents"] if quote else None, "currency": "USD"})
        outbox = [dict(row) for row in db.execute("""
            SELECT o.message_id, o.proposal_id, o.version, o.kind, o.recipient, o.created_at,
                   o.attachment_type, p.title, json_extract(r.snapshot, '$.customer_name') AS customer_name
            FROM email_outbox o
            JOIN proposal_versions p ON p.proposal_id = o.proposal_id AND p.version = o.version
            JOIN customer_requests r ON r.request_id = p.request_id
            ORDER BY o.created_at DESC, o.rowid DESC
        """)]
    return JSONResponse({"requests": summaries, "outbox": outbox})


async def staged_pdf(request):
    version = request.path_params["version"]
    if not 0 < version < 2**63:
        raise Problem("pdf_not_found", "No PDF staged for this version.", 404)
    with closing(sqlite3.connect(request.app.state.database)) as db:
        row = db.execute("""SELECT attachment FROM email_outbox
                            WHERE proposal_id = ? AND version = ? AND kind = 'proposal'
                              AND attachment_type = 'application/pdf'""",
                         (request.path_params["proposal_id"], version)).fetchone()
    if not row:
        raise Problem("pdf_not_found", "No PDF staged for this version.", 404)
    return Response(row[0], media_type="application/pdf",
                    headers={"Content-Disposition": 'inline; filename="proposal.pdf"'})


async def get_proposal(request):
    return JSONResponse(await call(request, "get_proposal", {"proposal_id": request.path_params["proposal_id"]}))


async def integrations(request):
    """Probe the live dependencies without creating requests, quotes, reviews or outbox entries."""
    try:
        names = {tool.name for tool in (await request.app.state.client.list_tools()).tools}
    except Exception:
        names = set()
    try:
        result = await call(request, "search_knowledge", {"query": "lawn mowing and edging", "limit": 3})
        knowledge = any(item["chunk_id"] == "SG-02" for item in result["chunks"])
    except (Problem, KeyError, TypeError):
        knowledge = False

    def writable(*tables):
        try:
            with closing(sqlite3.connect(request.app.state.database)) as db:
                for table, column in tables:
                    # Execute the write path on zero rows and close without committing.
                    db.execute(f"UPDATE {table} SET {column}={column} WHERE 0")
            return True
        except sqlite3.Error:
            return False

    try:
        with closing(sqlite3.connect(request.app.state.database)) as db:
            rates = pricing.active_catalog(db)["rates"]
            quote = pricing.calculate_quote(db, [dict(service_id=r["service_id"], unit=r["unit"], quantity="1")
                                                 for r in rates])
            catalog_ok = len(rates) == 3 and "items" in quote and "calculate_quote" in names
    except (sqlite3.Error, ValueError, ArithmeticError):
        catalog_ok = False

    outbox_ok = "send_proposal" in names and writable(("email_outbox", "attachment"))
    if outbox_ok:
        probe = {"proposal_id": "health-check", "version": 1, "title": "Renderer check", "scope": "",
                 "customer_request": {"customer_name": "", "customer_email": ""}, "citations": [],
                 "exclusions": [], "quote": {"items": [], "total_cents": 0}}
        try:
            artifact = await anyio.to_thread.run_sync(delivery._render_attachment, probe, PDF_RENDERER)
            outbox_ok = artifact[2] == "application/pdf"
        except Exception:
            outbox_ok = False
    workflow = ({"get_proposal", "save_proposal"} <= names and catalog_ok and knowledge
                and writable(("proposal_versions", "scope"), ("proposal_reviews", "decision")))
    checks = [("Website requests", writable(("website_requests", "messages"))), ("Company knowledge", knowledge),
              ("Pricing catalog", catalog_ok), ("Proposal workflow", workflow), ("Local PDF outbox", outbox_ok)]
    rows = [{"name": label, "status": "Connected" if ok else "Unavailable"} for label, ok in checks]
    rows.extend({"name": label, "status": "Coming soon"} for label in
                ("External email intake", "External email delivery", "Three-day follow-ups"))
    return JSONResponse({"integrations": rows})


async def catalog(request):
    data = await body(request) if request.method == "POST" else None
    with closing(sqlite3.connect(request.app.state.database)) as db:
        if data is None:
            return JSONResponse(pricing.active_catalog(db))
        if set(data) != {"service_id", "unit_rate", "version"} or not isinstance(data["service_id"], str):
            raise Problem("invalid_input", "Provide the service, new rate and catalog version.")
        return JSONResponse(checked(pricing.change_catalog_rate(db, data["service_id"], data["unit_rate"], data["version"])))


async def change_proposal(request):
    data = await body(request)
    pid, action = request.path_params["proposal_id"], request.path_params["action"]
    version = data.get("version")
    if type(version) is not int or not 1 <= version < 2**63:
        raise Problem("invalid_input", "Provide the proposal version you reviewed.")
    target = {"proposal_id": pid, "version": version}
    if action not in ("approve", "edit", "send", "preview-adjustment", "adjust"):
        raise Problem("unknown_action", "Unknown proposal action.", 404)
    if action == "approve":
        with closing(sqlite3.connect(request.app.state.database)) as db:
            checked(approval.approve_proposal(db, pid, version, "approve", reviewer=request.app.state.reviewer))
    elif action in ("preview-adjustment", "adjust"):
        with closing(sqlite3.connect(request.app.state.database)) as db:
            current = checked(proposals.get_proposal(db, {"proposal_id": pid}))
            if current["version"] != version:
                raise Problem("version_conflict", "Reload the current proposal before editing.", 409)
            if current["status"] == "sent":
                raise Problem("already_staged", "Create a new draft version before adjusting a staged proposal.", 409)
            quote = checked(pricing.adjusted_quote(current["quote"], data.get("index"), data.get("unit_rate"), data.get("reason")))
            if action == "preview-adjustment":
                return JSONResponse({"quote": quote})
            fields = {key: current[key] for key in ("request_id", "title", "scope", "exclusions", "citations")}
            checked(proposals.save_proposal(db, dict(fields, proposal_id=pid, expected_version=version,
                                                     quote_id=quote["quote_id"]), adjusted_quote=quote))
    elif action == "edit":
        title = text_field(data.get("title"), "the revised title")
        current = await call(request, "get_proposal", target)
        fields = {key: current[key] for key in ("request_id", "quote_id", "scope", "exclusions", "citations")}
        if "scope" in data:
            fields["scope"] = text_field(data["scope"], "a work description")
        await call(request, "save_proposal", dict(fields, proposal_id=pid, expected_version=version, title=title))
    else:
        # A retry may reuse the current version's receipt. An old browser tab
        # must never present a prior version's receipt as the current delivery.
        latest = await call(request, "get_proposal", {"proposal_id": pid})
        if latest["version"] != version:
            raise Problem("version_conflict", "Reload and review the current proposal version.", 409)
        result = await anyio.to_thread.run_sync(ports_for(request).deliver_version, pid, version)
        return JSONResponse({"delivery": result, "proposal": await call(request, "get_proposal", target)})
    return JSONResponse({"proposal": await call(request, "get_proposal", {"proposal_id": pid})})


def public_form_origin(value):
    """Accept the externally served root origin, never a staff path or a host wildcard."""
    if not value:
        return None
    parts = urlsplit(value)
    host = parts.hostname or ""
    if (parts.scheme not in ("http", "https") or not re.fullmatch(r"[a-z0-9.-]+", host)
            or parts.username is not None or parts.password is not None or parts.path not in ("", "/")
            or parts.query or parts.fragment or any(ch.isspace() for ch in value)
            or (parts.scheme == "http" and host not in ("localhost", "127.0.0.1"))):
        raise ValueError("QUOTEAI_PUBLIC_BASE_URL must be an HTTPS origin, or a local HTTP preview origin.")
    port = parts.port
    return f"{parts.scheme}://{host}" + (f":{port}" if port is not None else "")


def create_app(database, review_key, reviewer_id):
    database = Path(database).resolve()
    origin = public_form_origin(os.environ.get("QUOTEAI_PUBLIC_BASE_URL"))
    hosts = ["localhost", "127.0.0.1"]
    if origin:
        hosts.append(urlsplit(origin).hostname)
    if not review_key or not reviewer_id.strip():
        raise ValueError("A staff review key and reviewer identity are required.")

    @asynccontextmanager
    async def lifespan(app):
        database.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(database)) as db:
            db.execute("""CREATE TABLE IF NOT EXISTS website_requests (
                request_id TEXT PRIMARY KEY, snapshot TEXT NOT NULL, messages TEXT NOT NULL,
                question TEXT, created_at TEXT NOT NULL
            )""")
            pricing.initialize_catalog(db)
            proposals.initialize_storage(db)
            delivery.initialize_delivery_storage(db)
        args = ["-B", "-m", "app.backend.mcp_server", "--database", str(database),
                "--retriever", "app.knowledge.semantic:retrieve", "--pdf-renderer", PDF_RENDERER]
        env = {k: os.environ[k] for k in ("QUOTEAI_MODEL_DIR",) if k in os.environ}
        async with Client(StdioServerParameters(command=sys.executable, args=args, cwd=ROOT, env=env)) as client:
            app.state.client = client
            app.state.intake_lock = asyncio.Lock()
            yield

    async def problem_handler(request, exc):
        return JSONResponse({"error": exc.detail}, status_code=exc.status, headers={"Cache-Control": "no-store"})

    async def sharing(request):
        url = origin + "/" if origin else str(request.url.replace(path="/", query=""))
        return JSONResponse({"url": url})

    async def workspace_page(request):
        if request.url.path == "/" and "demo" in request.query_params:
            return RedirectResponse("/staff", status_code=307)
        headers = {}
        if request.url.path.rstrip("/") == "/staff":
            headers = {"Content-Security-Policy": "frame-ancestors 'none'", "X-Frame-Options": "DENY"}
        return FileResponse(ROOT / "frontend/dist/index.html", headers=headers)

    app = Starlette(lifespan=lifespan, exception_handlers={Problem: problem_handler},
                    middleware=[Middleware(TrustedHostMiddleware, allowed_hosts=hosts)],
                    routes=[
                        Route("/api/intake", intake, methods=["POST"]),
                        Route("/api/proposals", staff_only(list_proposals)),
                        Route("/api/proposals/{proposal_id}", staff_only(get_proposal)),
                        Route("/api/proposals/{proposal_id}/versions/{version:int}/pdf", staff_only(staged_pdf)),
                        Route("/api/proposals/{proposal_id}/{action}", staff_only(change_proposal), methods=["POST"]),
                        Route("/api/pricing", staff_only(catalog), methods=["GET", "POST"]),
                        Route("/api/integrations", staff_only(integrations)),
                        Route("/api/quote-form", staff_only(sharing)),
                        Route("/", workspace_page),
                        Route("/staff", workspace_page),
                        Route("/staff/", workspace_page),
                        Mount("/", app=StaticFiles(directory=ROOT / "frontend/dist", html=True, check_dir=False)),
                    ])
    app.state.database = database
    app.state.key = review_key
    app.state.reviewer = approval.TrustedReviewer(reviewer_id)
    return app
