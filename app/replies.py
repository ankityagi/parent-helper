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
    "english": "I wasn't sure about some details, so the family will check them in the Index.",
    "hinglish": "Kuch details pakki nahi hain, family Index mein check kar legi.",
    "hindi": "कुछ जानकारी पक्की नहीं है, परिवार इंडेक्स में जाँच लेगा।",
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
    "english": "Sorry, I couldn't file that just now. Please try again in a little while.",
    "hinglish": "Maaf kijiye, abhi file nahi ho paya. Thodi der baad phir bhejiye.",
    "hindi": "माफ़ कीजिए, अभी फ़ाइल नहीं हो पाया। थोड़ी देर बाद फिर भेजें।",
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
