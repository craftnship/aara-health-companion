#!/usr/bin/env python3
"""Aara browser regression tests (headless Chromium via Playwright).

    python e2e/browser_tests.py --base-url http://localhost:3100 --evidence e2e/evidence

Suites:
  sprint1  - the 12 Sprint 1 Ask Aara checks (conversation UI, follow-ups, clarification, confirmation, restore, reset)
  journey  - Sprint 2 end-to-end prescription journey (14 steps, sample PDF -> review -> confirm -> chat -> summary -> reload)

Each suite starts in a fresh browser context, i.e. a clean synthetic session on the hosted demo (new session cookie).
Deterministic: synthetic data only, no external AI (the app runs with no API key). Microphone input and spoken
replies cannot be tested headless; they remain a manual release check.
Evidence: screenshots plus results.json in the --evidence folder. Exit code 1 if any check fails.
"""
from __future__ import annotations

import argparse
import json
import re
import sys
import time
from pathlib import Path

from playwright.sync_api import expect, sync_playwright

TIMEOUT = 15_000


class Run:
    def __init__(self, evidence: Path):
        self.evidence, self.results, self.page = evidence, [], None

    def check(self, suite, name, fn):
        started = time.time()
        try:
            fn()
            self.results.append({"suite": suite, "check": name, "status": "PASS", "seconds": round(time.time() - started, 2)})
        except Exception as exc:  # noqa: BLE001 - report every failure and keep going
            if self.page is not None:
                try:
                    self.page.screenshot(path=str(self.evidence / f"FAIL-{suite}-{len(self.results):02d}.png"), full_page=True)
                except Exception:  # noqa: BLE001
                    pass
            self.results.append({"suite": suite, "check": name, "status": "FAIL", "error": str(exc).splitlines()[0][:300]})


class Chat:
    """Helpers for the Ask Aara panel on the Today screen."""

    def __init__(self, page):
        self.page, self.panel = page, page.locator(".askChat")
        self.box = page.get_by_role("textbox", name=re.compile("type your question", re.I)).first

    def replies(self):
        return self.panel.locator(".bubble.aara:not(.thinking)")

    def send(self, text):
        n = self.replies().count()
        self.box.fill(text)
        self.box.press("Enter")
        expect(self.replies()).to_have_count(n + 1, timeout=TIMEOUT)
        return self.replies().nth(n)          # pinned by index: later replies never shift this locator


def english(page):
    # Wait until the patient's saved language preference has loaded (it is applied once), then switch to English.
    expect(page.locator(".med.card").first).to_be_visible(timeout=TIMEOUT)
    radio = page.get_by_role("radio", name="English")
    radio.click()
    expect(radio).to_have_attribute("aria-checked", "true")


