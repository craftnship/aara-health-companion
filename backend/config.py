"""Runtime configuration for Aara.

Every demo feature runs with NO environment variables and NO API keys.
Optional integrations are listed here so the API can report, per feature,
whether credentials are configured. Secret values are never returned,
logged or sent to the browser: only a configured/not-configured flag.
"""
import os

# Optional external AI (Gemini). Disabled by default; when enabled it is used ONLY for app help and greetings on
# text screened as non-clinical. Medical and patient-record questions always use Aara's built-in rules.
OPTIONAL_INTEGRATIONS = {
    "ai_language_assistant": {
        "env": "GEMINI_API_KEY",
        "label": "Optional Gemini app guide (app help and greetings only)",
        "missing": ("Not configured (GEMINI_API_KEY not set) and not required. Gemini is optional and only ever used for "
                    "app-help text; medication answers and symptom conversations use Aara's built-in rules and work without any API key."),
        "configured_inactive": ("GEMINI_API_KEY is set but Gemini is not enabled ({reason}). Aara's built-in rules answer everything, "
                                "and no health information is ever sent to Gemini."),
        "active": ("Enabled for app help and greetings only. Health, medication and symptom questions always use Aara's built-in "
                   "rules; no health information is sent to Gemini."),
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


def feature_status(provider_status=None) -> dict:
    """Per-feature availability. `provider_status` is ai_providers.ProviderStatus; key values are never included."""
    features = {name: {"available": True, "requiresCredentials": False, "message": text}
                for name, text in BUILT_IN_FEATURES.items()}
    spec = OPTIONAL_INTEGRATIONS["ai_language_assistant"]
    configured = _is_set(spec["env"])
    active = bool(provider_status and provider_status.active == "gemini")
    if active:
        message = spec["active"]
    elif configured:
        reason = (provider_status.reason if provider_status and provider_status.reason else "set AARA_AI_PROVIDER=gemini to enable")
        message = spec["configured_inactive"].format(reason=reason)
    else:
        message = spec["missing"]
    features["ai_language_assistant"] = {"available": active, "optional": True, "requiresCredentials": True,
                                         "credentialsConfigured": configured, "label": spec["label"], "message": message}
    return features


def startup_summary() -> str:
    """One log line describing the mode; names env vars only, never their values."""
    parts = [f"{spec['env']}={'set' if _is_set(spec['env']) else 'not set'}" for spec in OPTIONAL_INTEGRATIONS.values()]
    parts.append(f"AARA_AI_PROVIDER={(os.getenv('AARA_AI_PROVIDER') or 'local').strip().lower() or 'local'}")
    return "Aara starting in no-key synthetic demo mode; optional integrations: " + (", ".join(parts) or "none")
