"""AI provider abstraction for Aara.

LocalAIProvider is the default and needs no key. GeminiAIProvider is OPTIONAL, disabled by default,
and may only be used for allowlisted NON-CLINICAL tasks (app help, navigation, greetings) on text that
the orchestrator has already screened as free of health information. All medical and patient-record
questions are answered by Aara's deterministic local engine, never by an external model.

Google's Gemini API terms prohibit use "in clinical practice, to provide medical advice", and content
sent to unpaid tiers may be used to improve Google's products — another reason no health data is sent.

Configuration (all optional, server-side only):
  AARA_AI_PROVIDER=local|gemini          default: local
  GEMINI_API_KEY=...                     required only for gemini; never logged or returned
  AARA_GEMINI_MODEL=gemini-3.5-flash-lite
  AARA_AI_TIMEOUT_SECONDS=6              clamped to 1..30
  AARA_HOSTED_ALLOW_EXTERNAL_AI=1        hosted public demo: external AI stays off unless this is also set
"""
from __future__ import annotations

import json
import logging
import os
import re
from abc import ABC, abstractmethod
from dataclasses import dataclass
from typing import Optional

logger = logging.getLogger("aara.ai")

ALLOWED_TASKS = ("app_help", "navigation", "greeting")
NAV_TARGETS = ("today", "prescriptions", "profile")
DEFAULT_GEMINI_MODEL = "gemini-3.5-flash-lite"
DEFAULT_TIMEOUT_SECONDS = 6.0
MAX_ANSWER_CHARS = 500


@dataclass
class ProviderRequest:
    """Only an allowlisted canonical task id and a language code. User text is NEVER part of a provider request,
    so nothing the patient types (health information or prompt-injection attempts) can reach an external model."""
    task: str            # one of ALLOWED_TASKS
    language: str        # "ta" | "hi" | "en"


@dataclass
class ProviderResult:
    answer: str
    navigate: Optional[str]   # one of NAV_TARGETS or None
    provider: str


class ProviderError(Exception):
    """Safe, detail-free provider failure. `kind` is one of:
    not_configured, timeout, rate_limited, unavailable, invalid_response, refused_task."""

    def __init__(self, kind: str):
        super().__init__(kind)
        self.kind = kind


class BaseAIProvider(ABC):
    name = "base"

    @abstractmethod
    def generate(self, request: ProviderRequest) -> ProviderResult:
        ...

    def _check_task(self, request: ProviderRequest) -> None:
        if request.task not in ALLOWED_TASKS:
            raise ProviderError("refused_task")


# --------------------------------------------------------------------------
# Local provider (default): deterministic, no network, no key
# --------------------------------------------------------------------------

_LOCAL = {
    "greeting": {
        "en": "Hello! I'm Aara. You can ask about your medicines, your health record or your appointments, or tell me how you feel.",
        "hi": "नमस्ते! मैं आरा हूँ। आप अपनी दवाइयों, अपने स्वास्थ्य रिकॉर्ड या अपॉइंटमेंट के बारे में पूछ सकती हैं, या बता सकती हैं कि आप कैसा महसूस कर रही हैं।",
        "ta": "வணக்கம்! நான் ஆரா. உங்கள் மருந்துகள், உடல்நலப் பதிவு அல்லது சந்திப்புகள் பற்றி கேட்கலாம், அல்லது உங்கள் உடல்நிலையைச் சொல்லலாம்.",
    },
    "app_help": {
        "en": "Here's what I can do: tell you your next medicine and today's schedule, explain what changed in your medicines, answer questions from your health record, help you note symptoms for your doctor, and prepare a summary. Tap the microphone or type a question.",
        "hi": "मैं ये कर सकती हूँ: आपकी अगली दवाई और आज की दवा-सूची बताना, दवाइयों में क्या बदला यह बताना, आपके स्वास्थ्य रिकॉर्ड से जवाब देना, डॉक्टर के लिए लक्षण दर्ज करने में मदद करना और सारांश तैयार करना। माइक दबाइए या सवाल लिखिए।",
        "ta": "நான் செய்யக்கூடியவை: உங்கள் அடுத்த மருந்தும் இன்றைய அட்டவணையும் சொல்லுதல், மருந்துகளில் என்ன மாறியது என்று விளக்குதல், உங்கள் உடல்நலப் பதிவிலிருந்து பதில் சொல்லுதல், மருத்துவருக்காக அறிகுறிகளைப் பதிவு செய்ய உதவுதல், சுருக்கம் தயாரித்தல். மைக்கைத் தட்டவும் அல்லது கேள்வியைத் தட்டச்சு செய்யவும்.",
    },
    "navigation": {
        "en": "Opening {screen}.", "hi": "{screen} खोल रही हूँ।", "ta": "{screen} திறக்கிறேன்.",
    },
}
_SCREEN_NAMES = {
    "today": {"en": "Today", "hi": "आज", "ta": "இன்று"},
    "prescriptions": {"en": "Prescriptions", "hi": "पर्चे", "ta": "மருந்துச்சீட்டுகள்"},
    "profile": {"en": "Health Profile", "hi": "स्वास्थ्य प्रोफ़ाइल", "ta": "உடல்நல சுயவிவரம்"},
}