def sprint1(run: Run, browser, base: str):
    suite = "sprint1"
    ctx = browser.new_context(locale="en-IN")
    ctx.set_default_timeout(TIMEOUT)
    page = ctx.new_page()
    console_errors, chat_calls = [], []
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("request", lambda r: chat_calls.append(r.post_data) if r.url.endswith("/api/chat") and r.method == "POST" else None)
    page.goto(base + "/")
    english(page)
    chat = Chat(page)

    run.check(suite, "app loads with Ask Aara panel and empty-state prompt", lambda: expect(page.locator(".chatEmpty")).to_be_visible())

    def med():
        last = chat.send("When should I take Metformin?")
        expect(chat.panel.locator(".bubble.patient").last).to_contain_text("When should I take Metformin?")
        expect(last).to_contain_text("Metformin")
        expect(last.locator(".refCard.med")).to_be_visible()
    run.check(suite, "medicine question answered with a medication reference card", med)

    def follow():
        expect(chat.send("When was that changed?")).to_contain_text("Metformin")
        assert json.loads(chat_calls[-1]).get("conversation_id"), "follow-up must reuse the conversation id"
    run.check(suite, "follow-up 'When was that changed?' resolved to Metformin in same conversation", follow)

    def clarify():
        chat.send("Which medicines am I taking today?")
        last = chat.send("When was it changed?")
        expect(last).to_contain_text("Which medicine do you mean")
        expect(last).to_contain_text("Choose one:")
        n = chat.replies().count()
        last.get_by_role("button", name="Amlodipine").click()
        expect(chat.replies()).to_have_count(n + 1, timeout=TIMEOUT)
        expect(chat.replies().nth(n)).to_contain_text("Amlodipine")
    run.check(suite, "clarification asks which medicine; choosing a chip answers for that medicine", clarify)

    def confirm():
        last = chat.send("What are the side effects of Atorvastatin?")
        expect(last.get_by_role("button", name="Yes, save it")).to_be_visible()
        expect(last.get_by_role("button", name="Not now")).to_be_visible()
        n = chat.replies().count()
        last.get_by_role("button", name="Yes, save it").click()
        expect(chat.replies()).to_have_count(n + 1, timeout=TIMEOUT)
        expect(chat.replies().nth(n).locator(".refCard.saved")).to_be_visible()
        expect(last.get_by_role("button", name="Yes, save it")).to_have_count(0)
        expect(last).to_contain_text("Done")
    run.check(suite, "side-effect question asks for confirmation; confirming saves once and disables buttons", confirm)

    def dismiss():
        last = chat.send("What are the side effects of Amlodipine?")
        last.get_by_role("button", name="Not now").click()
        expect(last.get_by_role("button", name="Not now")).to_have_count(0, timeout=TIMEOUT)
    run.check(suite, "dismissing a confirmation resolves it without saving", dismiss)

    page.screenshot(path=str(run.evidence / "sprint1-before-reload.png"), full_page=True)
    before = chat.panel.locator(".bubble").count()

    def restore():
        page.reload()
        expect(chat.panel.locator(".bubble")).to_have_count(before, timeout=TIMEOUT)
        expect(chat.panel.locator(".bubble.patient").first).to_contain_text("When should I take Metformin?")
        expect(chat.send("When should I take it?")).not_to_contain_text("Which medicine do you mean")
    run.check(suite, f"refresh restores the transcript ({before} bubbles) and context keeps working", restore)

    def reset():
        page.get_by_role("button", name="New conversation").click()
        expect(page.locator(".chatEmpty")).to_be_visible(timeout=TIMEOUT)
        expect(chat.send("When was that changed?")).to_contain_text("Which medicine do you mean")
        page.reload()
        expect(chat.panel.locator(".bubble")).to_have_count(2, timeout=TIMEOUT)
    run.check(suite, "New conversation clears the transcript and server memory (references forgotten)", reset)

    run.check(suite, "warning signs produce the urgent safety card",
              lambda: expect(chat.send("I have chest pain and trouble breathing")).to_have_class(re.compile(r"urgent")))

    def features():
        f = page.request.get(base + "/api/features").json()
        assert f["assistant"]["provider"] == "local" and f["assistant"]["externalAllowedTasks"] == [], f["assistant"]
    run.check(suite, "/api/features: assistant provider local, no external tasks", features)

    def provider():
        r = page.request.post(base + "/api/chat", data={"message": "How do I use this app?", "language": "en-IN"}).json()
        assert r["provider_used"] == "local", r
    run.check(suite, "app-help question answered by the local provider (external AI off)", provider)

    page.screenshot(path=str(run.evidence / "sprint1-final.png"), full_page=True)
    run.check(suite, "no browser console errors", lambda: _no_errors(console_errors))
    ctx.close()


def _no_errors(errors):
    assert not errors, errors


