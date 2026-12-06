# WhatsApp message templates

WhatsApp only lets the bot start a conversation (a reminder on the day, or telling
a sibling that Papa filed something) with a template Meta has approved. Replies
inside 24 hours of the family member's last message don't need one.

All four were submitted through the API on 2026-12-06 (`POST /{WABA_ID}/message_templates`,
category **Utility**) and are waiting for Meta's review. To submit them again by hand, use
WhatsApp Manager > Message templates > Create template. A variable can't start or end the
body, which is why `doc_filed` opens with "New in the Family Vault".

## `doc_reminder` (English, en)

Body:

> Reminder: {{1}} for {{2}} is due on {{3}} ({{4}} days from now). Reply here if you'd like me to send you the document.

Example values: `Car insurance renewal`, `Ramesh`, `28 Mar 2031`, `30`.

## `doc_reminder` (Hindi, hi)

> याद दिलाना: {{1}} ({{2}}) {{3}} को है, {{4}} दिन बाकी। दस्तावेज़ चाहिए तो यहाँ जवाब दें।

## `doc_filed` (English, en)

Body:

> New in the Family Vault: {{1}} filed {{2}} for {{3}}. Ask me about it any time.

Example values: `Ankit`, `Car insurance`, `Ramesh`.

## `doc_filed` (Hindi, hi)

> फ़ैमिली वॉल्ट में नया: {{1}} ने {{2}} ({{3}}) रख दिया है। कभी भी इसके बारे में पूछें।

Approval usually takes minutes to a day. Templates work on the test number too.

Until a template is approved, sends that use it fail with error 132001; the app logs
`notify_failed` and carries on. Members get the Hindi version when their language is Hindi.
