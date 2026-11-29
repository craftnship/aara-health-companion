"""Runtime configuration for Aara.

Every demo feature runs with NO environment variables and NO API keys.
Optional integrations are listed here so the API can report, per feature,
whether credentials are configured. Secret values are never returned,
logged or sent to the browser: only a configured/not-configured flag.
"""
import os

# Reserved for a possible future server-side integration. No Gemini/AI feature is implemented in this
# build, so a key never enables anything; it is only reported as present or absent.
OPTIONAL_INTEGRATIONS = {
    "ai_language_assistant": {
        "env": "GEMINI_API_KEY",
        "label": "Optional AI integration (not included in this demo build)",
        "missing": ("Not configured (GEMINI_API_KEY not set) and not required. This build has no Gemini or other AI "
                    "feature: medication answers and symptom conversations use Aara's built-in rules and work without any API key."),
        "configured": ("GEMINI_API_KEY is set, but this build has no Gemini or other AI feature and makes no external AI calls; "
                       "built-in rules are used for all answers and all safety checks."),
    },
}

# Always-available demo features (no credentials, no external network).
BUILT_IN_FEATURES = {
    "medication_schedule": "Verified synthetic medication schedule with friendly Tamil and English answers.",
    "symptom_conversation": "Rule-based multi-turn symptom conversation with emergency warning-sign checks (not clinically validated).",
    "dose_confirmation": "Explicit, button-based dose confirmation stored in SQLite.",
    "speech": "Browser Web Speech API for voice input and output (availability depends on the browser and device).",
}


def _is_set(name: str) -> bool:
    return bool(os.getenv(name, "").strip())


def feature_status() -> dict:
    features = {name: {"available": True, "requiresCredentials": False, "message": text}
                for name, text in BUILT_IN_FEATURES.items()}
    for name, spec in OPTIONAL_INTEGRATIONS.items():
        configured = _is_set(spec["env"])
        features[name] = {"available": False, "optional": True, "requiresCredentials": True, "credentialsConfigured": configured,
                          "label": spec["label"], "message": spec["configured" if configured else "missing"]}
    return features


def startup_summary() -> str:
    """One log line describing the mode; names env vars only, never their values."""
    parts = [f"{spec['env']}={'set' if _is_set(spec['env']) else 'not set'}" for spec in OPTIONAL_INTEGRATIONS.values()]
    return "Aara starting in no-key synthetic demo mode; optional integrations: " + (", ".join(parts) or "none")