def journey(run: Run, browser, base: str):
    suite = "journey"
    ctx = browser.new_context(locale="en-IN", viewport={"width": 1280, "height": 900})
    ctx.set_default_timeout(TIMEOUT)
    page = ctx.new_page()
    console_errors = []
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    run.page = page
    shot = lambda name: page.screenshot(path=str(run.evidence / f"journey-{name}.png"), full_page=True)
    nav = lambda label: page.get_by_role("navigation", name="Aara").get_by_role("button", name=label).click()

    def start():
        page.goto(base + "/")
        english(page)
        expect(page.locator(".chatEmpty")).to_be_visible()
        assert page.request.get(base + "/api/prescriptions").json()["prescriptions"] == [], "fresh session has no prescriptions"
    run.check(suite, "01 clean synthetic session", start)

    def open_rx():
        nav("Prescriptions")
        expect(page.get_by_role("button", name="Try sample prescription")).to_be_visible()
    run.check(suite, "02 open the prescription workflow", open_rx)

    def process():
        page.get_by_role("button", name="Try sample prescription").click()
        expect(page.get_by_role("heading", name="Synthetic sample prescription (PDF)")).to_be_visible(timeout=TIMEOUT)
        expect(page.get_by_text("Text read · needs your review").first).to_be_visible()
        expect(page.get_by_text("Synthetic sample — not a real prescription")).to_be_visible()
    run.check(suite, "03 process the bundled synthetic PDF", process)

    def fields():
        items = page.locator(".rxItem")
        expect(items).to_have_count(3)
        met = items.filter(has_text="Metformin")
        for text in ("500 mg", "20:30", "After dinner", "1 tablet", "once daily", "30 days", "1. Tab. Metformin 500 mg"):
            expect(met).to_contain_text(text)
        pan = items.filter(has_text="Pantoprazole")
        expect(pan).to_contain_text("timing is printed as not legible")
        expect(pan).to_contain_text("Missing")
        page.locator(".rxText summary").click()
        expect(page.locator(".rxText pre")).to_contain_text("SYNTHETIC DEMO — NOT A REAL PRESCRIPTION")
        shot("03-extracted")
    run.check(suite, "04 actual extracted candidate fields are shown", fields)

    def reject_uncertain():
        page.get_by_role("button", name="Reject: Pantoprazole").click()
        expect(page.locator(".rxItem").filter(has_text="Pantoprazole")).to_have_class(re.compile("decision-rejected"), timeout=TIMEOUT)
    run.check(suite, "05 reject the uncertain Pantoprazole candidate", reject_uncertain)

    def review():
        page.get_by_role("button", name="Accept: Metformin").click()
        expect(page.locator(".rxItem").filter(has_text="Metformin").first).to_have_class(re.compile("decision-accepted"), timeout=TIMEOUT)
        page.get_by_role("button", name="Accept: Amlodipine").click()
        plan = page.locator(".rxPlan")
        expect(plan.locator(".rxClasses")).to_contain_text("Changed timing", timeout=TIMEOUT)
        expect(plan.locator(".rxClasses")).to_contain_text("Unchanged")
        expect(plan).to_contain_text("Atorvastatin")          # not on the document: stays active
        expect(plan.get_by_role("button", name="Review and activate schedule")).to_be_enabled()
        shot("06-plan")
    run.check(suite, "06 review proposed changes (classified; omitted medicine stays)", review)

    def confirm():
        page.get_by_role("button", name="Review and activate schedule").click()
        dialog = page.get_by_role("dialog")
        activate = dialog.get_by_role("button", name="Yes, activate the schedule")
        expect(activate).to_be_disabled()
        dialog.locator("#ack-reviewed").check()
        dialog.locator("#ack-clinician").check()
        activate.click()
        expect(page.get_by_text("Schedule activated.")).to_be_visible(timeout=TIMEOUT)
        expect(page.get_by_text("Changes confirmed and applied")).to_be_visible()
    run.check(suite, "07 confirm recorded instructions with both acknowledgements", confirm)

    def schedule():
        nav("Today")
        card = page.locator(".med.card").filter(has_text="Metformin 500 mg")
        expect(card).to_contain_text("8:30", timeout=TIMEOUT)
        expect(card).to_contain_text("Patient-confirmed")
        shot("08-schedule")
    run.check(suite, "08 medication schedule shows the updated time", schedule)

    chat = Chat(page)

    def ask_updated():
        expect(chat.send("When should I take Metformin?")).to_contain_text("20:30")
    run.check(suite, "09 Ask Aara about the updated medicine", ask_updated)

    def history():
        last = chat.send("When was that changed?")
        expect(last).to_contain_text("Synthetic sample prescription (PDF)")
        expect(last).to_contain_text("13:00 → 20:30")
    run.check(suite, "10 contextual medication-history follow-up", history)

    def side_effects():
        last = chat.send("What are the side effects of Metformin?")
        card = last.locator(".refCard.reference")
        expect(card).to_contain_text("Published medicine information")
        expect(card.get_by_role("link")).to_have_attribute("href", re.compile(r"^https://dailymed\.nlm\.nih\.gov/dailymed/drugInfo\.cfm\?setid="))
        expect(last).to_contain_text("cannot show whether Metformin caused")
        shot("11-reference")
    run.check(suite, "11 source-linked general side-effect information", side_effects)

    def symptom():
        nav("Health Profile")
        page.get_by_role("button", name="Record a symptom").click()
        page.get_by_label("Symptom", exact=True).fill("Headache")
        page.get_by_label("When it started (date)").fill("2026-12-01")
        page.get_by_label("How bad (your view)").select_option("mild")
        page.get_by_role("button", name="Save symptom").click()
        expect(page.get_by_text("Symptom saved.")).to_be_visible(timeout=TIMEOUT)
        expect(page.locator(".timeline")).to_contain_text("Headache")
        expect(page.locator(".timeline")).to_contain_text("Metformin recorded instructions changed")
    run.check(suite, "12 record a symptom (appears on the factual timeline)", symptom)

    def summary():
        page.get_by_role("button", name="Prepare consultation summary").click()
        pre = page.locator(".consultSummary pre")
        for text in ("CONSULTATION SUMMARY", "Metformin 500 mg at 20:30", "Synthetic sample prescription (PDF)", "Headache",
                     "11. Unknown or unverified information", "dailymed.nlm.nih.gov"):
            expect(pre).to_contain_text(text, timeout=TIMEOUT)
        expect(page.get_by_role("button", name="Print or save as PDF")).to_be_visible()
        shot("13-summary")
    run.check(suite, "13 generate the consultation summary", summary)

    def persisted():
        page.reload()
        english(page)
        nav("Health Profile")
        expect(page.locator(".healthMemory")).to_contain_text("Headache", timeout=TIMEOUT)
        expect(page.locator(".healthMemory")).to_contain_text("Synthetic sample prescription (PDF)")
        nav("Today")
        expect(page.locator(".med.card").filter(has_text="Metformin 500 mg")).to_contain_text("8:30")
        expect(page.locator(".askChat .bubble.patient").first).to_contain_text("When should I take Metformin?")
        nav("Prescriptions")
        expect(page.locator(".rxRow").first).to_contain_text("Confirmed by you")
        shot("14-after-reload")
    run.check(suite, "14 reload: records, schedule and conversation persist", persisted)
    run.check(suite, "no browser console errors", lambda: _no_errors(console_errors))
    ctx.close()


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://localhost:3100")
    ap.add_argument("--evidence", default=str(Path(__file__).resolve().parent / "evidence"))
    ap.add_argument("--suite", choices=("all", "sprint1", "journey"), default="all")
    args = ap.parse_args()
    evidence = Path(args.evidence)
    evidence.mkdir(parents=True, exist_ok=True)
    run = Run(evidence)
    with sync_playwright() as p:
        browser = p.chromium.launch()
        if args.suite in ("all", "sprint1"):
            sprint1(run, browser, args.base_url)
        if args.suite in ("all", "journey"):
            journey(run, browser, args.base_url)
        browser.close()
    for r in run.results:
        print(f"{r['status']}  [{r['suite']}] {r['check']}" + (f"\n      {r['error']}" if r.get("error") else ""))
    passed = sum(r["status"] == "PASS" for r in run.results)
    print(f"{passed}/{len(run.results)} browser checks passed")
    (evidence / "results.json").write_text(json.dumps({"baseUrl": args.base_url, "passed": passed, "total": len(run.results),
                                                       "results": run.results}, indent=2))
    sys.exit(0 if passed == len(run.results) else 1)


if __name__ == "__main__":
    main()
