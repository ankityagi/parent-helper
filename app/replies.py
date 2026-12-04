"""What the bot says, in each family member's language."""

from typing import Final

STRANGER: Final = (
    "Hi! This is a private family assistant, and this number isn't on the family's list. "
    "If you think it should be, please ask the family admin to add you."
)

_WELCOME: Final[dict[str, str]] = {
    "english": (
        "Hi {name}, I'm connected to the Family Vault. "
        "Soon you'll be able to send me documents and ask for them back here."
    ),
    "hinglish": (
        "Namaste {name}, main Family Vault se jud gaya hoon. "
        "Jald hi aap yahan documents bhej aur maang sakenge."
    ),
    "hindi": ("नमस्ते {name}, मैं फ़ैमिली वॉल्ट से जुड़ गया हूँ। जल्द ही आप यहाँ दस्तावेज़ भेज और वापस माँग सकेंगे।"),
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
