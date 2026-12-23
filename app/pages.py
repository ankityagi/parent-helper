"""Public pages Google's sign-in screen links to: home, privacy policy, terms.

They are plain HTML with no tracking, and they describe what the bot actually does.
"""

from typing import Final

_STYLE: Final = (
    "body{font-family:system-ui,sans-serif;max-width:42rem;margin:2rem auto;"
    "padding:0 1rem;line-height:1.5;color:#222}h1{font-size:1.6rem}h2{font-size:1.15rem}"
)
_NAV: Final = (
    '<p><a href="/">Home</a> · <a href="/privacy">Privacy</a> · <a href="/terms">Terms</a></p>'
)


def _page(title: str, body: str) -> str:
    return (
        "<!DOCTYPE html><html lang=en><head><meta charset=utf-8>"
        '<meta name=viewport content="width=device-width,initial-scale=1">'
        f"<title>{title}</title><style>{_STYLE}</style></head><body>"
        f"{body}{_NAV}</body></html>"
    )


HOME: Final = _page(
    "Family Vault",
    "<h1>Family Vault</h1>"
    "<p>A private WhatsApp helper for one family. Family members send documents such as "
    "IDs, insurance papers and bills on WhatsApp. The bot files each one in the family's own "
    "Google Drive, keeps an index in a Google Sheet in that Drive, answers questions about "
    "the documents, and sends reminders before important dates.</p>"
    "<p>It is invite-only: it only answers people the family has added to its member list.</p>",
)

PRIVACY: Final = _page(
    "Privacy policy · Family Vault",
    "<h1>Privacy policy</h1><p>Last updated: 9 December 2026</p>"
    "<h2>What we access in Google</h2>"
    "<p>The bot asks for one Google permission, <code>drive.file</code>. It lets the bot see "
    "and change only the files and folders the bot itself created: the Family Vault folder, "
    "the documents filed into it, and the Family Index Sheet. It cannot see anything else in "
    "your Drive, your email, or your contacts.</p>"
    "<h2>Where your documents live</h2>"
    "<p>Documents and the index stay in your own Google Drive. The bot keeps no copy. The "
    "only thing it stores itself is the Google access token and the ids of the Vault folder "
    "and Index Sheet, held in Google Cloud Secret Manager. While a file waits to be filed, a "
    "Google Cloud queue holds its delivery details (your number, the caption, the file name "
    "and WhatsApp's reference to the file, but not the file). They are deleted once it is "
    "dealt with.</p>"
    "<h2>Who processes your data</h2><ul>"
    "<li><b>WhatsApp (Meta)</b> carries the messages and files you send to the bot.</li>"
    "<li><b>Anthropic (Claude)</b> reads a document when it is filed, or when you ask a "
    "question, to pull out its title, dates and details. Anthropic does not use this data "
    "to train its models.</li>"
    "<li><b>Google</b> hosts the bot (Cloud Run) and your Drive.</li></ul>"
    "<h2>Logs</h2>"
    "<p>Our logs record that a message arrived and whether filing worked. They never contain "
    "message text, document contents or file names.</p>"
    "<h2>Sharing</h2>"
    "<p>We do not sell or share your data with anyone else, and we do not use Google data "
    "for advertising. Use of information received from Google APIs follows the "
    '<a href="https://developers.google.com/terms/api-services-user-data-policy">Google API '
    "Services User Data Policy</a>, including its Limited Use requirements.</p>"
    "<h2>Removing access</h2>"
    "<p>You can disconnect the bot at any time from "
    '<a href="https://myaccount.google.com/connections">your Google account connections</a>. '
    "Your files stay in your Drive. To be removed from the member list, ask the family member "
    "who added you.</p>",
)

TERMS: Final = _page(
    "Terms of service · Family Vault",
    "<h1>Terms of service</h1><p>Last updated: 9 December 2026</p>"
    "<p>Family Vault is a private, invite-only tool in early testing, offered free of charge "
    "to the families who use it.</p><ul>"
    "<li>Only send documents that you have the right to share with your family.</li>"
    "<li>The bot reads documents automatically and can make mistakes, for example with a "
    "date. Check anything important against the original document, which is always in your "
    "Drive.</li>"
    "<li>The service is provided as is, without warranties, and may change or stop. Your "
    "documents stay in your Google Drive either way.</li>"
    "<li>Your use of WhatsApp and Google is also covered by their own terms.</li></ul>",
)
