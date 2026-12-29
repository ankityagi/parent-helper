"""What the bot says, in each family member's language."""

import datetime as dt
from typing import Final

STRANGER: Final = (
    "Hi! This is a private family assistant, and this number isn't on the family's list. "
    "If you think it should be, please ask the family admin to add you."
)

_WELCOME: Final[dict[str, str]] = {
    "english": (
        "Hi {name}! I'm your family's assistant on WhatsApp. Here's what I can do:\n\n"
        "📄 *File papers*: send or forward a photo or PDF (insurance, ID, bills, "
        "prescriptions) and I'll save it in the family's own Google Drive.\n"
        '❓ *Answer questions*: ask things like "When does Papa\'s LIC mature?" '
        "and I'll look inside the papers.\n"
        "📝 *Remember things*: tell me a fact in one line, like \"Mummy's doctor is "
        'Dr Mehta, 98100 12345". ID numbers show only the last 4 digits here, and I '
        "never keep passwords, PINs or OTPs.\n"
        "⏰ *Reminders*: I spot dates that matter, like a passport expiring, a premium or a "
        "birthday, and remind everyone in good time.\n"
        "📱 *Dashboard*: send *dashboard* for a link to see everything on your phone.\n\n"
        "Everything is shared with the family on the list. Send *help* any time to see "
        "this again."
    ),
    "hinglish": (
        "Namaste {name}! Main aapki family ka WhatsApp assistant hoon. "
        "Main yeh kar sakta hoon:\n\n"
        "📄 *Kagaz file karna*: kisi bhi zaroori kagaz (insurance, ID, bill, parchi) ki "
        "photo ya PDF bhejiye ya forward kijiye, main family ke Google Drive mein rakh "
        "dunga.\n"
        '❓ *Sawaal ka jawab*: poochiye, jaise "Papa ki LIC kab mature hogi?", main '
        "kagaz padh kar bataunga.\n"
        '📝 *Baatein yaad rakhna*: ek line mein likhiye, jaise "Mummy ke doctor Dr Mehta '
        'hain, 98100 12345". ID number ke sirf aakhri 4 ank dikhenge, aur main password, '
        "PIN ya OTP kabhi save nahi karta.\n"
        "⏰ *Reminder*: kagaz mein zaroori tareekh ho, jaise passport expiry, premium ya "
        "birthday, to main sabko time par yaad dilaunga.\n"
        "📱 *Dashboard*: *dashboard* likhiye, phone par sab kuch dekhne ka link mil "
        "jayega.\n\n"
        "Sab kuch list wali family ke saath share hota hai. Yeh dobara dekhne ke liye "
        "kabhi bhi *help* likhiye."
    ),
    "hindi": (
        "नमस्ते {name}! मैं आपके परिवार का WhatsApp सहायक हूँ। मैं यह कर सकता हूँ:\n\n"
        "📄 *काग़ज़ फ़ाइल करना*: किसी भी ज़रूरी काग़ज़ (बीमा, पहचान पत्र, बिल, पर्ची) की "
        "फ़ोटो या PDF भेजिए या फ़ॉरवर्ड कीजिए, मैं उसे परिवार के Google Drive में रख दूँगा।\n"
        '❓ *सवालों के जवाब*: पूछिए, जैसे "पापा की LIC कब मैच्योर होगी?", मैं काग़ज़ पढ़कर '
        "बताऊँगा।\n"
        '📝 *बातें याद रखना*: एक लाइन में लिखिए, जैसे "मम्मी के डॉक्टर Dr Mehta हैं, '
        '98100 12345"। पहचान नंबर के सिर्फ़ आख़िरी 4 अंक दिखेंगे, और मैं पासवर्ड, PIN या '
        "OTP कभी सेव नहीं करता।\n"
        "⏰ *रिमाइंडर*: काग़ज़ में ज़रूरी तारीख़ हो, जैसे पासपोर्ट की एक्सपायरी, प्रीमियम या "
        "जन्मदिन, तो मैं सबको समय पर याद दिलाऊँगा।\n"
        "📱 *डैशबोर्ड*: *dashboard* लिखिए, फ़ोन पर सब कुछ देखने का लिंक मिल जाएगा।\n\n"
        "सब कुछ सूची वाले परिवार के साथ साझा होता है। इसे दोबारा देखने के लिए कभी भी *help* "
        "लिखिए।"
    ),
}

