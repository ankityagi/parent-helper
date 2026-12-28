# WhatsApp message templates

WhatsApp only lets the bot start a conversation (a reminder on the day, or telling
a sibling that Papa filed something) with a template Meta has approved. Replies
inside 24 hours of the family member's last message don't need one.

The app uses `doc_filed_v2` and `doc_reminder_v2`, each in English (`en`) and Hindi (`hi`),
all category **Utility**. They were submitted through the API
(`POST /{WABA_ID}/message_templates`) on 2026-12-06. Members whose language is Hindi get `hi`.

## `doc_filed_v2`

Sent to every other member when someone files a document.

- en: > Family Vault update: {{1}} filed {{2}} for {{3}}. It is saved in your family's Google Drive.
- hi: > फ़ैमिली वॉल्ट अपडेट: {{1}} ने {{2}} ({{3}}) रख दिया है। यह आपके परिवार की Google Drive में सेव है।

Values: filer's first name, document title, whose document. Example: `Ankit`, `Car insurance`, `Ankit`.

## `doc_reminder_v2`

Sent to every member before a date whose reminder is on, on the days in its "Remind days" cell.

- en: > Your {{1}} for {{2}} is due on {{3}}, in {{4}} days. This reminder was turned on when the document was filed.
- hi: > आपका {{1}} ({{2}}) {{3}} को देय है, {{4}} दिन बाकी। यह रिमाइंडर दस्तावेज़ रखते समय चालू किया गया था।

Values: what is due, whose, date, days left. Example: `car insurance renewal`, `Ankit`, `28 Mar 2027`, `30`.

## `birthday_reminder`

**Not submitted yet.** Until Meta approves it, birthdays go out with `doc_reminder_v2`.
Sent 2 days before a birthday and on the day, to everyone except the person themselves.

- en: > Family Vault reminder: {{1}}'s birthday is {{2}}. The date comes from a document your family filed.
- hi: > फ़ैमिली वॉल्ट रिमाइंडर: {{1}} का जन्मदिन {{2}} है। यह तारीख़ आपके परिवार के रखे दस्तावेज़ से ली गई है।

Values: whose, when. Example: `Ramesh`, `in 2 days, on 30 Dec` (hi: `2 दिन बाद, 30 Dec को`).

## Lessons from review

- A variable can't start or end the body.
- Meta moved the first `doc_filed` and `doc_reminder` to Marketing, most likely because
  of "Ask me about it any time" and "Reply here if you'd like me to send you the
  document". It refuses to change an approved category back (error 100, subcode
  3835031), so the fix is a new name. Keep new templates to plain facts with no call to action.
- Until a template is approved, sends fail with error 132001; the app logs
  `notify_failed` and carries on.
