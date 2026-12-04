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

Filing documents (weekend 2) and lookups plus reminders (weekend 3) come next.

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
