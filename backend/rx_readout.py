"""Spoken / displayed read-out of a prescription under review (Sprint 3 voice assistance).

Reads only stored records (prescriptions.detail()). It never applies, confirms or completes anything:
- extracted lines are described as "read from the document, not confirmed";
- patient corrections are named as such;
- missing or uncertain fields are stated as missing — no value is ever suggested for them;
- an activated prescription is described as "confirmed by you", never as clinician-verified.
"""
from __future__ import annotations

KINDS = ("read", "changes", "fields", "next")

T = {
    "en": {
        "none": "There is no prescription to review yet. You can try the sample prescription on the Prescriptions screen.",
        "head_draft": "{title}{dated}. It is a draft under review: nothing on it is in your medicine schedule yet.",
        "head_active": "{title}{dated}. You confirmed it on {when}. Your confirmation is not clinician verification.",
        "head_rejected": "{title}{dated}. You rejected it, so it made no changes.",
        "dated": ", dated {date}",
        "line": "Line {n}: {name}{strength}.",
        "values": " {label}: {values}.",
        "label_extracted": "Read from the document, not yet confirmed",
        "label_entered": "Typed in by you",
        "label_demo": "Demo line",
        "corrected": " You corrected: {fields}.",
        "missing": " Missing: {fields}. Aara will not guess these. Check the original document or your clinician, or reject this line.",
        "decision": {"pending": " Waiting for your decision.", "accepted": " You accepted it.", "rejected": " You rejected it."},
        "flag": {"timing_illegible": " The timing is printed as not legible.", "multiple_times": " More than one time is printed.",
                 "frequency_time_conflict": " The frequency and the printed time do not match.",
                 "identity_uncertain": " Aara is not sure which of your medicines this is.", "unreadable_time": " A printed time could not be read."},
        "fields_none": "No line needs extra review right now.",
        "changes_head": "Compared with your current schedule:",
        "kind": {"new": "would be added", "changed_timing": "time would change", "changed_strength": "strength would change",
                 "changed_dose": "dose would change", "changed_instructions": "instructions would change", "changed_frequency": "frequency would change",
                 "changed_name": "name would change", "unchanged": "no change", "discontinuation": "the document says to stop it",
                 "conflicting_information": "conflicting information", "requires_clarification": "needs clarification",
                 "awaiting_decision": "waiting for your decision"},
        "applied": "These changes were applied when you confirmed: {names}.",
        "omitted": "Medicines not on this prescription stay in your schedule.",
        "confirm_hint": "To apply changes, review every line on the Prescriptions screen and use the confirmation buttons. Voice cannot confirm a prescription.",
        "end": "That was the last line.",
        "fields": {"name": "medicine name", "strength": "strength", "time": "time", "instruction": "instructions", "dose": "dose",
                   "frequency": "how often", "duration": "duration", "timing": "timing", "route": "route", "formulation": "form", "generic_name": "generic name"},
    },
    "hi": {
        "none": "अभी जाँचने के लिए कोई पर्चा नहीं है। पर्चे वाले हिस्से में नमूना पर्चा आज़मा सकती हैं।",
        "head_draft": "{title}{dated}। यह जाँच के लिए ड्राफ़्ट है: इसकी कोई बात अभी आपकी दवा-सूची में नहीं है।",
        "head_active": "{title}{dated}। आपने {when} को इसकी पुष्टि की। आपकी पुष्टि डॉक्टर द्वारा सत्यापन नहीं है।",
        "head_rejected": "{title}{dated}। आपने इसे अस्वीकार किया, इसलिए कोई बदलाव नहीं हुआ।",
        "dated": ", दिनांक {date}",
        "line": "लाइन {n}: {name}{strength}।",
        "values": " {label}: {values}।",
        "label_extracted": "दस्तावेज़ से पढ़ा गया, अभी पुष्टि नहीं हुई",
        "label_entered": "आपने लिखा",
        "label_demo": "डेमो लाइन",
        "corrected": " आपने सुधारा: {fields}।",
        "missing": " जानकारी नहीं: {fields}। आरा इसका अंदाज़ा नहीं लगाएगी। मूल दस्तावेज़ या अपने डॉक्टर से पूछिए, या यह लाइन अस्वीकार कीजिए।",
        "decision": {"pending": " आपके फ़ैसले का इंतज़ार है।", "accepted": " आपने इसे स्वीकार किया।", "rejected": " आपने इसे अस्वीकार किया।"},
        "flag": {"timing_illegible": " समय पढ़ने लायक नहीं छपा है।", "multiple_times": " एक से ज़्यादा समय छपे हैं।",
                 "frequency_time_conflict": " कितनी बार और छपा समय मेल नहीं खाते।",
                 "identity_uncertain": " आरा को पक्का नहीं पता कि यह आपकी कौन-सी दवा है।", "unreadable_time": " एक छपा समय पढ़ा नहीं जा सका।"},
        "fields_none": "अभी किसी लाइन को अलग से जाँचने की ज़रूरत नहीं है।",
        "changes_head": "आपकी मौजूदा दवा-सूची से तुलना:",
        "kind": {"new": "जोड़ी जाएगी", "changed_timing": "समय बदलेगा", "changed_strength": "ताक़त बदलेगी", "changed_dose": "खुराक बदलेगी",
                 "changed_instructions": "निर्देश बदलेंगे", "changed_frequency": "कितनी बार बदलेगा", "changed_name": "नाम बदलेगा", "unchanged": "कोई बदलाव नहीं",
                 "discontinuation": "दस्तावेज़ में बंद करने को लिखा है", "conflicting_information": "आपस में टकराती जानकारी",
                 "requires_clarification": "स्पष्टीकरण चाहिए", "awaiting_decision": "आपके फ़ैसले का इंतज़ार"},
        "applied": "आपकी पुष्टि पर ये बदलाव लागू हुए: {names}।",
        "omitted": "जो दवाइयाँ इस पर्चे में नहीं हैं, वे आपकी सूची में बनी रहेंगी।",
        "confirm_hint": "बदलाव लागू करने के लिए पर्चे वाले हिस्से में हर लाइन जाँचिए और पुष्टि के बटन इस्तेमाल कीजिए। आवाज़ से पर्चे की पुष्टि नहीं हो सकती।",
        "end": "यह आख़िरी लाइन थी।",
        "fields": {"name": "दवा का नाम", "strength": "ताक़त", "time": "समय", "instruction": "निर्देश", "dose": "खुराक", "frequency": "कितनी बार",
                   "duration": "अवधि", "timing": "समय", "route": "कैसे लेनी है", "formulation": "रूप", "generic_name": "जेनेरिक नाम"},
    },
    "ta": {
        "none": "சரிபார்க்க இன்னும் மருந்துச்சீட்டு இல்லை. மருந்துச்சீட்டுகள் பகுதியில் மாதிரி மருந்துச்சீட்டை முயற்சி செய்யலாம்.",
        "head_draft": "{title}{dated}. இது சரிபார்ப்பில் உள்ள வரைவு: இதில் உள்ள எதுவும் இன்னும் உங்கள் மருந்து அட்டவணையில் இல்லை.",
        "head_active": "{title}{dated}. நீங்கள் {when} அன்று உறுதிப்படுத்தினீர்கள். உங்கள் உறுதிப்படுத்தல் மருத்துவர் சரிபார்ப்பு அல்ல.",
        "head_rejected": "{title}{dated}. நீங்கள் இதை நிராகரித்தீர்கள்; எந்த மாற்றமும் செய்யப்படவில்லை.",
        "dated": ", தேதி {date}",
        "line": "வரி {n}: {name}{strength}.",
        "values": " {label}: {values}.",
        "label_extracted": "ஆவணத்திலிருந்து படிக்கப்பட்டது, இன்னும் உறுதிப்படுத்தப்படவில்லை",
        "label_entered": "நீங்கள் உள்ளிட்டது",
        "label_demo": "டெமோ வரி",
        "corrected": " நீங்கள் திருத்தியவை: {fields}.",
        "missing": " இல்லாத தகவல்: {fields}. ஆரா இதை ஊகிக்காது. மூல ஆவணத்தையோ உங்கள் மருத்துவரையோ கேளுங்கள், அல்லது இந்த வரியை நிராகரியுங்கள்.",
        "decision": {"pending": " உங்கள் முடிவுக்குக் காத்திருக்கிறது.", "accepted": " நீங்கள் ஏற்றீர்கள்.", "rejected": " நீங்கள் நிராகரித்தீர்கள்."},
        "flag": {"timing_illegible": " நேரம் படிக்க முடியாதபடி அச்சிடப்பட்டுள்ளது.", "multiple_times": " ஒன்றுக்கு மேற்பட்ட நேரங்கள் அச்சிடப்பட்டுள்ளன.",
                 "frequency_time_conflict": " எத்தனை முறை என்பதும் அச்சிடப்பட்ட நேரமும் பொருந்தவில்லை.",
                 "identity_uncertain": " இது உங்கள் எந்த மருந்து என்று ஆராவுக்கு உறுதியாகத் தெரியவில்லை.", "unreadable_time": " அச்சிடப்பட்ட ஒரு நேரத்தைப் படிக்க முடியவில்லை."},
        "fields_none": "இப்போது எந்த வரிக்கும் கூடுதல் சரிபார்ப்பு தேவையில்லை.",
        "changes_head": "உங்கள் தற்போதைய அட்டவணையுடன் ஒப்பிடும்போது:",
        "kind": {"new": "சேர்க்கப்படும்", "changed_timing": "நேரம் மாறும்", "changed_strength": "அளவு மாறும்", "changed_dose": "ஒரு முறை அளவு மாறும்",
                 "changed_instructions": "வழிமுறைகள் மாறும்", "changed_frequency": "எத்தனை முறை மாறும்", "changed_name": "பெயர் மாறும்", "unchanged": "மாற்றம் இல்லை",
                 "discontinuation": "நிறுத்தும்படி ஆவணத்தில் உள்ளது", "conflicting_information": "முரண்படும் தகவல்", "requires_clarification": "தெளிவு தேவை",
                 "awaiting_decision": "உங்கள் முடிவுக்குக் காத்திருக்கிறது"},
        "applied": "நீங்கள் உறுதிப்படுத்தியபோது இந்த மாற்றங்கள் பயன்படுத்தப்பட்டன: {names}.",
        "omitted": "இந்த மருந்துச்சீட்டில் இல்லாத மருந்துகள் உங்கள் அட்டவணையில் தொடரும்.",
        "confirm_hint": "மாற்றங்களைப் பயன்படுத்த, மருந்துச்சீட்டுகள் பகுதியில் ஒவ்வொரு வரியையும் சரிபார்த்து உறுதிப்படுத்தும் பொத்தான்களைப் பயன்படுத்துங்கள். குரலால் மருந்துச்சீட்டை உறுதிப்படுத்த முடியாது.",
        "end": "இதுவே கடைசி வரி.",
        "fields": {"name": "மருந்தின் பெயர்", "strength": "அளவு", "time": "நேரம்", "instruction": "வழிமுறைகள்", "dose": "ஒரு முறை அளவு", "frequency": "எத்தனை முறை",
                   "duration": "காலம்", "timing": "நேரம்", "route": "எப்படி எடுப்பது", "formulation": "வடிவம்", "generic_name": "பொதுப் பெயர்"},
    },
}
VALUE_FIELDS = ("time", "instruction", "dose", "frequency", "duration")