def screen_name(target: str, lang: str) -> str:
    return _SCREEN_NAMES[target][lang]


class LocalAIProvider(BaseAIProvider):
    name = "local"

    def generate(self, request: ProviderRequest, navigate: Optional[str] = None) -> ProviderResult:
        self._check_task(request)
        lang = request.language if request.language in ("en", "hi", "ta") else "en"
        text = _LOCAL[request.task][lang]
        if request.task == "navigation" and navigate in NAV_TARGETS:
            text = text.format(screen=screen_name(navigate, lang))
        elif request.task == "navigation":
            text = _LOCAL["app_help"][lang]
        return ProviderResult(answer=text, navigate=navigate if navigate in NAV_TARGETS else None, provider=self.name)


# --------------------------------------------------------------------------
# Gemini provider (optional, non-clinical tasks only)
# --------------------------------------------------------------------------

SYSTEM_INSTRUCTION = (
    "You are the in-app guide of Aara, a synthetic demo health-companion app. You ONLY help people use the app: "
    "greet them, explain features, and say which screen to open. Screens: today (medicines and Ask Aara), "
    "prescriptions (review a synthetic demo prescription), profile (health profile). "
    "Never give medical, medication, dosage, diagnostic or emergency advice; never mention medicine names, doses or "
    "symptoms; never claim to know the user's data. You receive only a task identifier (greeting or app_help) and a "
    "language, never the user's words. Reply in the requested language in at most two short sentences."
)
RESPONSE_SCHEMA = {
    "type": "object",
    "properties": {
        "answer": {"type": "string"},
        "navigate": {"type": "string", "enum": [*NAV_TARGETS, "none"]},
    },
    "required": ["answer", "navigate"],
}
_LANG_NAMES = {"en": "English", "hi": "Hindi", "ta": "Tamil"}

# Output screen: an external answer must not contain clinical content, links or code.
_OUTPUT_FORBIDDEN = re.compile(
    r"\b(?:mg|mcg|dose|dosage|tablet|pill|medicine|medication|diagnos\w*|prescrib\w*|symptom\w*|emergency|108|112|"
    r"metformin|amlodipine|atorvastatin|insulin|aspirin|paracetamol)\b|https?://|```|<script|"
    r"मिलीग्राम|दवा|गोली|खुराक|लक्षण|மருந்து|மாத்திரை|அறிகுறி|மில்லிகிராம்",
    re.IGNORECASE,
)


def validate_external_output(raw: str) -> tuple[str, Optional[str]]:
    """Parse and validate an external model reply; raises ProviderError('invalid_response') on any problem."""
    try:
        data = json.loads(raw)
    except (TypeError, ValueError):
        raise ProviderError("invalid_response")
    if not isinstance(data, dict) or set(data) - {"answer", "navigate"}:
        raise ProviderError("invalid_response")
    answer, navigate = data.get("answer"), data.get("navigate", "none")
    if not isinstance(answer, str) or not answer.strip() or len(answer) > MAX_ANSWER_CHARS:
        raise ProviderError("invalid_response")
    if navigate not in (*NAV_TARGETS, "none"):
        raise ProviderError("invalid_response")
    if _OUTPUT_FORBIDDEN.search(answer):
        raise ProviderError("invalid_response")
    return answer.strip(), None if navigate == "none" else navigate


