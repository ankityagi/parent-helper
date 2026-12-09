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
- The sender gets a receipt in their language, e.g. "Filed: LIC Jeevan Anand, Ramesh."

## What works from weekend 3 (part 1)

- Ask about any filed paper ("Papa ki LIC kab mature hogi?"). The bot answers from the
  Index summaries, and re-reads the file from Drive when the question needs more detail.
- Ask for a paper back ("Mera LIC bhejo") and it's sent on WhatsApp. ID and bank papers
  are sent as a Drive link only.
- After filing a paper with dates, the bot offers reminders with Yes/No buttons.

- When someone files a paper, the other members get a short notice.
- A daily job (`POST /cron/reminders`) reminds everyone 30, 7 and 1 days before each
  date whose reminder is on. See [docs/setup.md](docs/setup.md#6-daily-reminders).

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

Notices and reminders use the templates in [docs/templates.md](docs/templates.md), which
Meta has to approve first.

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