def _line(item, n, t) -> str:
    out = t["line"].format(n=n, name=item.get("name") or "—", strength=f" {item['strength']}" if item.get("strength") else "")
    values = [str(item[f]) for f in VALUE_FIELDS if item.get(f)]
    label = {"extracted": t["label_extracted"], "patient_entered": t["label_entered"]}.get(item.get("origin"), t["label_demo"])
    if values:
        out += t["values"].format(label=label, values=", ".join(values))
    corrected = [t["fields"].get(f, f) for f in item.get("correctedFields") or []]
    if corrected:
        out += t["corrected"].format(fields=", ".join(corrected))
    for f in item.get("openFlags") or []:
        out += t["flag"].get(f, "")
    if item.get("missing"):
        out += t["missing"].format(fields=", ".join(t["fields"].get(f, f) for f in item["missing"]))
    out += t["decision"].get(item.get("decision"), "")
    return out


def readout(detail: dict | None, lang: str, kind: str = "read", index: int = 0, format_date=lambda d, lang: d) -> dict:
    """Returns {"text": ..., "index": next index or None}. `detail` is prescriptions.detail()."""
    t = T.get(lang, T["en"])
    if not detail:
        return {"text": t["none"], "index": None}
    dated = t["dated"].format(date=format_date(detail["prescribedDate"], lang)) if detail.get("prescribedDate") else ""
    status = detail["status"]
    head = {"draft": t["head_draft"], "activated": t["head_active"], "rejected": t["head_rejected"]}[status].format(
        title=detail["title"], dated=dated, when=format_date((detail.get("activatedAt") or "")[:10], lang) if detail.get("activatedAt") else "")
    items = detail.get("items") or []
    hint = t["confirm_hint"] if status == "draft" else ""
    if kind == "next":
        if not items:
            return {"text": head, "index": None}
        i = index % len(items)
        text = _line(items[i], i + 1, t) + (" " + t["end"] if i == len(items) - 1 else "")
        return {"text": text, "index": i + 1 if i + 1 < len(items) else 0}
    if kind == "fields":
        flagged = [(n, i) for n, i in enumerate(items, 1) if i.get("missing") or i.get("openFlags")]
        body = " ".join(_line(i, n, t) for n, i in flagged) or t["fields_none"]
        return {"text": " ".join(x for x in (body, hint) if x), "index": None}
    if kind == "changes":
        if status == "activated" and detail.get("activation"):
            a = detail["activation"]
            names = [c["name"] for c in a.get("classifications", []) if c.get("kinds") and c["kinds"][0] not in ("unchanged",)]
            return {"text": " ".join([head, t["applied"].format(names=", ".join(n for n in names if n) or "—"), t["omitted"]]), "index": None}
        plan = detail.get("plan") or {}
        parts = [f"{c.get('name') or '—'}: {', '.join(t['kind'].get(k, k) for k in c['kinds'])}." for c in plan.get("classifications") or []]
        return {"text": " ".join([head, t["changes_head"], *parts, t["omitted"], hint]).strip(), "index": None}
    body = " ".join(_line(i, n, t) for n, i in enumerate(items, 1))
    return {"text": " ".join(x for x in (head, body, hint) if x), "index": None}