# What a member can send to see the welcome again. Compared after lower-casing and trimming.
HELP_WORDS: Final = frozenset(
    {
        "hi",
        "hii",
        "hello",
        "hey",
        "hai",
        "namaste",
        "namaskar",
        "help",
        "menu",
        "start",
        "what can you do",
        "how does this work",
        "madad",
        "नमस्ते",
        "मदद",
    }
)


def is_help_request(text: str | None) -> bool:
    cleaned = " ".join((text or "").lower().strip(" .!?/").split())
    return cleaned in HELP_WORDS or (text or "").strip() == "?"


def welcome(name: str, language: str) -> str:
    first_name = name.split()[0] if name.split() else name
    template = _WELCOME.get(language, _WELCOME["english"])
    return template.format(name=first_name)


def echo(message_type: str, text: str | None) -> str:
    """Echo mode: send back what arrived, so the WhatsApp wiring can be checked."""
    if message_type == "text" and text:
        return f"Echo: {text}"
    return f"Echo: got your {message_type}. (Echo mode keeps nothing.)"


def _pick(templates: dict[str, str], language: str) -> str:
    return templates.get(language, templates["english"])


_FILED: Final[dict[str, str]] = {
    "english": "Filed: {title}, {person}.",
    "hinglish": "File ho gaya: {title}, {person}.",
    "hindi": "फ़ाइल हो गया: {title}, {person}।",
}
_DATES: Final[dict[str, str]] = {
    "english": "Dates noted: {dates}.",
    "hinglish": "Tareekh note ki: {dates}.",
    "hindi": "तारीख़ें नोट कीं: {dates}।",
}
_UNSURE: Final[dict[str, str]] = {
    "english": "Some of it was hard to read. A clearer photo or the PDF would help.",
    "hinglish": "Kuch hissa saaf nahi padh paya. Saaf photo ya PDF bhejenge to behtar.",
    "hindi": "कुछ हिस्सा साफ़ नहीं पढ़ पाया। साफ़ फ़ोटो या PDF भेजें तो बेहतर।",
}
_ALREADY: Final[dict[str, str]] = {
    "english": "I already have this one: {title}, {person}. No second copy made.",
    "hinglish": "Yeh pehle se file hai: {title}, {person}. Doosri copy nahi banayi.",
    "hindi": "यह पहले से फ़ाइल है: {title}, {person}। दूसरी कॉपी नहीं बनाई।",
}
REMIND_OFFER: Final[dict[str, str]] = {
    "english": "Shall I remind everyone before then?",
    "hinglish": "Kya main pehle se sabko yaad dila doon?",
    "hindi": "क्या मैं पहले से सबको याद दिला दूँ?",
}
YES: Final[dict[str, str]] = {"english": "Yes, remind me", "hinglish": "Haan", "hindi": "हाँ"}
NO: Final[dict[str, str]] = {"english": "No thanks", "hinglish": "Nahi", "hindi": "नहीं"}
TURN_OFF: Final[dict[str, str]] = {
    "english": "Turn off",
    "hinglish": "Reminder band karo",
    "hindi": "रिमाइंडर बंद करें",
}
REMINDERS_ON: Final[dict[str, str]] = {
    "english": "Done. I'll remind everyone before then.",
    "hinglish": "Theek hai, main sabko pehle se yaad dila dunga.",
    "hindi": "ठीक है, मैं सबको पहले से याद दिला दूँगा।",
}
REMINDERS_OFF: Final[dict[str, str]] = {
    "english": "Okay, no reminders for this one.",
    "hinglish": "Theek hai, iske liye reminder nahi.",
    "hindi": "ठीक है, इसके लिए रिमाइंडर नहीं।",
}
SENSITIVE_LINK: Final[dict[str, str]] = {
    "english": "{title} is a sensitive document, so here is its Drive link instead: {link}",
    "hinglish": "{title} sensitive document hai, isliye Drive link bhej raha hoon: {link}",
    "hindi": "{title} संवेदनशील दस्तावेज़ है, इसलिए Drive लिंक भेज रहा हूँ: {link}",
}
NOT_FOUND: Final[dict[str, str]] = {
    "english": "I couldn't find that in the Family Vault. Forward me the document to file it.",
    "hinglish": "Yeh Family Vault mein nahi mila. Document bhejiye, main file kar dunga.",
    "hindi": "यह फ़ैमिली वॉल्ट में नहीं मिला। दस्तावेज़ भेजिए, मैं फ़ाइल कर दूँगा।",
}
TOO_LARGE: Final[dict[str, str]] = {
    "english": "That file is over 20 MB. Could you send a smaller scan or photo?",
    "hinglish": "Yeh file 20 MB se badi hai. Chhota scan ya photo bhej dijiye.",
    "hindi": "यह फ़ाइल 20 MB से बड़ी है। कृपया छोटा स्कैन या फ़ोटो भेजें।",
}
UNSUPPORTED: Final[dict[str, str]] = {
    "english": "For now I can file photos and documents (PDFs work best).",
    "hinglish": "Abhi main sirf photo aur documents file kar sakta hoon (PDF sabse achha).",
    "hindi": "अभी मैं सिर्फ़ फ़ोटो और दस्तावेज़ फ़ाइल कर सकता हूँ (PDF सबसे अच्छा)।",
}
FAILED: Final[dict[str, str]] = {
    "english": "Sorry, I couldn't do that just now. Please try again in a little while.",
    "hinglish": "Maaf kijiye, abhi nahi ho paya. Thodi der baad phir try kijiye.",
    "hindi": "माफ़ कीजिए, अभी नहीं हो पाया। थोड़ी देर बाद फिर कोशिश करें।",
}


