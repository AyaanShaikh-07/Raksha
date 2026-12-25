import json
import os
from pathlib import Path
import pytest
from playwright.sync_api import sync_playwright

BASE_URL = os.getenv("RAKSHA_E2E_URL", "http://127.0.0.1:8010")
REPORTS_DIR = Path(__file__).resolve().parents[2] / "reports" / "e2e"
REPORTS_DIR.mkdir(parents=True, exist_ok=True)


def _save_report(name: str, transcript: list, console_errors: list):
    (REPORTS_DIR / f"{name}_transcript.json").write_text(
        json.dumps(transcript, indent=2, ensure_ascii=False), encoding="utf-8"
    )
    (REPORTS_DIR / f"{name}_console.json").write_text(
        json.dumps(console_errors, indent=2, ensure_ascii=False), encoding="utf-8"
    )


def test_hindi_transcript_and_allow_location_e2e():
    console_errors = []
    transcript = []
    location_requests = []
    turn_requests = []

    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            geolocation={"latitude": 17.3616, "longitude": 78.4747, "accuracy": 15.0},
            permissions=["geolocation"],
        )
        page = context.new_page()
        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)
        page.on("request", lambda req: (
            location_requests.append(req.url) if "/location" in req.url else None,
            turn_requests.append(req.url) if "/turn" in req.url else None,
        ))

        page.goto(f"{BASE_URL}/raksha/", wait_until="networkidle")
        footer_text = page.locator("#buildStampFooter").inner_text()
        assert "2.1.0" in footer_text
        page.locator("#chatLauncher").click()
        page.locator("#say").wait_for(state="visible", timeout=10000)

        # Uncheck demoLoc so real (mocked) browser geolocation is used
        if page.locator("#demoLoc").is_checked():
            page.locator("#demoLoc").uncheck()

        def send_msg(text: str):
            page.locator("#say").fill(text)
            page.locator("#say").press("Enter")
            page.wait_for_timeout(1500)
            bots = page.locator("#transcript .msg.bot:not(.loc-consent-wrap)").all_inner_texts()
            reply = bots[-1] if bots else ""
            transcript.append({"user": text, "bot": reply})
            return reply

        r1 = send_msg("Mere ghar me koi hai. Mujhe darr lag raha hai")
        assert "police" in r1.lower() or "surakshit" in r1.lower()

        r2 = send_msg("haan")
        assert "location" in r2.lower()
        assert page.locator(".loc-consent-wrap button:has-text('ALLOW LOCATION')").is_visible()
        assert page.locator(".loc-consent-wrap button:has-text('ENTER LOCATION MANUALLY')").is_visible()

        r3 = send_msg("haan")
        assert "allow location" in r3.lower() or "address" in r3.lower()
        assert page.locator(".loc-consent-wrap button:has-text('ALLOW LOCATION')").is_visible()

        # Click ALLOW LOCATION -> must call /location, NOT /turn
        turns_before = len(turn_requests)
        locs_before = len(location_requests)
        page.locator(".loc-consent-wrap button:has-text('ALLOW LOCATION')").click()
        page.wait_for_timeout(2000)

        assert len(location_requests) > locs_before, "ALLOW LOCATION must call /location endpoint"
        assert len(turn_requests) == turns_before, "ALLOW LOCATION must NOT call /turn endpoint"

        bots_after = page.locator("#transcript .msg.bot:not(.loc-consent-wrap)").all_inner_texts()
        transcript.append({"action": "CLICK_ALLOW_LOCATION", "bot": bots_after[-1] if bots_after else ""})

        _save_report("hindi_allow_location", transcript, console_errors)
        assert len(console_errors) == 0, f"Console errors: {console_errors}"
        browser.close()


def test_kanglish_and_english_e2e():
    console_errors = []
    transcript = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context()
        page = context.new_page()
        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)

        page.goto(f"{BASE_URL}/raksha/", wait_until="networkidle")
        page.locator("#chatLauncher").click()
        page.locator("#say").wait_for(state="visible", timeout=10000)
        if page.locator("#demoLoc").is_checked():
            page.locator("#demoLoc").uncheck()

        def send_msg(text: str):
            page.locator("#say").fill(text)
            page.locator("#say").press("Enter")
            page.wait_for_timeout(1500)
            bots = page.locator("#transcript .msg.bot:not(.loc-consent-wrap)").all_inner_texts()
            reply = bots[-1] if bots else ""
            transcript.append({"user": text, "bot": reply})
            return reply

        r1 = send_msg("Nanna manege yaaro bandiddare, bhaya aagtide")
        assert "police" in r1.lower() or "surakshita" in r1.lower()
        r2 = send_msg("Houdu")
        assert page.locator(".loc-consent-wrap button:has-text('ALLOW LOCATION')").is_visible()
        r3 = send_msg("Electronic City, Bengaluru")
        assert "electronic city" in r3.lower()

        _save_report("kanglish_manual", transcript, console_errors)
        assert len(console_errors) == 0
        browser.close()


def test_broken_arm_typed_yes_and_driving_followed_e2e():
    console_errors = []
    transcript = []
    with sync_playwright() as p:
        browser = p.chromium.launch(headless=True)
        context = browser.new_context(
            geolocation={"latitude": 12.9716, "longitude": 77.5946, "accuracy": 12.0},
            permissions=["geolocation"],
        )
        page = context.new_page()
        page.on("console", lambda msg: console_errors.append(msg.text) if msg.type == "error" else None)

        page.goto(f"{BASE_URL}/raksha/", wait_until="networkidle")
        page.locator("#chatLauncher").click()
        page.locator("#say").wait_for(state="visible", timeout=10000)
        if page.locator("#demoLoc").is_checked():
            page.locator("#demoLoc").uncheck()

        def send_msg(text: str):
            page.locator("#say").fill(text)
            page.locator("#say").press("Enter")
            page.wait_for_timeout(1500)
            bots = page.locator("#transcript .msg.bot:not(.loc-consent-wrap)").all_inner_texts()
            reply = bots[-1] if bots else ""
            transcript.append({"user": text, "bot": reply})
            return reply

        send_msg("I had an accident and broke my arm")
        send_msg("Yes")
        send_msg("Yes")
        r_yes1 = send_msg("Yes")
        assert any(k in r_yes1.lower() for k in ("allow location", "address", "your location appears to be", "is this correct"))
        if page.locator(".loc-consent-wrap button:has-text('ALLOW LOCATION')").is_visible():
            page.locator(".loc-consent-wrap button:has-text('ALLOW LOCATION')").click()
            page.wait_for_timeout(2000)
        if "is this correct" in (page.locator("#transcript .msg.bot:not(.loc-consent-wrap)").all_inner_texts()[-1]).lower():
            send_msg("Yes")

        # Support mode after handoff
        r_status = send_msg("Where is the ambulance?")
        assert "112" in r_status.lower() or "recorded" in r_status.lower() or "acknowledged" in r_status.lower()

        _save_report("broken_arm_typed_yes", transcript, console_errors)
        assert len(console_errors) == 0
        browser.close()


def test_static_invariants():
    root = Path(__file__).resolve().parents[2]
    index_html = (root / "index.html").read_text(encoding="utf-8")
    assert "asksLocConsentText" not in index_html, "Phrase matching for consent buttons must be removed"
    assert "/api/debug/version" in index_html
