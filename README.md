# Parent Helper

A WhatsApp assistant that helps kids keep track of their parents' important papers,
dates and medicines. Family members send documents to the bot on WhatsApp; the bot
files them into the family's own Google Drive and keeps an index in a Google Sheet
next to them. **We store nothing on our side**: no files, no message text.

This is the alpha, built for one family. See the
[implementation plan](https://claude.ai/artifact/DQhN4ernTDhwwe2xJKwCXC) for the roadmap.

## What works today (weekend 1)

- WhatsApp webhook with Meta's handshake and signature check
- Only numbers in the Members tab get answers; strangers get one polite line
- One-time "Connect Drive" flow (`drive.file` scope) that creates the **Family Vault**
  folder and the **Family Index** Sheet with its tabs and dropdowns
- A logger that refuses message text and file data
- **Echo mode** (`ECHO_MODE=true`): replies `Echo: ...` to any 1:1 message with only
  the four WhatsApp values set, to check the wiring with Meta's test number.
  See [docs/setup.md](docs/setup.md#0-first-test-echo-with-metas-test-number).

## What works from weekend 2

- Send the bot a PDF or photo: it downloads it into memory (20 MB cap), asks Claude
  Haiku 5.5 who it's for, what it is and which dates matter, uploads it to
  `Family Vault/<person>/` in your Drive, and adds rows to Documents, Dates and Log,
  plus a short summary of its key facts. Nobody has to confirm anything in the Sheet.
- Id numbers are masked to their last 4 in code before anything is written.
- Files wait in a Cloud Tasks queue and are filed two at a time, with retries, so a batch
  of 50 photos is safe. The queue holds the sender, caption, file name and WhatsApp's
  media id until then, never the file.
- One copy of each paper: a file whose bytes match one already in the Vault isn't filed
  again, and the sender is told it's already there. Once a day, before the reminders, any
  matching copies left in the Vault are cut to one: extra rows leave the Documents tab,
  extra files go to Drive's trash (restorable for 30 days), and the Log tab says so. Two
  different photos of the same card are both kept.
- The sender gets a receipt in their language, e.g. "Filed: LIC Jeevan Anand, Ramesh."

## What works from weekend 3 (part 1)

- Ask about any filed paper ("Papa ki LIC kab mature hogi?"). The bot answers from the
  Index summaries, and re-reads the file from Drive when the question needs more detail.
- Ask for a paper back ("Mera LIC bhejo") and it's sent on WhatsApp. ID and bank papers
  are sent as a Drive link only.
- After filing a paper with dates, the bot sets reminders itself (see Smart reminders).

- When someone files a paper, the other members get a short notice.
- A daily job (`POST /cron/reminders`) reminds everyone about each date whose reminder is
  on. See [docs/setup.md](docs/setup.md#6-daily-reminders).

## Smart reminders

- For every date on a paper, the model says whether it's worth a reminder: does someone
  have to act, or would the family lose money, cover or a right by missing it? If yes, the
  reminder is on right away and the receipt has a "Turn off" button. If no, or if the
  photo was hard to read, the date is noted and the bot asks.
- When: papers that expire (passport, visa, licence) 180, 90, 30 and 7 days before;
  birthdays 2 days before and on the day, every year; everything else 30, 7 and 1 day
  before. The "Remind days" cell on the Dates tab can be changed per date. The rules are
  in `app/reminders.py`. A date found too late for all of its reminders gets one the next
  morning and one on the day.
- 01/04/2027 is 1 April on an Indian paper and 4 January on a US one. The issuing country
  decides, in code.
- Birthdays come from the birth date on ID papers. There is one per person, however many
  ID cards are filed, and the person isn't sent their own. A paper of someone who isn't a
  member goes under the name printed on it, not under "Family".
- Papers filed before this existed are read once more, a batch after each daily reminder
  run. That also names the owner of papers under "Family" and corrects
  swapped dates. `POST /cron/scan` does the same on demand and sends no messages. A private property
  on the Drive file marks it as read.

## Facts told in a text

- Tell the bot something worth keeping ("Papa ka PAN ABCDE1234F hai", "Hamare doctor
  Dr Mehta hain, 98100 12345"). It recognises the fact itself and adds a row to the
  **Facts** tab of the Family Index (added automatically to older Sheets). The reply
  confirms what was saved.
- Anyone in the family can then ask for it. Id, account, policy and card numbers are
  marked sensitive (by the model and by a check in code): the model only ever sees them
  masked, and the reply gives the last 4 plus a link to the Facts tab, like ID papers.
  Each such link is written to the Log tab.
- Passwords, PINs, OTPs and CVVs are never saved.

## Welcome message

- The first time a family member messages the bot, it replies with a short welcome
  that lists what it can do (file papers, answer questions, remember facts, reminders,
  the dashboard), in their language. Anything else in that first message, such as a
  paper, is still handled right after.
- Sending **hi**, **hello**, **help**, **menu** or **namaste** shows it again.
- Each first welcome adds a "welcomed" row to the Log tab, so a restart or a new Cloud
  Run instance doesn't welcome anyone twice. Members who used the bot before this
  change get it once, on their next message.

## Family dashboard

- Send **dashboard** to the bot. It replies with a sign-in link that works once, for
  15 minutes. Tap "Open the family dashboard" and you stay signed in on that device for
  7 days. Only numbers in the Members tab get a link, and removing someone from the
  Members tab signs them out.
- Five read-only pages, made for the phone: Home (dates in the next 60 days, what was
  filed recently, reminders that are off), Parents (papers, key facts, medicines,
  contacts), Documents (search and filter), Dates and Activity (the Log tab).
- Every page reads the Family Index Sheet when it opens and keeps nothing. Id numbers
  show only the last 4. "Open in Drive" and "Open in Sheet" go through `/app/open`,
  which writes a Log row first, so every open shows up in Activity. Sign-ins are logged
  too.
- No new secret is needed: links and cookies are signed with a key derived from
  `ADMIN_CONNECT_KEY`, or with `DASHBOARD_SECRET` if you set one.

Notices and reminders use the templates in [docs/templates.md](docs/templates.md), which
Meta has to approve first.

## Public site

`site/index.html` is the capabilities page for prospective families. The `Site` workflow
publishes it to GitHub Pages (https://ankityagi.github.io/parent-helper/) on every push
to the default branch that touches `site/`. It lists only features that have shipped,
so update it when one does.

## Run it locally

```sh
uv sync
cp .env.example .env   # fill in the values
uv run uvicorn app.main:app --reload --port 8080
```

## Checks

```sh
uv run ruff format --check . && uv run ruff check . && uv run mypy && uv run pytest
```

## Setting up the accounts

See [docs/setup.md](docs/setup.md) for the Meta, Google Cloud and deployment steps.
