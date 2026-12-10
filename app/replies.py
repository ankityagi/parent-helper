"""What the bot says, in each family member's language."""

from typing import Final

STRANGER: Final = (
    "Hi! This is a private family assistant, and this number isn't on the family's list. "
    "If you think it should be, please ask the family admin to add you."
)

_WELCOME: Final[dict[str, str]] = {
    "english": (
        "Hi {name}, I'm connected to the Family Vault. "
        "Send me a photo or PDF of any important paper and I'll file it."
    ),
    "hinglish": (
        "Namaste {name}, main Family Vault se jud gaya hoon. "
        "Koi bhi zaroori kagaz ki photo ya PDF bhejiye, main file kar dunga."
    ),
    "hindi": (
        "नमस्ते {name}, मैं फ़ैमिली वॉल्ट से जुड़ गया हूँ। "
        "किसी भी ज़रूरी काग़ज़ की फ़ोटो या PDF भेजिए, मैं फ़ाइल कर दूँगा।"
    ),
}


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
REMIND_OFFER: Final[dict[str, str]] = {
    "english": "Shall I remind you 30, 7 and 1 day before?",
    "hinglish": "Kya main 30, 7 aur 1 din pehle yaad dila doon?",
    "hindi": "क्या मैं 30, 7 और 1 दिन पहले याद दिला दूँ?",
}
YES: Final[dict[str, str]] = {"english": "Yes, remind me", "hinglish": "Haan", "hindi": "हाँ"}
NO: Final[dict[str, str]] = {"english": "No thanks", "hinglish": "Nahi", "hindi": "नहीं"}
REMINDERS_ON: Final[dict[str, str]] = {
    "english": "Done. I'll remind you 30, 7 and 1 day before.",
    "hinglish": "Theek hai, main 30, 7 aur 1 din pehle yaad dila dunga.",
    "hindi": "ठीक है, मैं 30, 7 और 1 दिन पहले याद दिला दूँगा।",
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


def filed(title: str, person: str, dates: list[str], unsure: bool, language: str) -> str:
    parts = [_pick(_FILED, language).format(title=title, person=person)]
    if dates:
        parts.append(_pick(_DATES, language).format(dates=", ".join(dates)))
    if unsure:
        parts.append(_pick(_UNSURE, language))
    return " ".join(parts)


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
