# WhatsApp message templates

WhatsApp only lets the bot start a conversation (a reminder on the day, or telling
a sibling that Papa filed something) with a template Meta has approved. Replies
inside 24 hours of the family member's last message don't need one.

Submit these in WhatsApp Manager > Message templates > Create template.
Category **Utility** for all. Variables are `{{1}}`, `{{2}}`, ...

## `doc_reminder` (English, en)

Body:

> Reminder: {{1}} for {{2}} is due on {{3}} ({{4}} days from now). Reply here if you'd like me to send you the document.

Example values: `LIC Jeevan Anand maturity`, `Ramesh`, `28 Mar 2031`, `30`.

## `doc_reminder` (Hindi, hi)

> याद दिलाना: {{2}} का {{1}} {{3}} को है ({{4}} दिन बाकी)। दस्तावेज़ चाहिए तो यहाँ जवाब दें।

## `doc_filed` (English, en)

Body:

> {{1}} filed {{2}} for {{3}} in the Family Vault. Ask me about it any time.

Example values: `Ankit`, `LIC Jeevan Anand`, `Ramesh`.

## `doc_filed` (Hindi, hi)

> {{1}} ने {{3}} का {{2}} फ़ैमिली वॉल्ट में रखा है। कभी भी इसके बारे में पूछें।

Approval usually takes minutes to a day. Templates work on the test number too.