class GeminiAIProvider(BaseAIProvider):
    name = "gemini"

    def __init__(self, api_key: str, model: str = DEFAULT_GEMINI_MODEL, timeout_seconds: float = DEFAULT_TIMEOUT_SECONDS,
                 client=None):
        if not api_key:
            raise ProviderError("not_configured")
        self._api_key = api_key
        self.model = model
        self.timeout_seconds = timeout_seconds
        self._client = client  # injectable for tests

    def __repr__(self) -> str:  # never reveal the key
        return f"GeminiAIProvider(model={self.model!r}, timeout={self.timeout_seconds}s)"

    def _get_client(self):
        if self._client is None:
            try:
                from google import genai            # lazy: startup never depends on the SDK
                from google.genai import types
            except ImportError:
                raise ProviderError("not_configured")
            self._client = genai.Client(api_key=self._api_key,
                                        http_options=types.HttpOptions(timeout=int(self.timeout_seconds * 1000)))
        return self._client

    def generate(self, request: ProviderRequest) -> ProviderResult:
        self._check_task(request)
        client = self._get_client()
        # Canonical, allowlisted inputs only: no user text, no patient data, no conversation history.
        prompt = f"task={request.task}; language={_LANG_NAMES.get(request.language, 'English')}"
        config = {"system_instruction": SYSTEM_INSTRUCTION, "temperature": 0.2, "max_output_tokens": 256,
                  "response_mime_type": "application/json", "response_json_schema": RESPONSE_SCHEMA}
        try:
            response = client.models.generate_content(model=self.model, contents=prompt, config=config)
        except Exception as exc:  # map every SDK/network failure to a detail-free kind
            raise ProviderError(_classify_exception(exc)) from None
        answer, navigate = validate_external_output(getattr(response, "text", None))
        return ProviderResult(answer=answer, navigate=navigate, provider=self.name)


def _classify_exception(exc: Exception) -> str:
    code = getattr(exc, "code", None) or getattr(exc, "status_code", None)
    if code == 429:
        return "rate_limited"
    name = type(exc).__name__.lower()
    if isinstance(exc, TimeoutError) or "timeout" in name or "timed out" in str(exc).lower():
        return "timeout"
    return "unavailable"


# --------------------------------------------------------------------------
# Factory
# --------------------------------------------------------------------------

@dataclass
class ProviderStatus:
    requested: str
    active: str
    configured: bool
    model: Optional[str]
    reason: Optional[str]


class AIProviderFactory:
    @staticmethod
    def settings(env=None, hosted: bool = False) -> ProviderStatus:
        env = os.environ if env is None else env
        requested = (env.get("AARA_AI_PROVIDER") or "local").strip().lower()
        key_set = bool((env.get("GEMINI_API_KEY") or "").strip())
        model = (env.get("AARA_GEMINI_MODEL") or DEFAULT_GEMINI_MODEL).strip()
        if requested != "gemini":
            return ProviderStatus("local", "local", key_set, None, None)
        if not key_set:
            return ProviderStatus("gemini", "local", False, model, "GEMINI_API_KEY not set")
        if hosted and (env.get("AARA_HOSTED_ALLOW_EXTERNAL_AI") or "").strip() != "1":
            return ProviderStatus("gemini", "local", True, model, "external AI is not enabled on the public demo")
        return ProviderStatus("gemini", "gemini", True, model, None)

    @staticmethod
    def timeout(env=None) -> float:
        env = os.environ if env is None else env
        try:
            value = float(env.get("AARA_AI_TIMEOUT_SECONDS") or DEFAULT_TIMEOUT_SECONDS)
        except ValueError:
            value = DEFAULT_TIMEOUT_SECONDS
        return min(30.0, max(1.0, value))

    @classmethod
    def create(cls, env=None, hosted: bool = False) -> BaseAIProvider:
        """The provider for allowlisted non-clinical tasks. Local unless Gemini is explicitly and fully configured."""
        env = os.environ if env is None else env
        status = cls.settings(env, hosted)
        if status.active == "gemini":
            return GeminiAIProvider(env["GEMINI_API_KEY"].strip(), status.model, cls.timeout(env))
        return LocalAIProvider()