def in_language(templates: dict[str, str], language: str) -> str:
    return _pick(templates, language)


_REMINDING: Final[dict[str, str]] = {
    "english": "I'll remind everyone:",
    "hinglish": "Main sabko yaad dilaunga:",
    "hindi": "मैं सबको याद दिलाऊँगा:",
}
_KINDS: Final[dict[str, dict[str, str]]] = {
    "hindi": {
        "expiry": "एक्सपायरी",
        "birthday": "जन्मदिन",
        "maturity": "मैच्योरिटी",
        "premium": "प्रीमियम",
        "renewal": "रिन्यूअल",
        "life certificate": "जीवन प्रमाण पत्र",
        "tax": "टैक्स",
        "other": "तारीख़",
    },
}
MAX_LINES: Final = 6  # dates spelled out in one receipt; WhatsApp caps its length


def _span(days: int, language: str) -> str:
    months = days // 30 if days >= 60 and days % 30 == 0 else 0
    if language == "hindi":
        return f"{months} महीने" if months else f"{days} दिन"
    if language == "hinglish":
        return f"{months} mahine" if months else f"{days} din"
    if months:
        return f"{months} months"
    return "1 day" if days == 1 else f"{days} days"


def when_reminded(days: tuple[int, ...], language: str) -> str:
    """(180, 30) -> "6 months and 30 days before"; 0 is the day itself."""
    joiner, before, same_day = {
        "hindi": ("और", "पहले", "उसी दिन"),
        "hinglish": ("aur", "pehle", "usi din"),
    }.get(language, ("and", "before", "on the day"))
    spans = [_span(day, language) for day in days if day > 0]
    parts = []
    if spans:
        listed = f" {joiner} ".join(part for part in (", ".join(spans[:-1]), spans[-1]) if part)
        parts.append(f"{listed} {before}")
    if 0 in days:
        parts.append(same_day)
    return f" {joiner} ".join(parts)


def _date_text(kind: str, on: dt.date, language: str) -> str:
    # No birth year in the chat.
    day = on.strftime("%d %b" if kind == "birthday" else "%d %b %Y")
    return f"{_KINDS.get(language, {}).get(kind, kind)} {day}"


