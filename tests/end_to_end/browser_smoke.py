"""Run the built React app in Chromium against a temporary SQLite outbox."""

from contextlib import closing
import os
from pathlib import Path
import secrets
import socket
import sqlite3
import subprocess
import sys
import tempfile
import time
from urllib.error import URLError
from urllib.request import urlopen

from playwright.sync_api import expect, sync_playwright


def mowing_clarification(page, db):
    small_yard = [
        "How much do you guys charge people for a regular lawn mowing service? My yard is really small.",
        "Okay, but it is really small.",
        "Okay it's 400 square feet.",
    ]
    property_area = [
        "I need landscaping for a 2,500 sq. ft. property.",
        "Lawn mowing",
        "okay, 2,500 sq. ft. property.",
    ]
    cases = [
        (small_yard, "400", "$16.00"),
        (property_area + ["yes, all of it"], "2500", "$100.00"),
        (property_area + ["only 400 square feet is grass"], "400", "$16.00"),
    ]
    outcomes = []
    request_ids = set()
    with closing(sqlite3.connect(db)) as connection:
        def snapshots():
            return connection.execute("SELECT COUNT(*) FROM quote_snapshots").fetchone()[0]

        for messages, quantity, total in cases:
            if outcomes:
                page.get_by_role("link", name="New request").click()
            page.get_by_label("Customer name").fill("Emily Carter")
            page.get_by_label("Customer email").fill("emily@example.com")
            before = snapshots()
            questions, counts = [], []
            for index, message in enumerate(messages):
                page.get_by_label("Clarification" if index else "Requested work").fill(message)
                with page.expect_response(lambda r: r.url.endswith("/api/intake"), timeout=60000) as response:
                    page.get_by_role("button", name="Submit clarification" if index else "Request proposal").click()
                payload = response.value.request.post_data_json
                assert payload["messages"] == messages[:index + 1]
                if index == 0:
                    request_id = payload["request_id"]
                    assert request_id not in request_ids
                    request_ids.add(request_id)
                assert payload["request_id"] == request_id
                assert response.value.ok, response.value.text()
                result = response.value.json()
                counts.append(snapshots() - before)
                if "proposal" in result:
                    expect(page.locator(".total-row strong")).to_have_text(total)
                    expect(page.get_by_role("cell", name=f"{quantity} sq_ft", exact=True)).to_be_visible()
                    expect(page.get_by_text(f"Mow {quantity} square feet of lawn per visit.", exact=True)).to_be_visible()
                    expect(page.get_by_text("SG-02 ·", exact=False).first).to_be_visible()
                    break
                question = result["question"]
                expect(page.get_by_role("status")).to_contain_text(question)
                questions.append(question)
            print(f"Chromium {messages[-1]!r}: {questions=}, {counts=}, draft={result.get('proposal', {}).get('quote')}", flush=True)
            outcomes.append((questions, counts))

    # Check after exercising all three independent conversations so a loop in one
    # conversation does not conceal the behavior of the other continuation.
    for (questions, counts), (messages, _, _) in zip(outcomes, cases):
        assert counts == [0] * (len(messages) - 1) + [1], (messages, questions, counts)
        if messages == small_yard:
            assert all("mowable lawn" in question for question in questions)
        else:
            assert "Which service" in questions[0]
            assert all(word in questions[2].lower() for word in ("2,500", "all", "mowable"))


def main():
    root = Path(__file__).resolve().parents[2]
    with tempfile.TemporaryDirectory() as temp, closing(socket.socket()) as sock:
        sock.bind(("127.0.0.1", 0))
        port = sock.getsockname()[1]
        sock.close()
        url = f"http://127.0.0.1:{port}"
        db = Path(temp) / "journey.sqlite3"
        key = secrets.token_urlsafe()
        server = subprocess.Popen([sys.executable, "-B", "-m", "app.web", "--port", str(port),
                                   "--database", str(db)], cwd=root, env={**os.environ, "QUOTEAI_REVIEW_KEY": key})
        try:
            for _ in range(100):
                if server.poll() is not None:
                    raise RuntimeError("The local API exited during startup")
                try:
                    with urlopen(url, timeout=2):
                        break
                except URLError:
                    time.sleep(0.2)
            else:
                raise RuntimeError("The local API did not become ready")
            with sync_playwright() as engine:
                browser = engine.chromium.launch()
                page = browser.new_page()
                page.goto(url)
                mowing_clarification(page, db)
                page.get_by_role("link", name="New request").click()
                page.get_by_label("Customer name").fill("Emily Carter")
                page.get_by_label("Customer email").fill("emily@example.com")
                page.get_by_label("Requested work").fill("How much for two garden visits, and can you come Friday?")
                page.get_by_role("button", name="Request proposal").click()
                expect(page.locator(".total-row strong")).to_have_text("$50.00", timeout=60000)
                expect(page.get_by_text("SG-04 ·", exact=False).first).to_be_visible()
                expect(page.get_by_text("VQ-02 ·", exact=False).first).to_be_visible()
                expect(page.get_by_text("Friday (pending staff confirmation)", exact=False)).to_be_visible()
                page.get_by_label("Local staff review key").fill(key)
                send = page.get_by_role("button", name="Stage PDF in local outbox")
                expect(send).to_be_disabled()
                page.get_by_role("button", name="Approve version 1").click()
                send.click()
                expect(page.get_by_text("PDF staged in the local outbox")).to_be_visible()
                page.get_by_role("button", name="Check delivery receipt").click()
                expect(page.get_by_role("button", name="Check delivery receipt")).to_be_enabled()
                browser.close()
            with closing(sqlite3.connect(db)) as connection:
                rows = connection.execute("SELECT attachment_type, attachment FROM email_outbox").fetchall()
            assert len(rows) == 1 and rows[0][0] == "application/pdf" and rows[0][1].startswith(b"%PDF-")
            print("Chromium journey passed: $50, SG-04 and VQ-02, approved v1, one local PDF after retry.")
        finally:
            server.terminate()
            server.wait(timeout=15)


if __name__ == "__main__":
    main()
