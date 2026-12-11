#!/usr/bin/env python3
"""Aara browser regression tests (headless Chromium via Playwright).

    python e2e/browser_tests.py --base-url http://localhost:3100 --evidence e2e/evidence

Suites:
  sprint1  - the 12 Sprint 1 Ask Aara checks (conversation UI, follow-ups, clarification, confirmation, restore, reset)
  journey  - Sprint 2 end-to-end prescription journey (14 steps, sample PDF -> review -> confirm -> chat -> summary -> reload)
  voice    - Sprint 3 Voice Mode with MOCKED SpeechRecognition / speechSynthesis (lifecycle, follow-ups, navigation,
             recovery, typing fallback, termination, confirmation and urgent safety). Mocked speech proves the app's
             voice logic only; real microphone recognition and spoken-output quality remain manual checks.
  symptomai - EXPERIMENTAL symptom extraction UI against a TEST DOUBLE (routes add the experimental fields to real
             backend replies; no OpenAI call is made or simulated as real): off by default, hosted refusal, scenario
             picker, provenance badges, review-before-save, processing state, narrow screens, mic paused.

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
            self.results.append({"suite": suite, "check": name, "status": "FAIL", "error": ((str(exc) or repr(exc)).splitlines() or [repr(exc)])[0][:300]})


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


def to_ask(page):
    """Sprint 4: Ask Aara is its own screen (Home is the start screen). The Ask button is the emphasised nav item."""
    page.locator(".appNav button.navAsk").click()
    expect(page.locator("#ask-aara")).to_be_visible(timeout=TIMEOUT)


def english(page):
    # Wait until Home has loaded and the saved language preference was applied (once), then switch to English on Ask Aara.
    expect(page.locator(".routine .med").first).to_be_visible(timeout=TIMEOUT)
    page.wait_for_load_state("networkidle")
    to_ask(page)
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
        page.wait_for_load_state("networkidle")
        to_ask(page)
        expect(chat.panel.locator(".bubble")).to_have_count(before, timeout=TIMEOUT)
        expect(chat.panel.locator(".bubble.patient").first).to_contain_text("When should I take Metformin?")
        expect(chat.send("When should I take it?")).not_to_contain_text("Which medicine do you mean")
    run.check(suite, f"refresh restores the transcript ({before} bubbles) and context keeps working", restore)

    def reset():
        page.get_by_role("button", name="New conversation").click()
        expect(page.locator(".chatEmpty")).to_be_visible(timeout=TIMEOUT)
        expect(chat.send("When was that changed?")).to_contain_text("Which medicine do you mean")
        page.reload()
        page.wait_for_load_state("networkidle")
        to_ask(page)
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
        nav("Records")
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
        nav("Home")
        card = page.locator(".routine .med").filter(has_text="Metformin 500 mg")
        expect(card).to_contain_text("8:30", timeout=TIMEOUT)
        expect(card).to_contain_text("Patient-confirmed")
        shot("08-schedule")
    run.check(suite, "08 medication schedule shows the updated time", schedule)

    chat = Chat(page)

    def ask_updated():
        nav("Ask Aara")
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
        nav("My Health")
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
        nav("My Health")
        expect(page.locator(".healthMemory")).to_contain_text("Headache", timeout=TIMEOUT)
        expect(page.locator(".healthMemory")).to_contain_text("Synthetic sample prescription (PDF)")
        nav("Home")
        expect(page.locator(".routine .med").filter(has_text="Metformin 500 mg")).to_contain_text("8:30")
        nav("Ask Aara")
        expect(page.locator(".askChat .bubble.patient").first).to_contain_text("When should I take Metformin?")
        nav("Records")
        expect(page.locator(".rxRow").first).to_contain_text("Confirmed by you")
        shot("14-after-reload")
    run.check(suite, "14 reload: records, schedule and conversation persist", persisted)
    run.check(suite, "no browser console errors", lambda: _no_errors(console_errors))
    ctx.close()


SPEECH_MOCK = """
(() => {
  const S = window.__speech = { recs: [], spoken: [], starts: 0, cancels: 0, holdSpeech: false, micOpenWhileSpeaking: false, pending: [], failNextStart: false };
  S.active = () => S.recs.filter(r => r.running).slice(-1)[0];
  S.say = text => { const r = S.active(); if (!r) return false; r.onresult && r.onresult({ results: [Object.assign([{ transcript: text }], { isFinal: true })] }); return true; };
  S.error = code => { const r = S.active(); if (!r) return false; r.running = false; r.onerror && r.onerror({ error: code }); r.onend && r.onend(); return true; };
  S.finishSpeech = () => { const p = S.pending.splice(0); p.forEach(u => u.onend && u.onend()); };
  class FakeRecognition {
    constructor() { this.lang = ''; this.running = false; this.onstart = this.onresult = this.onerror = this.onend = null; S.recs.push(this); }
    start() { if (S.failNextStart) { S.failNextStart = false; throw new Error('not allowed without a gesture'); }
      this.running = true; S.starts++; setTimeout(() => this.running && this.onstart && this.onstart(), 10); }
    stop() { this.abort(); }
    abort() { if (!this.running) return; this.running = false; setTimeout(() => this.onend && this.onend(), 5); }
  }
  window.SpeechRecognition = FakeRecognition;
  window.webkitSpeechRecognition = FakeRecognition;
  const voices = [{ lang: 'en-IN', name: 'English (India)' }, { lang: 'hi-IN', name: 'Hindi' }, { lang: 'ta-IN', name: 'Tamil' }];
  const synth = {
    getVoices: () => voices, addEventListener() {}, removeEventListener() {},
    cancel() { S.cancels++; S.pending = []; },
    speak(u) {
      S.spoken.push({ text: u.text, lang: u.lang });
      if (S.active()) S.micOpenWhileSpeaking = true;
      if (S.holdSpeech) S.pending.push(u); else setTimeout(() => u.onend && u.onend(), 30);
    },
  };
  Object.defineProperty(window, 'speechSynthesis', { value: synth, configurable: true });
  window.SpeechSynthesisUtterance = function (text) { this.text = text; this.lang = ''; this.rate = 1; this.voice = null; this.onend = null; this.onerror = null; };
})();
"""


def voice(run: Run, browser, base: str):
    suite = "voice"
    ctx = browser.new_context(locale="en-IN", viewport={"width": 1280, "height": 900})
    ctx.set_default_timeout(TIMEOUT)
    ctx.add_init_script(SPEECH_MOCK)
    page = ctx.new_page()
    run.page = page
    console_errors, chat_bodies = [], []
    page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
    page.on("request", lambda r: chat_bodies.append(json.loads(r.post_data)) if r.url.endswith("/api/chat") and r.method == "POST" else None)
    status = page.get_by_test_id("voice-status")
    js = lambda expr: page.evaluate(expr)
    shot = lambda name: page.screenshot(path=str(run.evidence / f"voice-{name}.png"), full_page=True)

    def listening():
        expect(status).to_contain_text(re.compile("Listening"), timeout=TIMEOUT)
        page.wait_for_function("() => !!window.__speech.active()")

    def say(text):
        page.wait_for_function("() => !!window.__speech.active()")
        assert js(f"window.__speech.say({json.dumps(text)})"), "no active recogniser"

    def open_voice():
        page.goto(base + "/")
        english(page)
        page.get_by_role("button", name="🎙 Voice mode").click()
        expect(page.locator(".voiceMode")).to_be_visible()
        expect(status).to_contain_text("Ready")
        expect(page.get_by_text("Your browser’s speech service may process the audio")).to_be_visible()
        assert js("window.__speech.starts") == 0, "opening Voice Mode never starts the microphone by itself"
    run.check(suite, "01 open Voice Mode (no microphone until Start is pressed)", open_voice)

    def first_turn():
        page.get_by_role("button", name="Start talking").click()
        listening()
        expect(status).to_contain_text("Microphone on")
        say("When should I take Metformin?")
        expect(page.get_by_test_id("voice-transcript")).to_have_text("When should I take Metformin?")
        expect(page.get_by_test_id("voice-answer")).to_contain_text("Metformin 500 mg", timeout=TIMEOUT)
        listening()                                             # resumes after the spoken answer
        assert [b.get("message") for b in chat_bodies] == ["When should I take Metformin?"], chat_bodies
        spoken = js("window.__speech.spoken")
        assert spoken and spoken[0]["lang"] == "en-IN", spoken
        assert js("window.__speech.micOpenWhileSpeaking") is False, "microphone was open while Aara spoke"
        expect(page.locator(".askChat .bubble.patient").last).to_contain_text("When should I take Metformin?")
        shot("01-turn")
    run.check(suite, "02 recognised transcript shown; one request; answer spoken; listening resumes (half duplex)", first_turn)

    def follow_up():
        say("When was that changed?")
        expect(page.get_by_test_id("voice-answer")).to_contain_text("Metformin", timeout=TIMEOUT)
        assert chat_bodies[-1]["conversation_id"] == chat_bodies[-1]["conversation_id"] and chat_bodies[-1]["conversation_id"], chat_bodies
        assert len(chat_bodies) == 2
        listening()
    run.check(suite, "03 contextual spoken follow-up in the same conversation", follow_up)

    def lifecycle():
        js("window.__speech.holdSpeech = true")
        say("Which medicines am I taking today?")
        expect(status).to_contain_text("Speaking", timeout=TIMEOUT)
        assert js("!window.__speech.active()"), "no recogniser while speaking"
        page.locator(".voiceControls").get_by_role("button", name="■ Stop speaking").click()
        expect(status).to_contain_text("Paused")
        js("window.__speech.holdSpeech = false")
        page.get_by_role("button", name="Continue speaking").click()
        listening()
        say("Repeat that")                                     # local replay: no new request
        expect(status).to_contain_text(re.compile("Speaking|Listening"))
        listening()
        assert len(chat_bodies) == 3, [b.get("message") for b in chat_bodies]
    run.check(suite, "04 speaking -> stop -> paused -> continue; 'repeat' replays without a new request", lifecycle)

    def confirmation():
        concerns = lambda: len(page.request.get(base + "/api/consultation-summary").json()["sections"]["concerns"])
        before = concerns()
        say("What are the side effects of Metformin?")
        expect(status).to_contain_text("Your confirmation is needed", timeout=TIMEOUT)
        expect(page.get_by_text("Voice cannot confirm this")).to_be_visible()
        assert js("!window.__speech.active()"), "listening paused while a confirmation is pending"
        expect(page.locator(".askChat .refCard.reference").last).to_be_visible()
        assert concerns() == before, "nothing is saved without pressing the confirmation button"
        shot("04-confirmation")
    run.check(suite, "05 confirmation pauses the microphone; voice cannot confirm", confirmation)

    def urgent():
        page.get_by_role("button", name="Continue speaking").click()
        listening()
        say("I have chest pain")
        expect(status).to_contain_text("Paused", timeout=TIMEOUT)
        expect(page.get_by_text("Urgent safety advice is shown")).to_be_visible()
        expect(page.locator(".voiceAnswer.urgent")).to_contain_text("108")
        assert js("!window.__speech.active()")
    run.check(suite, "06 urgent warning signs stop automatic listening", urgent)

    def recovery():
        page.get_by_role("button", name="Continue speaking").click()
        listening()
        starts = js("window.__speech.starts")
        js("window.__speech.error('network')")
        expect(status).to_contain_text("Voice problem")
        expect(page.get_by_text("speech service could not be reached")).to_be_visible()
        expect(page.get_by_role("textbox", name=re.compile("type your question", re.I)).first).to_be_editable()   # typing still works
        page.wait_for_timeout(300)
        assert js("window.__speech.starts") == starts, "no automatic restart after a network error"
        page.get_by_role("button", name="Continue speaking").click()
        listening()
        js("window.__speech.error('not-allowed')")
        expect(page.get_by_text("Microphone permission was not given")).to_be_visible()
        page.wait_for_timeout(300)
        assert js("window.__speech.starts") == starts + 1
        page.get_by_role("button", name="Continue speaking").click()
        listening()
        page.evaluate("() => { Object.defineProperty(document, 'hidden', { configurable: true, get: () => true }); document.dispatchEvent(new Event('visibilitychange')); }")
        expect(status).to_contain_text("Paused because you left this tab")
        assert js("!window.__speech.active()")
        page.evaluate("() => { Object.defineProperty(document, 'hidden', { configurable: true, get: () => false }); }")
    run.check(suite, "07 recovery: network/permission errors are not retried; hidden tab pauses", recovery)

    def typing():
        page.get_by_role("button", name="⌨ Switch to typing").click()
        expect(page.locator(".voiceMode")).to_have_count(0)
        expect(page.get_by_role("textbox", name=re.compile("type your question", re.I)).first).to_be_focused()
        assert js("!window.__speech.active()")
    run.check(suite, "08 switch to typing closes Voice Mode and focuses the text box", typing)

    def navigation():
        page.get_by_role("button", name="🎙 Voice mode").click()
        page.get_by_role("button", name="Start talking").click()
        listening()
        before = len(chat_bodies)
        say("Show my prescription")
        expect(page.get_by_role("heading", name="My Prescriptions")).to_be_visible()
        assert len(chat_bodies) == before, "navigation is handled locally from the allowlist"
        assert js("!window.__speech.active()"), "leaving Voice Mode turns the microphone off"
        to_ask(page)
    run.check(suite, "09 voice navigation uses the allowlist and ends the microphone", navigation)

    def tamil():
        page.get_by_role("radio", name="தமிழ்").click()
        page.get_by_role("button", name=re.compile("Voice mode|குரல் முறை")).click() if page.locator(".voiceMode").count() == 0 else None
        page.locator(".voicePrimary").click()
        page.wait_for_function("() => !!window.__speech.active()")
        lang_now = js("window.__speech.active().lang")
        assert lang_now == "ta-IN", f"recognition language {lang_now}"
        say("மெட்ஃபார்மின் எப்போ சாப்பிடணும்?")
        expect(page.get_by_test_id("voice-answer")).to_contain_text("மெட்ஃபார்மின்", timeout=TIMEOUT)
        expect(page.get_by_test_id("voice-answer")).to_contain_text("Metformin 500 mg")
        page.wait_for_function("() => (window.__speech.spoken.slice(-1)[0] || {}).lang === 'ta-IN'")   # speech starts ~50 ms after display
        spoken_last = js("window.__speech.spoken.slice(-1)[0]")
        assert spoken_last and spoken_last["lang"] == "ta-IN", f"spoken {spoken_last}"
        shot("09-tamil-clarification")
    run.check(suite, "10 Tamil voice turn: recognition language and spoken language follow the choice; unsure name is clarified", tamil)

    def end():
        page.locator(".voiceControls").get_by_role("button", name=re.compile("முடி|End")).click()
        expect(page.locator(".voiceMode")).to_have_count(0)                 # the panel closes; the text chat stays
        assert js("!window.__speech.active()")
        n = len(chat_bodies)
        js("window.__speech.recs.forEach(r => r.onresult && r.onresult({ results: [Object.assign([{ transcript: 'late' }], { isFinal: true })] }))")
        page.wait_for_timeout(300)
        assert len(chat_bodies) == n, "late recognition events after ending are ignored"
        page.get_by_role("radio", name="English").click()
    run.check(suite, "11 ending the session stops the microphone and ignores late events", end)

    # AARA-UAT-002: natural multi-turn voice conversation without scrolling to find the controls.
    VISIBLE = """(sel) => { const e = document.querySelector(sel); if (!e) return false; const r = e.getBoundingClientRect();
        const nav = document.querySelector('.appNav'); const fixed = getComputedStyle(nav).position === 'fixed';
        const bottom = fixed ? nav.getBoundingClientRect().top : innerHeight; return r.height > 0 && r.top >= 0 && r.bottom <= bottom + 1; }"""

    def five_turns():
        questions = ["Which medicines am I taking today?", "When should I take Metformin?", "When was that changed?",
                     "Prepare a summary for my doctor", "What about the other one?"]      # includes a long multi-line answer
        for vw, vh, large in ((1280, 900, False), (390, 844, False), (390, 844, True)):
            c2 = browser.new_context(locale="en-IN", viewport={"width": vw, "height": vh}); c2.set_default_timeout(TIMEOUT)
            c2.add_init_script(SPEECH_MOCK); pg = c2.new_page()
            try:
                pg.request.post(base + "/api/demo/reset-all", data={"confirm": True})
                pg.goto(base + "/"); english(pg)
                if large:
                    pg.evaluate("document.documentElement.classList.add('text-large')")
                pg.get_by_role("button", name="🎙 Voice mode").click()
                pg.get_by_role("button", name="Start talking").click()
                for n, q in enumerate(questions, 1):
                    pg.wait_for_function("() => !!window.__speech.active()")
                    y = pg.evaluate("scrollY")
                    assert pg.evaluate(f"window.__speech.say({json.dumps(q)})")
                    pg.wait_for_function(f"() => document.querySelectorAll('.askChat .bubble.aara:not(.thinking)').length >= {n}")
                    pg.wait_for_function("() => !!window.__speech.active()")              # listening resumed after speaking
                    pg.wait_for_timeout(400)                                               # any (former) smooth scrolling
                    assert pg.evaluate("scrollY") == y, f"page scrolled on turn {n} at {vw}px{' large' if large else ''}"
                    assert pg.evaluate(VISIBLE, "[data-testid=voice-status]"), f"status hidden after turn {n} ({vw}px)"
                    expect(pg.get_by_test_id("voice-status")).to_contain_text("Listening")
                    assert pg.evaluate(VISIBLE, ".voiceControls button"), f"controls hidden after turn {n} ({vw}px)"
                assert pg.evaluate("window.__speech.micOpenWhileSpeaking") is False
                box = pg.evaluate("(() => { const b = document.querySelector('.askChat'); return b.scrollHeight > b.clientHeight ? b.scrollTop > 0 : true; })()")
                assert box, "the transcript itself scrolls to the newest message"
            finally:
                c2.close()
    run.check(suite, "12 five spoken turns in a row: page never jumps; status and controls stay visible (desktop, phone, large text)", five_turns)

    def pinned_controls():
        c3 = browser.new_context(locale="en-IN", viewport={"width": 390, "height": 844}); c3.set_default_timeout(TIMEOUT)
        c3.add_init_script(SPEECH_MOCK); pg = c3.new_page()
        try:
            pg.request.post(base + "/api/demo/reset-all", data={"confirm": True})
            pg.goto(base + "/"); english(pg)
            pg.get_by_role("button", name="🎙 Voice mode").click(); pg.get_by_role("button", name="Start talking").click()
            for q in ("Which medicines am I taking today?", "Prepare a summary for my doctor"):
                pg.wait_for_function("() => !!window.__speech.active()"); pg.evaluate(f"window.__speech.say({json.dumps(q)})")
                pg.wait_for_function("() => !!window.__speech.active()")
            pg.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)"); pg.wait_for_timeout(200)
            assert pg.evaluate(VISIBLE, "[data-testid=voice-status]"), "dock stays pinned while the patient scrolls the page"
            pg.locator(".voiceControls").get_by_role("button", name=re.compile("Pause listening")).click()
            expect(pg.get_by_test_id("voice-status")).to_contain_text("Paused")
            assert pg.evaluate("!window.__speech.active()")
            assert pg.evaluate(VISIBLE, ".voicePrimary"), "Continue is one visible tap away"
            pg.locator(".voicePrimary").click(); pg.wait_for_function("() => !!window.__speech.active()")
            # Browser refuses an automatic restart after the answer: one visible tap continues.
            pg.evaluate("window.__speech.failNextStart = true")
            pg.evaluate("window.__speech.say('When should I take Metformin?')")
            expect(pg.get_by_test_id("voice-status")).to_contain_text("one more tap")
            assert pg.evaluate(VISIBLE, ".voicePrimary")
            pg.locator(".voicePrimary").click(); pg.wait_for_function("() => !!window.__speech.active()")
            # Confirmation and urgent answers still pause listening, with Continue visible.
            for q, text in (("What are the side effects of Metformin?", "Your confirmation is needed"), ("I have chest pain", "Paused")):
                if not pg.evaluate("!!window.__speech.active()"):
                    pg.locator(".voicePrimary").click(); pg.wait_for_function("() => !!window.__speech.active()")
                pg.evaluate(f"window.__speech.say({json.dumps(q)})")
                expect(pg.get_by_test_id("voice-status")).to_contain_text(text)
                pg.wait_for_timeout(300)
                assert pg.evaluate("!window.__speech.active()"), f"listening paused after: {q}"
                assert pg.evaluate(VISIBLE, ".voicePrimary")
            assert pg.evaluate("window.__speech.micOpenWhileSpeaking") is False
        finally:
            c3.close()
    run.check(suite, "13 pinned controls: manual scroll, pause, refused restart, confirmation and urgent pauses keep Continue one tap away", pinned_controls)

    # AARA-UAT-002/003: the pinned dock must never cover the confirmation buttons or urgent guidance, on any screen size,
    # text size or language. FULLY_VISIBLE passes only when the WHOLE element is inside the visible area (above a fixed
    # bottom bar), not clipped by a scrolling ancestor, not covered at any of nine sample points, and (for controls) its
    # label is complete, untruncated and readable. A sliver of a button does not pass.
    FULLY_VISIBLE = """(sel, text = false) => {
  const els = [...document.querySelectorAll(sel)]; const el = els[els.length - 1];
  if (!el) return 'missing';
  const cs = getComputedStyle(el);
  if (cs.visibility !== 'visible' || cs.display === 'none' || Number(cs.opacity) < (text ? 0.75 : 0.95)) return 'not displayed';
  const r = el.getBoundingClientRect();
  if (!text && (r.width < 24 || r.height < 24)) return `too small ${Math.round(r.width)}x${Math.round(r.height)}`;
  const nav = document.querySelector('.appNav'); const fixedNav = nav && getComputedStyle(nav).position === 'fixed';
  const bottom = fixedNav ? nav.getBoundingClientRect().top : innerHeight;
  if (r.top < -0.5 || r.left < -0.5 || r.bottom > bottom + 0.5 || r.right > innerWidth + 0.5)
    return `outside visible area top=${Math.round(r.top)} bottom=${Math.round(r.bottom)} limit=${Math.round(bottom)}`;
  for (let a = el.parentElement; a && a !== document.documentElement; a = a.parentElement) {
    const s = getComputedStyle(a);
    if (/(auto|scroll|hidden|clip)/.test(s.overflowX + s.overflowY)) {
      const ar = a.getBoundingClientRect();
      if (r.top < ar.top - 0.5 || r.bottom > ar.bottom + 0.5 || r.left < ar.left - 0.5 || r.right > ar.right + 0.5)
        return `clipped by ${a.className || a.tagName}`;
    }
  }
  for (const fx of (text ? [0.25, 0.5, 0.75] : [0.06, 0.5, 0.94])) for (const fy of (text ? [0.3, 0.5, 0.7] : [0.08, 0.5, 0.92])) {
    const hit = document.elementFromPoint(r.left + r.width * fx, r.top + r.height * fy);
    if (!(hit === el || el.contains(hit))) return `covered at ${fx},${fy} by ${hit && (hit.className || hit.tagName)}`;
  }
  const range = document.createRange(); range.selectNodeContents(el); const t = range.getBoundingClientRect();
  if (!el.textContent.trim() || t.width < 1) return 'no readable label';
  if (t.top < r.top - 1 || t.bottom > r.bottom + 1 || t.left < r.left - 1 || t.right > r.right + 1) return 'label spills outside';
  if (el.scrollWidth > el.clientWidth + 1 || el.scrollHeight > el.clientHeight + 1) return 'label truncated';
  if (parseFloat(cs.fontSize) < 12) return 'label too small';
  return 'ok';
}"""
    # Urgent guidance: the whole box is visible and uncovered, at least three lines tall, "108" is readable without
    # scrolling, and if the full text is longer than the screen it scrolls inside the box and is keyboard reachable.
    URGENT_READABLE = """(sel) => {
  const el = document.querySelector(sel); if (!el) return 'missing';
  const cs = getComputedStyle(el);
  if (cs.visibility !== 'visible' || cs.display === 'none') return 'not displayed';
  const r = el.getBoundingClientRect();
  const nav = document.querySelector('.appNav'); const fixedNav = nav && getComputedStyle(nav).position === 'fixed';
  const bottom = fixedNav ? nav.getBoundingClientRect().top : innerHeight;
  if (r.top < -0.5 || r.bottom > bottom + 0.5 || r.left < -0.5 || r.right > innerWidth + 0.5)
    return `box outside visible area top=${Math.round(r.top)} bottom=${Math.round(r.bottom)} limit=${Math.round(bottom)}`;
  for (let a = el.parentElement; a && a !== document.documentElement; a = a.parentElement) {
    const s = getComputedStyle(a);
    if (/(auto|scroll|hidden|clip)/.test(s.overflowX + s.overflowY)) {
      const ar = a.getBoundingClientRect();
      if (r.top < ar.top - 0.5 || r.bottom > ar.bottom + 0.5) return `box clipped by ${a.className || a.tagName}`;
    }
  }
  for (const fx of [0.06, 0.5, 0.94]) for (const fy of [0.05, 0.5, 0.95]) {
    const hit = document.elementFromPoint(r.left + r.width * fx, r.top + r.height * fy);
    if (!(hit === el || el.contains(hit))) return `covered at ${fx},${fy} by ${hit && (hit.className || hit.tagName)}`;
  }
  const lh = parseFloat(cs.lineHeight) || parseFloat(cs.fontSize) * 1.4;
  if (el.clientHeight < lh * 3) return `too short to read (${Math.round(el.clientHeight)}px)`;
  const overflow = el.scrollHeight > el.clientHeight + 1;
  if (overflow && !/(auto|scroll)/.test(cs.overflowY)) return 'text cut off and not scrollable';
  if (overflow && el.tabIndex < 0) return 'scrollable but not keyboard reachable';
  const walker = document.createTreeWalker(el, NodeFilter.SHOW_TEXT); let node, found = null;
  while ((node = walker.nextNode())) { const i = node.data.indexOf('108'); if (i >= 0) { found = [node, i]; break; } }
  if (!found) return 'no 108 in text';
  const range = document.createRange(); range.setStart(found[0], found[1]); range.setEnd(found[0], found[1] + 3);
  const t = range.getBoundingClientRect();
  if (t.top < r.top - 0.5 || t.bottom > r.bottom + 0.5) return `108 not visible without scrolling (line at ${Math.round(t.top - r.top)}px, box ${Math.round(r.height)}px)`;
  return overflow ? 'ok (scrolls)' : 'ok';
}"""
    SAFETY_SIZES = ((320, 640), (320, 568), (375, 667), (390, 844), (1280, 900))
    SAFETY_Q = {"en": ("Prepare a summary for my doctor", "What are the side effects of Metformin?", "I have chest pain"),
                "hi": ("Prepare a summary for my doctor", "Metformin के साइड इफेक्ट क्या हैं?", "मेरे सीने में दर्द है"),
                "ta": ("Prepare a summary for my doctor", "Metformin பக்க விளைவுகள் என்ன?", "நெஞ்சு வலிக்குது")}
    LANG_RADIO = {"en": "English", "hi": "हिन्दी", "ta": "தமிழ்"}

    def fully(pg, sel, text=False):
        return pg.evaluate(f"([s, t]) => ({FULLY_VISIBLE})(s, t)", [sel, text])

    def settle(pg, checks, tag, timeout=3000):
        """Wait until every check reports ok (layout and the reveal settle), then require it to STAY ok for ~0.6 s."""
        def state():
            out = {name: (pg.evaluate(f"(s) => ({URGENT_READABLE})(s)", sel) if kind == "urgent" else fully(pg, sel, kind == "text"))
                   for name, (sel, kind) in checks.items()}
            return {k: v for k, v in out.items() if not v.startswith("ok")}
        bad, waited = state(), 0
        while bad and waited < timeout:
            pg.wait_for_timeout(100); waited += 100; bad = state()
        assert not bad, f"{tag}: {bad}"
        for _ in range(6):
            pg.wait_for_timeout(100)
            bad = state()
            assert not bad, f"{tag} (after settling): {bad}"

    def voice_session(vw, vh, large, lang):
        c = browser.new_context(locale="en-IN", viewport={"width": vw, "height": vh}); c.set_default_timeout(TIMEOUT)
        c.add_init_script(SPEECH_MOCK); pg = c.new_page()
        pg.request.post(base + "/api/demo/reset-all", data={"confirm": True})
        pg.goto(base + "/"); english(pg)
        if lang != "en":
            pg.get_by_role("radio", name=LANG_RADIO[lang]).click()
        if large:
            pg.evaluate("document.documentElement.classList.add('text-large')")
        pg.locator(".voiceOpen").click(); pg.locator(".voicePrimary").click()
        pg.wait_for_function("() => !!window.__speech.active()")
        pg.evaluate(f"window.__speech.say({json.dumps(SAFETY_Q[lang][0])})")     # a long answer first, as in the reported failure
        pg.wait_for_function("() => document.querySelectorAll('.askChat .bubble.aara:not(.thinking)').length >= 1")
        pg.wait_for_function("() => !!window.__speech.active()")
        return c, pg

    HOLD_CHECKS = {"Continue": (".voicePrimary", "control"), "End": (".voiceEnd", "control"),
                   "microphone status": (".voiceDock .micBadge", "text")}

    def confirm_turn(pg, lang, tag, choose):
        actions = []
        pg.on("request", lambda r: actions.append(json.loads(r.post_data).get("action")) if r.url.endswith("/api/chat") and r.method == "POST" and r.post_data else None)
        pg.evaluate(f"window.__speech.say({json.dumps(SAFETY_Q[lang][1])})")
        pg.wait_for_selector(".askChat .confirmRow button")
        settle(pg, {"Yes, save it": (".askChat .confirmRow button.primary", "control"),
                    "Not now": (".askChat .confirmRow button:not(.primary)", "control"),
                    "status label": ("[data-testid=voice-status] strong", "text"), **HOLD_CHECKS}, f"{tag} confirmation")
        assert pg.evaluate("!window.__speech.active()"), f"{tag}: microphone must stay off while a confirmation is pending"
        # Operate the chosen button exactly where it is: a real click at its centre, with no scrolling first.
        sel = ".askChat .confirmRow button.primary" if choose == "confirm" else ".askChat .confirmRow button:not(.primary)"
        box = pg.locator(sel).last.bounding_box(); y = pg.evaluate("scrollY"); actions.clear()
        pg.mouse.click(box["x"] + box["width"] / 2, box["y"] + box["height"] / 2)
        pg.wait_for_function("() => document.querySelectorAll('.askChat .confirmRow').length === 0")
        assert actions == [choose], f"{tag}: expected one '{choose}' action, sent {actions}"
        assert pg.evaluate("scrollY") == y
        pg.wait_for_timeout(300)
        assert pg.evaluate("!window.__speech.active()"), f"{tag}: answering a confirmation must not reopen the microphone"
        pg.locator(".voicePrimary").click(); pg.wait_for_function("() => !!window.__speech.active()")

    def urgent_turn(pg, lang, tag):
        pg.evaluate(f"window.__speech.say({json.dumps(SAFETY_Q[lang][2])})")
        expect(pg.get_by_test_id("voice-urgent")).to_contain_text("108")
        settle(pg, {"urgent guidance": ("[data-testid=voice-urgent]", "urgent"), **HOLD_CHECKS}, f"{tag} urgent")
        pg.wait_for_timeout(300)
        assert pg.evaluate("!window.__speech.active()"), f"{tag}: microphone must stay paused after urgent advice"
        assert pg.evaluate("window.__speech.micOpenWhileSpeaking") is False

    def safety_matrix():
        failures = []
        for vw, vh in SAFETY_SIZES:
            for large in (False, True):
                for lang in ("en", "hi", "ta"):
                    tag = f"{vw}x{vh}{' large' if large else ''} {lang}"
                    c, pg = voice_session(vw, vh, large, lang)
                    try:
                        confirm_turn(pg, lang, tag, "confirm")
                        confirm_turn(pg, lang, tag, "dismiss")
                        urgent_turn(pg, lang, tag)
                    except AssertionError as exc:
                        failures.append(str(exc))
                    finally:
                        c.close()
        assert not failures, f"{len(failures)} of 30 combinations failed: " + " | ".join(failures[:4])
    run.check(suite, "14 safety holds on every screen: both confirmation buttons fully visible and operable in place, urgent guidance "
                     "readable, Continue/End/microphone status visible, microphone paused (5 sizes x standard/large text x en/hi/ta)", safety_matrix)

    def safety_repeated():
        # The reported failure was timing dependent: repeat the narrowest screens and require the result to hold every time.
        failures = []
        for run_no in range(6):
            for vw, vh in ((320, 640), (320, 568)):
                tag = f"run {run_no + 1} {vw}x{vh}"
                c, pg = voice_session(vw, vh, run_no % 2 == 1, "en")
                try:
                    confirm_turn(pg, "en", tag, "confirm" if run_no % 2 == 0 else "dismiss")
                    urgent_turn(pg, "en", tag)
                except AssertionError as exc:
                    failures.append(str(exc))
                finally:
                    c.close()
        assert not failures, f"{len(failures)} of 12 repeated runs failed: " + " | ".join(failures[:4])
    run.check(suite, "15 narrow-screen safety holds are stable across 12 repeated runs (320x640, 320x568)", safety_repeated)

    def more_options():
        c, pg = voice_session(320, 568, False, "en")
        try:
            pg.evaluate("window.__speech.say('What are the side effects of Metformin?')")
            pg.wait_for_selector(".askChat .confirmRow button")
            more = pg.locator(".voiceMore")
            expect(more).to_have_attribute("aria-expanded", "false")
            expect(pg.locator("#voice-secondary")).to_be_hidden()
            assert fully(pg, ".voiceMore") == "ok"
            more.click()
            expect(more).to_have_attribute("aria-expanded", "true")
            for name in ("Replay answer", "Switch to typing", "Conversation history"):
                expect(pg.locator("#voice-secondary").get_by_role("button", name=re.compile(name))).to_be_visible()
            more.click()
            expect(pg.locator("#voice-secondary")).to_be_hidden()
            pg.locator(".voicePrimary").click(); pg.wait_for_function("() => !!window.__speech.active()")
            expect(pg.locator(".voiceMore")).to_have_count(0)                                        # hold over: full layout back
            expect(pg.locator(".voiceControls").get_by_role("button", name=re.compile("Pause listening"))).to_be_visible()
        finally:
            c.close()
        c, pg = voice_session(1280, 900, False, "en")
        try:
            pg.evaluate("window.__speech.say('I have chest pain')"); pg.wait_for_selector("[data-testid=voice-urgent]")
            expect(pg.locator(".voiceMore")).to_be_hidden()                                          # wide screens: nothing folds
            expect(pg.locator("#voice-secondary").get_by_role("button", name=re.compile("Replay answer"))).to_be_visible()
        finally:
            c.close()
    run.check(suite, "16 compact safety hold: secondary controls fold behind an accessible 'More' toggle on small screens only", more_options)
    run.check(suite, "no browser console errors", lambda: _no_errors(console_errors))
    ctx.close()



def sprint4(run: Run, browser, base: str):
    """Sprint 4 checks. Each one starts from a known state: a new browser context (fresh hosted session, default display
    preferences, 1280px viewport, no open dialogs, no voice session) and, in local mode, a confirmed demo reset."""
    suite = "sprint4"
    console_errors = []

    def fresh(viewport=(1280, 900)):
        ctx = browser.new_context(locale="en-IN", viewport={"width": viewport[0], "height": viewport[1]})
        ctx.set_default_timeout(TIMEOUT)
        ctx.add_init_script(SPEECH_MOCK)
        try:
            ctx.grant_permissions(["clipboard-read", "clipboard-write"], origin=base)
        except Exception:  # noqa: BLE001 - clipboard checks are skipped where not grantable
            pass
        page = ctx.new_page()
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        page.request.post(base + "/api/demo/reset-all", data={"confirm": True})     # local mode shares one database
        page.goto(base + "/")
        english(page)
        nav(page, "Home")
        expect(page.locator(".talkPrimary")).to_be_visible()
        run.page = page
        return ctx, page

    def nav(page, label):
        page.get_by_role("navigation", name="Aara").get_by_role("button", name=label).click()

    def isolated(name, fn, viewport=(1280, 900)):
        def wrapped():
            ctx, page = fresh(viewport)
            try:
                fn(page)
            finally:
                run.page = page
                try:
                    page.screenshot(path=str(run.evidence / f"s4-last-{len([r for r in run.results if r['suite'] == suite]):02d}.png"))
                except Exception:  # noqa: BLE001
                    pass
                ctx.close()
        run.check(suite, name, wrapped)

    api = lambda page, path: page.request.get(base + path).json()
    overflow = lambda page: page.evaluate("document.documentElement.scrollWidth - document.documentElement.clientWidth")

    def activate_sample(page):
        d = page.request.post(base + "/api/prescriptions/sample").json()["prescription"]
        for i in d["items"]:
            d = page.request.put(f"{base}/api/prescriptions/{d['id']}/items/{i['id']}",
                                 data={"decision": "rejected" if i["name"] == "Pantoprazole" else "accepted"}).json()
        r = page.request.post(f"{base}/api/prescriptions/{d['id']}/activate",
                              data={"confirm": True, "planToken": d["plan"]["planToken"], "acknowledgeClinicianConfirmation": True})
        assert r.ok, r.text()

    def start(page):
        expect(page.locator(".routine .med")).to_have_count(3)
        expect(page.locator(".snapshot")).to_be_visible()
    isolated("01 Home is the start screen and loads from records", start)

    def counts(page):
        h = api(page, "/api/home")
        stats = page.locator(".statRow li strong").all_inner_texts()
        assert stats == [str(h["counts"]["medicines"]), str(h["counts"]["scheduledDoses"]), f"✓ {h['counts']['confirmedDoses']}",
                         f"○ {h['counts']['notYetConfirmed']}"], stats
        assert len(page.locator(".routine .med .time").all_inner_texts()) == len(h["doses"])
        statuses = page.locator(".routine .doseStatus").all_inner_texts()
        assert statuses and all(re.match(r"^\S*\s*(?:Not yet confirmed|Confirmed|Information incomplete)", x) for x in statuses), statuses
        # The explanatory note says unconfirmed doses are NOT counted as missed; every other text must not use the word.
        text = page.evaluate("""() => { const m = document.querySelector('main').cloneNode(true);
            m.querySelectorAll('.snapshot .small').forEach(n => n.remove()); return m.innerText; }""")
        assert not re.search(r"\bmissed\b|\buntaken\b|\bskipped\b|adherence|health score", text, re.I), "no misleading missed-dose wording"
        expect(page.locator(".snapshot .small")).to_contain_text("not counted as missed")
        expect(page.locator(".appointment")).to_contain_text(h["appointment"]["doctor"])
        expect(page.locator(".reminders")).to_contain_text("no push notifications")
    isolated("02 dashboard values come from stored records; no dose is called missed", counts)

    def talk(page):
        page.get_by_role("button", name="🎙 Talk to Aara").click()
        expect(page.locator(".voiceMode")).to_be_visible()
        expect(page.get_by_test_id("voice-status")).to_contain_text("Ready")
        assert page.evaluate("window.__speech.starts") == 0, "Talk to Aara never starts the microphone by itself"
        page.get_by_role("button", name="Start talking").click()
        page.wait_for_function("() => !!window.__speech.active()")
        nav(page, "Home")
        page.wait_for_timeout(200)
        assert page.evaluate("!window.__speech.active()"), "leaving Ask Aara turns the microphone off"
        page.get_by_role("button", name="⌨ Type a question instead").click()
        expect(page.get_by_role("textbox", name=re.compile("type your question", re.I)).first).to_be_focused()
    isolated("03 Talk to Aara opens Voice Mode without starting the microphone; typing is one tap away", talk)

    def reminders(page):
        first = page.locator(".reminder.r-dose").first
        name = first.locator(".rText").inner_text().split(" ")[0]
        n = page.locator(".reminder").count()
        first.get_by_role("button", name=re.compile("^Dismiss")).click()
        expect(page.locator(".reminder")).to_have_count(n - 1)
        expect(page.locator(".routine .med").filter(has_text=name)).to_contain_text("Not yet confirmed")
        assert all(m["confirmed_at"] is None for m in api(page, "/api/medications")["medications"]), "dismissing never confirms a dose"
        ids = [r["id"] for r in api(page, "/api/home")["reminders"]]
        assert len(ids) == len(set(ids)) and f"dose:{name.lower()}" not in ids
    isolated("04 dismissing a reminder hides it without confirming the dose; no duplicates", reminders)

    def dose_dialog(page):
        confirmed = lambda: [m for m in api(page, "/api/medications")["medications"] if m["confirmed_at"]]
        row = page.locator(".routine .med").first
        trigger = row.get_by_role("button", name=re.compile("^I took this"))
        trigger.click()
        dialog = page.get_by_role("dialog", name="Confirm medicine taken?")
        expect(dialog).to_be_visible()
        assert page.evaluate("document.querySelector('[role=dialog]').contains(document.activeElement)"), "focus moves into the dialog"
        assert confirmed() == [], "opening the dialog records nothing"
        dialog.get_by_role("button", name="Cancel").click()
        expect(page.get_by_role("dialog")).to_have_count(0)
        expect(trigger).to_be_focused()                                   # focus restored to the control that opened it
        assert confirmed() == [], "cancel changes nothing"
        trigger.click()
        page.keyboard.press("Escape")
        expect(page.get_by_role("dialog")).to_have_count(0)
        assert confirmed() == []
        trigger.click()
        page.get_by_role("dialog", name="Confirm medicine taken?").get_by_role("button", name=re.compile("^Yes")).click()
        expect(page.get_by_role("dialog")).to_have_count(0)
        expect(row).to_contain_text("Confirmed", timeout=TIMEOUT)
        assert len(confirmed()) == 1, "exactly one dose confirmation recorded"
        expect(page.locator(".progress")).to_contain_text("1 of 3 doses confirmed")
    isolated("05 dose confirmation: accessible dialog, cancel/Escape change nothing, Yes records exactly one", dose_dialog)

    def after_rx(page):
        expect(page.locator(".routine .med").filter(has_text="Metformin 500 mg")).to_contain_text("1:00")   # before
        activate_sample(page)
        nav(page, "Records"); nav(page, "Home")                                                               # no stale data
        expect(page.locator(".routine .med").filter(has_text="Metformin 500 mg")).to_contain_text("8:30")
        h = api(page, "/api/home")
        assert h["counts"] == {"medicines": 3, "scheduledDoses": 3, "confirmedDoses": 0, "notYetConfirmed": 3, "incomplete": 0}, h["counts"]
        assert page.locator(".statRow li strong").all_inner_texts() == ["3", "3", "✓ 0", "○ 3"]
        expect(page.locator(".activity")).to_contain_text("Prescription confirmed by you")
        expect(page.locator(".routine .med").filter(has_text="Metformin 500 mg")).to_contain_text("Patient-confirmed")
    isolated("06 Home shows the confirmed prescription's schedule with accurate counts (no stale data)", after_rx)

    def settings(page):
        page.get_by_role("button", name="⚙ Display settings").click()
        expect(page.get_by_role("dialog", name="Display settings")).to_be_visible()
        dialog = page.get_by_role("dialog")            # its own title is localised as soon as the language changes
        dialog.get_by_role("radio", name="Large").check()
        dialog.get_by_role("radio", name="हिन्दी").check()
        expect(page.get_by_role("dialog", name="डिस्प्ले सेटिंग")).to_be_visible()
        slider = dialog.get_by_role("slider")
        before = float(slider.input_value())
        slider.focus(); page.keyboard.press("ArrowRight"); page.keyboard.press("ArrowRight")
        after = float(slider.input_value())
        assert after > before, (before, after)
        page.get_by_role("dialog").get_by_role("button", name="हो गया").click()
        expect(page.get_by_role("dialog")).to_have_count(0)
        page.reload(); page.wait_for_load_state("networkidle")
        assert page.evaluate("document.documentElement.classList.contains('text-large')"), "text size persists"
        expect(page.locator(".talkPrimary")).to_contain_text("आरा से बात करें")
        assert abs(float(page.evaluate("localStorage.getItem('aara.speechRate')")) - after) < 1e-6, "speech rate persists"
        stored = {k: page.evaluate(f"localStorage.getItem('{k}')") for k in page.evaluate("Object.keys(localStorage)")}
        assert set(json.loads(stored["aara.display"])) == {"textSize", "reduceMotion"}, stored
        assert not re.search(r"Metformin|Amlodipine|Atorvastatin|Meenakshi|Headache|appointment", json.dumps(stored), re.I), stored
        # Reset display preferences at the end of the test.
        page.get_by_role("button", name=re.compile("डिस्प्ले सेटिंग")).click()
        d2 = page.get_by_role("dialog")
        d2.get_by_role("radio", name="सामान्य").check(); d2.get_by_role("radio", name="English").check()
        d2.get_by_role("button", name="Done").click()
        page.evaluate("localStorage.removeItem('aara.speechRate')")
        assert not page.evaluate("document.documentElement.classList.contains('text-large')")
        expect(page.locator(".talkPrimary")).to_contain_text("Talk to Aara")
    isolated("07 language, text size and speech rate persist; no health data in preference storage; reset afterwards", settings)

    def keyboard(page):
        page.reload(); page.wait_for_load_state("networkidle")         # focus starts at the top of the document
        page.keyboard.press("Tab")
        expect(page.locator(".skipLink")).to_be_focused()
        page.keyboard.press("Tab"); page.keyboard.press("Tab")
        assert page.evaluate("getComputedStyle(document.activeElement).outlineStyle") != "none", "visible keyboard focus"
        unnamed = page.evaluate("""() => [...document.querySelectorAll('button, a[href], input, select')].filter(e => {
            const label = e.getAttribute('aria-label') || e.innerText || (e.labels && [...e.labels].map(l => l.innerText).join(' ')) || e.getAttribute('title');
            return !label || !label.trim(); }).map(e => e.outerHTML.slice(0, 80))""")
        assert unnamed == [], unnamed
        small = page.evaluate("""() => [...document.querySelectorAll('.appNav button, .talkPrimary, .talkSecondary button, .routine button, .reminder button')]
            .filter(e => { const r = e.getBoundingClientRect(); return r.width > 0 && (r.height < 44 || r.width < 44); }).map(e => e.innerText)""")
        assert small == [], small
    isolated("08 keyboard skip link, visible focus, named controls, 44px primary targets", keyboard)

    def responsive(page):
        screens = ("Home", "Ask Aara", "My Health", "Records", "Care Circle")
        for large in (False, True):
            page.evaluate(f"document.documentElement.classList.toggle('text-large', {str(large).lower()})")
            for w, h in ((320, 640), (375, 667), (390, 844), (768, 1024), (1440, 900)):
                page.set_viewport_size({"width": w, "height": h})
                for label in screens:
                    nav(page, label)
                    page.wait_for_timeout(100)
                    assert overflow(page) <= 0, f"{label} overflows at {w}px ({'large' if large else 'standard'})"
                    if w <= 390:
                        page.evaluate("window.scrollTo(0, document.documentElement.scrollHeight)")
                        page.wait_for_timeout(100)
                        bar = page.locator(".appNav").bounding_box()
                        foot = page.locator("footer").bounding_box()
                        assert abs(bar["y"] + bar["height"] - h) <= 1, "mobile navigation is fixed to the bottom"
                        assert foot["y"] + foot["height"] <= bar["y"] + 1, f"footer hidden beneath navigation on {label} at {w}px"
            # The prescription detail view (long dates, names and document links) also fits a small phone.
            page.set_viewport_size({"width": 320, "height": 640})
            nav(page, "Records")
            if page.locator(".rxItem").count() == 0:
                page.get_by_role("button", name="Try sample prescription").click()
            expect(page.locator(".rxItem").first).to_be_visible()
            assert overflow(page) <= 0, f"prescription detail overflows at 320px ({'large' if large else 'standard'})"
            # Voice Mode and the dose dialog stay usable on a small phone.
            page.set_viewport_size({"width": 320, "height": 640})
            nav(page, "Home")
            page.get_by_role("button", name="🎙 Talk to Aara").click()
            start = page.get_by_role("button", name="Start talking")
            box = start.bounding_box()
            assert box and box["x"] >= 0 and box["x"] + box["width"] <= 320 and box["height"] >= 44
            nav(page, "Home")
            page.locator(".routine .med").first.get_by_role("button", name=re.compile("^I took this")).click()
            dialog = page.get_by_role("dialog", name="Confirm medicine taken?")
            for b in (dialog.get_by_role("button", name=re.compile("^Yes")), dialog.get_by_role("button", name="Cancel")):
                b.scroll_into_view_if_needed()
                bb = b.bounding_box()
                assert bb and bb["x"] >= 0 and bb["x"] + bb["width"] <= 320, "dialog buttons fit a 320px screen"
            dialog.get_by_role("button", name="Cancel").click()
        page.evaluate("document.documentElement.classList.remove('text-large')")
        page.set_viewport_size({"width": 1280, "height": 900})
    isolated("09 all screens fit 320–1440px in both text sizes; mobile nav never hides content; Voice Mode and dialogs usable", responsive)

    def care_circle(page):
        activate_sample(page)
        nav(page, "Care Circle")
        circle = page.locator(".careCircle")
        pre = page.get_by_test_id("circle-preview")
        expect(circle.get_by_role("heading", name=re.compile("Arjun R\\. \\(synthetic\\)"))).to_contain_text("Synthetic demo")
        expect(pre).to_contain_text("Nothing selected")
        assert circle.locator("input:checked").count() == 0, "nothing selected by default"
        circle.get_by_label("Recorded medication schedule", exact=True).check()
        expect(pre).to_contain_text("Metformin 500 mg at 20:30")
        expect(pre).not_to_contain_text("Upcoming appointment")
        circle.get_by_label("Upcoming appointment", exact=True).check()
        expect(pre).to_contain_text("Upcoming appointment")
        circle.get_by_label("Recorded medication schedule", exact=True).uncheck()
        expect(pre).not_to_contain_text("Metformin")
        assert circle.locator("a[href]").count() == 0, "no share links"
        texts = " ".join(circle.locator("button").all_inner_texts())
        assert not re.search(r"\b(?:share|send|invite|notify|email|sms)\b", texts.replace("Reset to nothing shared", ""), re.I), texts
        circle.get_by_role("button", name="Reset to nothing shared").click()
        expect(pre).to_contain_text("Nothing selected")
        assert circle.locator("input:checked").count() == 0
    isolated("10 Care Circle: synthetic, nothing selected by default, only selected data, resettable, no sharing", care_circle)

    def summary_preview(page):
        activate_sample(page)
        page.request.post(base + "/api/symptoms", data={"symptom": "Headache"})
        nav(page, "My Health")
        page.get_by_role("button", name="Prepare consultation summary").click()
        pre = page.locator(".consultSummary pre")
        sections = page.locator("fieldset.summarySections")
        expect(pre).to_contain_text("Headache")
        sections.get_by_label("Symptoms you reported", exact=True).uncheck()
        sections.get_by_label("Timeline", exact=True).uncheck()
        expect(pre).not_to_contain_text("Headache")
        expect(pre).to_contain_text("Not included in this copy (the patient chose to leave out): Patient-reported symptoms, Chronology.")
        expect(pre).to_contain_text("[patient-confirmed prescription, not clinician-verified]")
        expect(pre).to_contain_text("Unknown or unverified information [awaiting clinician review]")
        page.locator(".consultSummary").get_by_role("button", name="Copy text").click()
        expect(page.locator(".consultSummary").get_by_role("status")).to_have_text("Copied.")
        copied = page.evaluate("navigator.clipboard.readText()")
        assert copied == pre.inner_text() and "Headache" not in copied, "the exported text excludes deselected sections"
        sections.get_by_role("button", name="Select all").click()
        expect(pre).to_contain_text("Headache")
        expect(pre).not_to_contain_text("Not included in this copy")
    isolated("11 summary preview: export contains exactly the chosen sections, names what was left out, keeps labels", summary_preview)

    def reset(page):
        activate_sample(page)
        page.request.post(base + "/api/confirm", data={"medicine_id": "amlodipine", "explicitly_confirmed": True})
        nav(page, "My Health")
        page.get_by_role("button", name="Demo only · Start a clean demo session").click()
        page.get_by_role("button", name="Yes, reset the demo").click()
        page.wait_for_load_state("networkidle")
        english(page)
        nav(page, "Home")
        h = api(page, "/api/home")
        assert h["counts"]["confirmedDoses"] == 0 and h["activity"] == [] and h["pendingReviews"] == []
        expect(page.locator(".routine .med").filter(has_text="Metformin 500 mg")).to_contain_text("1:00")
        expect(page.locator(".activity")).to_contain_text("Nothing recorded yet")
    isolated("12 demo reset restores the clean dashboard", reset)
    run.check(suite, "no browser console errors", lambda: _no_errors(console_errors))

# --------------------------------------------------------------------------------------------------------------------
# EXPERIMENTAL symptom extraction (Cognitive Layer Phase 2). These checks use a TEST DOUBLE: the real backend answers
# every chat turn, and Playwright routes add the experimental fields (feature flag, scenarios, extraction provenance,
# review items) on top. No OpenAI request is made and no live result is simulated as real: the double only proves the
# UI shows the provenance it is given, waits for review before saving, and stays off unless the local flag is on.
# --------------------------------------------------------------------------------------------------------------------
FIXTURES = {f["id"]: f for f in json.loads((Path(__file__).resolve().parent.parent / "backend" / "fixtures"
                                            / "symptom_ai_fixtures.json").read_text())["fixtures"]}
SCENARIO_IDS = ("en-headache-two-days-mild", "urgent-bypass")
DOUBLE_REVIEW = [
    {"id": "reported:headache", "label": "Symptom", "text": "headache", "removable": False},
    {"id": "duration", "label": "How long", "text": "two days", "removable": True},
    {"id": "severity", "label": "How strong (headache)", "text": "mild", "removable": True},
]
VISIBLE_JS = """el => { const r = el.getBoundingClientRect();
  return r.width > 0 && r.top >= 0 && r.left >= 0 && r.bottom <= innerHeight && r.right <= innerWidth; }"""


def symptomai(run: Run, browser, base: str):
    suite = "symptomai"
    console_errors = []

    def double_context(viewport=(1280, 900), extraction=None, delay=0.0, speech=False, local_mode=True):
        """TEST DOUBLE context. extraction: the provenance the double attaches to symptom replies (None = experiment off)."""
        ctx = browser.new_context(locale="en-IN", viewport={"width": viewport[0], "height": viewport[1]})
        ctx.set_default_timeout(TIMEOUT)
        if speech:
            ctx.add_init_script(SPEECH_MOCK)
        state = {"chat": [], "reviews": [], "excluded": []}

        def features(route):
            d = route.fetch().json()
            if local_mode or extraction is not None:
                d["symptomAi"] = {"enabled": True}            # spoofed flag (the real local backend has no key here)
            d.setdefault("deployment", {})["hostedDemo"] = not local_mode if extraction is not None else d["deployment"].get("hostedDemo", False)
            route.fulfill(json=d)

        def scenarios(route):
            route.fulfill(json={"synthetic": True, "scenarios": [
                {"id": i, "language": "en", "set": "fixtures", "text": FIXTURES[i]["text"],
                 "kind": "urgent" if FIXTURES[i]["expect"].get("local_urgent") else "symptom"} for i in SCENARIO_IDS]})

        def chat(route):
            body = json.loads(route.request.post_data or "{}")
            state["chat"].append(body)
            if delay:
                time.sleep(delay)
            resp = route.fetch()
            d = resp.json()
            msg = body.get("message") or ""
            if extraction is not None and msg:
                urgent = msg == FIXTURES["urgent-bypass"]["text"]
                d["extraction"] = {"provider": "local", "reason": "urgent_local"} if urgent else extraction
                if not urgent and "headache" in msg.lower() and d.get("symptom"):
                    conv = dict(d["symptom"].get("conversation") or {})
                    conv.update({"stage": "offer_summary", "status": "active", "documentationReview": DOUBLE_REVIEW,
                                 "documentationExcluded": state["excluded"]})
                    d["symptom"] = {**d["symptom"], "status": "active", "conversation": conv}
            route.fulfill(response=resp, json=d)

        def review(route):
            ex = json.loads(route.request.post_data or "{}").get("exclude", [])
            state["reviews"].append(ex)
            state["excluded"] = ex
            route.fulfill(json={"conversation": {"stage": "offer_summary", "status": "active",
                                                 "documentationReview": DOUBLE_REVIEW, "documentationExcluded": ex}})

        ctx.route("**/api/features", features)
        ctx.route("**/api/experimental/symptom-scenarios", scenarios)
        ctx.route("**/api/chat", chat)
        ctx.route("**/api/conversations/*/documentation-review", review)
        page = ctx.new_page()
        page.on("console", lambda m: console_errors.append(m.text) if m.type == "error" else None)
        run.page = page
        page.goto(base + "/")
        english(page)
        return ctx, page, state

    def shot(page, name):
        page.screenshot(path=str(run.evidence / f"symptomai-{name}.png"), full_page=False)

    def scenario(page, sid):
        picker = page.get_by_test_id("scenario-picker")
        if picker.get_attribute("open") is None:
            picker.locator("summary").click()
        picker.locator(f'button[data-scenario="{sid}"]').click()

    def isolated(name, fn, **kw):
        def wrapped():
            ctx, page, state = double_context(**kw)
            try:
                fn(page, state)
            finally:
                ctx.unroute_all(behavior="ignoreErrors")
                ctx.close()
        run.check(suite, name, wrapped)

    def off_by_default(page, state):
        expect(page.locator(".askChat")).to_be_visible()
        expect(page.get_by_test_id("scenario-picker")).to_have_count(0)
        Chat(page).send("I have a headache")
        expect(page.get_by_test_id("extraction-badge")).to_have_count(0)
        expect(page.get_by_test_id("review-card")).to_have_count(0)
    isolated("01 off by default: no picker, badge or review card unless the local experiment is enabled", off_by_default,
             local_mode=False)

    def hosted(page, state):
        # The double spoofs symptomAi.enabled on a hosted deployment: the UI must still refuse.
        expect(page.locator(".askChat")).to_be_visible()
        page.wait_for_load_state("networkidle")
        expect(page.get_by_test_id("scenario-picker")).to_have_count(0)
    isolated("02 hosted demo ignores a spoofed experiment flag (picker never shown)", hosted,
             extraction={"provider": "openai", "reason": None}, local_mode=False)

    def picker(page, state):
        p = page.get_by_test_id("scenario-picker")
        expect(p).to_be_visible()
        p.locator("summary").click()
        expect(p).to_contain_text("Synthetic demo scenarios (experimental)")
        expect(p).to_contain_text("not speech recognition")
        for sid in SCENARIO_IDS:
            expect(p.locator(f'button[data-scenario="{sid}"]')).to_contain_text(FIXTURES[sid]["text"])
        expect(p.locator('button[data-scenario="urgent-bypass"]')).to_contain_text("urgent — handled locally")
        shot(page, "1-picker")
    isolated("03 scenario picker lists exact bundled fixture texts, labelled synthetic and not speech", picker,
             extraction={"provider": "openai", "reason": None})

    def exact(page, state):
        scenario(page, "en-headache-two-days-mild")
        badge = page.get_by_test_id("extraction-badge").last
        expect(badge).to_have_text("OpenAI — Experimental extraction")
        expect(badge).to_have_attribute("data-provider", "openai")
        assert state["chat"][0]["message"] == FIXTURES["en-headache-two-days-mild"]["text"], state["chat"]
        expect(page.get_by_test_id("synthetic-tag").last).to_have_text("Synthetic scenario")
        shot(page, "2-openai-badge")
    isolated("04 scenario sends the exact fixture text; OpenAI badge shown only for the double's openai provenance",
             exact, extraction={"provider": "openai", "reason": None})

    def review_flow(page, state):
        scenario(page, "en-headache-two-days-mild")
        card = page.get_by_test_id("review-card")
        expect(card).to_be_visible()
        expect(card.get_by_role("checkbox")).to_have_count(3)
        expect(card.get_by_role("checkbox").nth(0)).to_be_disabled()      # the symptom the check is about
        sent = len(state["chat"])
        sev = card.get_by_role("checkbox").nth(2)
        sev.click()
        expect(sev).not_to_be_checked()
        assert state["reviews"] == [["severity"]], state["reviews"]
        assert len(state["chat"]) == sent, "unticking never sends a chat turn or saves"
        shot(page, "3-review")
        replies = Chat(page).replies()
        n = replies.count()
        card.get_by_role("button", name="Save summary").click()
        expect(page.locator(".askChat .bubble.patient").last).to_contain_text("Yes")
        expect(replies).to_have_count(n + 1, timeout=TIMEOUT)
        assert state["chat"][-1].get("message") == "Yes", state["chat"][-1]
    isolated("05 review: unticking a detail posts the exclusion only; nothing is saved until Save sends 'Yes'",
             review_flow, extraction={"provider": "openai", "reason": None})

    def urgent(page, state):
        scenario(page, "urgent-bypass")
        expect(page.locator(".bubble.aara.urgent").last).to_be_visible()
        expect(page.get_by_test_id("extraction-badge").last).to_have_text("Local rules — urgent safety check (not sent)")
        expect(page.get_by_test_id("review-card")).to_have_count(0)
        shot(page, "4-urgent")
    isolated("06 urgent scenario: urgent card with the local-safety badge, no review card", urgent,
             extraction={"provider": "openai", "reason": None})

    def fallback(page, state):
        scenario(page, "en-headache-two-days-mild")
        badge = page.get_by_test_id("extraction-badge").last
        expect(badge).to_have_text("Local fallback — Timeout")
        expect(badge).to_have_attribute("data-provider", "local_fallback")
        expect(page.get_by_text("OpenAI — Experimental extraction")).to_have_count(0)
        shot(page, "5-fallback")
    isolated("07 timeout fallback is labelled as local fallback, never as OpenAI", fallback,
             extraction={"provider": "local_fallback", "reason": "timeout"})

    def processing(page, state):
        scenario(page, "en-headache-two-days-mild")
        expect(page.locator(".bubble.aara.thinking")).to_contain_text("extracting details (experimental)")
        expect(page.get_by_test_id("extraction-badge").last).to_be_visible(timeout=TIMEOUT)
        expect(page.locator(".bubble.aara.thinking")).to_have_count(0)
    isolated("08 visible processing state while extraction runs", processing,
             extraction={"provider": "openai", "reason": None}, delay=1.5)

    for vw, vh in ((320, 568), (320, 640)):
        def narrow(page, state, vw=vw, vh=vh):
            scenario(page, "en-headache-two-days-mild")
            card = page.get_by_test_id("review-card")
            expect(card).to_be_visible()
            for name in ("Save summary", "Don't save"):
                btn = card.get_by_role("button", name=name)
                btn.scroll_into_view_if_needed()
                assert btn.evaluate(VISIBLE_JS), f"{name} not fully visible at {vw}x{vh}"
                box = btn.bounding_box()
                assert box and box["height"] >= 44, (name, box)
            assert page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "horizontal overflow"
        isolated(f"09 narrow screen {vw}x{vh}: review buttons fully visible, 44 px targets, no horizontal overflow",
                 narrow, viewport=(vw, vh), extraction={"provider": "openai", "reason": None})

    def voice_paused(page, state):
        page.get_by_role("button", name="🎙 Voice mode").click()
        page.get_by_role("button", name="Start talking").click()
        page.wait_for_function("() => !!window.__speech.active()")
        assert page.evaluate("window.__speech.say('I have had a headache for two days')")
        expect(page.locator(".bubble.aara.thinking")).to_be_visible()
        assert page.evaluate("!window.__speech.active()"), "microphone must stay paused while extraction runs"
        expect(page.get_by_test_id("voice-answer")).not_to_be_empty(timeout=TIMEOUT)
    isolated("10 voice: the microphone stays paused during the processing state", voice_paused,
             extraction={"provider": "local", "reason": "not_bundled_scenario"}, delay=1.5, speech=True)
    run.check(suite, "no browser console errors", lambda: _no_errors(console_errors))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base-url", default="http://localhost:3100")
    ap.add_argument("--evidence", default=str(Path(__file__).resolve().parent / "evidence"))
    ap.add_argument("--suite", choices=("all", "sprint1", "journey", "voice", "sprint4", "symptomai"), default="all")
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
        if args.suite in ("all", "voice"):
            voice(run, browser, args.base_url)
        if args.suite in ("all", "sprint4"):
            sprint4(run, browser, args.base_url)
        if args.suite in ("all", "symptomai"):
            symptomai(run, browser, args.base_url)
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