def filed(
    title: str,
    person: str,
    reminding: list[tuple[str, dt.date, tuple[int, ...]]],
    noted: list[tuple[str, dt.date]],
    unsure: bool,
    language: str,
) -> str:
    parts = [_pick(_FILED, language).format(title=title, person=person)]
    if noted:
        dates = ", ".join(_date_text(kind, on, language) for kind, on in noted[:MAX_LINES])
        parts.append(_pick(_DATES, language).format(dates=dates))
    if unsure:
        parts.append(_pick(_UNSURE, language))
    text = " ".join(parts)
    if not reminding:
        return text
    lines = [
        f"• {_date_text(kind, on, language)} ({when_reminded(days, language)})"
        for kind, on, days in reminding[:MAX_LINES]
    ]
    if len(reminding) > MAX_LINES:
        lines.append(f"• +{len(reminding) - MAX_LINES}")
    return "\n".join([f"{text}\n", f"⏰ {_pick(_REMINDING, language)}", *lines])


def already_have(title: str, person: str, language: str) -> str:
    return _pick(_ALREADY, language).format(title=title, person=person)


_SAVED: Final[dict[str, str]] = {
    "english": "Saved for the family: {items}. Anyone in the family can ask me for it.",
    "hinglish": (
        "Family ke liye save kar liya: {items}. Family mein koi bhi mujhse pooch sakta hai."
    ),
    "hindi": "परिवार के लिए सेव कर लिया: {items}। परिवार में कोई भी मुझसे पूछ सकता है।",
}
NO_SECRETS: Final[dict[str, str]] = {
    "english": "I don't keep passwords, PINs, OTPs or CVVs. Please keep those within the family.",
    "hinglish": "Main password, PIN, OTP ya CVV save nahi karta. Inhe family mein hi rakhiye.",
    "hindi": "मैं पासवर्ड, PIN, OTP या CVV सेव नहीं करता। इन्हें परिवार में ही रखें।",
}
NOTHING_TO_SAVE: Final[dict[str, str]] = {
    "english": (
        "I couldn't tell what to save. Try it as one line, like: "
        "Papa's doctor is Dr Mehta, 98100 12345."
    ),
    "hinglish": (
        "Samajh nahi aaya kya save karna hai. Ek line mein likhiye, jaise: "
        "Papa ke doctor Dr Mehta hain, 98100 12345."
    ),
    "hindi": (
        "समझ नहीं आया क्या सेव करना है। एक लाइन में लिखिए, जैसे: पापा के डॉक्टर Dr Mehta हैं, 98100 12345।"
    ),
}
SENSITIVE_FACT_LINK: Final[dict[str, str]] = {
    "english": "The full number is in the Facts tab of the Family Index: {link}",
    "hinglish": "Poora number Family Index ke Facts tab mein hai: {link}",
    "hindi": "पूरा नंबर फ़ैमिली इंडेक्स के Facts टैब में है: {link}",
}


def saved(items: list[str], language: str) -> str:
    return _pick(_SAVED, language).format(items="; ".join(items))


DASHBOARD_LINK: Final[dict[str, str]] = {
    "english": (
        "Here's your link to the family dashboard. It works once, for the next 15 minutes, "
        "and keeps you signed in on that device for 7 days:\n{link}"
    ),
    "hinglish": (
        "Family dashboard ka link yeh raha. Yeh ek hi baar, agle 15 minute tak chalega, "
        "aur us phone par 7 din tak login rakhega:\n{link}"
    ),
    "hindi": (
        "फ़ैमिली डैशबोर्ड का लिंक यह रहा। यह एक ही बार, अगले 15 मिनट तक चलेगा, "
        "और उस फ़ोन पर 7 दिन तक लॉग इन रखेगा:\n{link}"
    ),
}
DASHBOARD_OFF: Final[dict[str, str]] = {
    "english": "The family dashboard isn't switched on yet.",
    "hinglish": "Family dashboard abhi chalu nahi hua hai.",
    "hindi": "फ़ैमिली डैशबोर्ड अभी चालू नहीं हुआ है।",
}
