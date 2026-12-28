"""The family dashboard: read-only pages built from the Family Index Sheet.

Each page reads the Sheet when it is opened, renders plain HTML and keeps nothing.
Id numbers are cut to their last 4 here too, and sensitive papers and facts only open
through /app/open, which writes a Log row first and then sends the browser to Google.
"""

import datetime as dt
import html
from collections import Counter
from dataclasses import dataclass, field
from typing import Final
from urllib.parse import quote, urlencode

from app.family import Family
from app.masking import mask_sensitive_text
from app.reminders import BIRTHDAY, next_date
from app.sheet import Member

UPCOMING_DAYS: Final = 60
RECENT_FILED: Final = 3
ACTIVITY_ROWS: Final = 60


@dataclass(frozen=True)
class Doc:
    added_on: str
    person: str
    category: str
    title: str
    link: str
    file_id: str
    sensitive: bool
    added_by: str
    summary: str


@dataclass(frozen=True)
class Due:
    title: str
    person: str
    kind: str
    due_on: dt.date
    amount: str
    reminder_on: bool
    done: bool


@dataclass(frozen=True)
class Fact:
    person: str
    topic: str
    value: str
    sensitive: bool


@dataclass
class Index:
    docs: list[Doc] = field(default_factory=list)
    dates: list[Due] = field(default_factory=list)
    facts: list[Fact] = field(default_factory=list)
    medicines: list[list[str]] = field(default_factory=list)
    contacts: list[list[str]] = field(default_factory=list)
    log: list[list[str]] = field(default_factory=list)


def _yes(cell: str) -> bool:
    return cell.strip().lower() == "yes"


def load_docs(family: Family) -> list[Doc]:
    docs: list[Doc] = []
    for row in family.read_rows("Documents"):
        added_on, person, category, title, link, file_id = row[:6]
        if not title.strip():
            continue
        sensitive = _yes(row[7])
        summary = row[11]
        docs.append(
            Doc(
                added_on=added_on,
                person=person,
                category=category,
                title=title,
                link=link,
                file_id=file_id,
                sensitive=sensitive,
                added_by=row[10],
                # Summaries are already scrubbed; sensitive ones are masked again here.
                summary=mask_sensitive_text(summary) if sensitive else summary,
            )
        )
    return docs


def load_dates(family: Family, today: dt.date) -> list[Due]:
    dates: list[Due] = []
    for title, person, kind, due_on, amount, _, status in family.read_rows("Dates"):
        try:
            when = next_date(kind, dt.date.fromisoformat(due_on.strip()), today)
        except ValueError:
            continue
        state = status.strip().lower()
        dates.append(
            Due(
                title=title,
                person=person,
                kind=kind,
                due_on=when,
                amount=amount.strip(),
                reminder_on=state == "confirmed",
                done=state == "done",
            )
        )
    return sorted(dates, key=lambda due: due.due_on)


def load_facts(family: Family) -> list[Fact]:
    facts: list[Fact] = []
    for _, person, topic, value, sensitive, _ in family.read_rows("Facts"):
        if not value.strip():
            continue
        secret = _yes(sensitive)
        facts.append(
            Fact(
                person=person,
                topic=topic,
                value=mask_sensitive_text(value) if secret else value,
                sensitive=secret,
            )
        )
    return facts


def load_index(family: Family, tabs: tuple[str, ...], today: dt.date) -> Index:
    index = Index()
    if "Documents" in tabs:
        index.docs = load_docs(family)
    if "Dates" in tabs:
        index.dates = load_dates(family, today)
    if "Facts" in tabs:
        index.facts = load_facts(family)
    if "Medicines" in tabs:
        index.medicines = family.read_rows("Medicines")
    if "Contacts" in tabs:
        index.contacts = family.read_rows("Contacts")
    if "Log" in tabs:
        index.log = family.read_rows("Log")
    return index


# ---- helpers -------------------------------------------------------------------------


def first_name(name: str) -> str:
    parts = name.split()
    return parts[0] if parts else name


def same_person(a: str, b: str) -> bool:
    """'Ramesh' matches 'Ramesh Tyagi'; the model and the Members tab spell names freely."""
    return bool(a.strip()) and first_name(a).lower() == first_name(b).lower()


def parents(members: dict[str, Member], docs: list[Doc]) -> list[str]:
    """Names for the Parents tab: Members with the parent role, else whoever has papers."""
    names = [m.name for m in members.values() if m.role == "parent"]
    if names:
        return names
    return list(dict.fromkeys(doc.person for doc in docs if doc.person.strip()))


def _e(text: object) -> str:
    return html.escape(str(text), quote=True)


def _safe_url(url: str) -> str | None:
    url = url.strip()
    return url if url.startswith("https://") else None


def open_url(doc: Doc) -> str:
    return "/app/open?" + urlencode({"f": doc.file_id})


def _rupees(amount: str) -> str:
    if not amount:
        return ""
    try:
        return f"₹{int(float(amount)):,}"
    except ValueError:
        return amount


def _days_text(days: int) -> str:
    if days == 0:
        return "today"
    if days == 1:
        return "tomorrow"
    if days < 0:
        return f"{-days} days ago"
    return f"in {days} days"


def _filed_meta(doc: Doc) -> str:
    by = f"filed by {doc.added_by}" if doc.added_by else ""
    return " · ".join(part for part in (doc.person, by, doc.added_on) if part)


def _day_label(iso_day: str) -> str:
    try:
        return dt.date.fromisoformat(iso_day).strftime("%d %b %Y")
    except ValueError:
        return iso_day


def _due_label(due: Due) -> str:
    if due.kind == BIRTHDAY:
        return f"{first_name(due.person)}'s birthday"
    return " ".join(part for part in (due.title, due.kind) if part.strip())


# ---- layout --------------------------------------------------------------------------

_CSS: Final = """
*{box-sizing:border-box}
body{margin:0;background:#F4F5F1;color:#18211C;font:15px/1.4 system-ui,-apple-system,
"Segoe UI",Roboto,sans-serif}
a{color:#0E6B5C;text-decoration:none}a:hover{color:#09483E}
.wrap{max-width:40rem;margin:0 auto;padding:0 16px 96px}
header.top{padding:20px 4px 12px}
h1{margin:0;font-size:26px;font-weight:650;letter-spacing:-.01em}
.sub{margin:4px 0 0;font-size:13px;color:#56605A}
h2{margin:18px 0 10px;font-size:18px;font-weight:650}
h2.cap{font-size:13px;color:#0E6B5C;text-transform:uppercase;letter-spacing:.06em}
.card{background:#fff;border:1px solid #E2E5DF;border-radius:14px;padding:12px 14px}
.list{background:#fff;border:1px solid #E2E5DF;border-radius:14px;padding:2px 14px}
.list>*{display:block;padding:10px 0;border-bottom:1px solid #EEF0EB}
.list>*:last-child{border-bottom:0}
.row{display:flex;gap:12px;align-items:center}
.grow{flex:1;min-width:0}
.t{font-weight:600}.m{font-size:13px;color:#56605A}
.stack{display:flex;flex-direction:column;gap:8px}
.date{width:48px;flex-shrink:0;text-align:center;border-radius:10px;background:#E7F2EF;
padding:6px 0}
.date b{display:block;font-size:20px}.date span{font-size:11px;font-weight:600;color:#0E6B5C}
.pill{display:inline-block;font-size:12px;font-weight:600;border-radius:14px;padding:4px 10px;
white-space:nowrap}
.on{background:#0E6B5C;color:#fff}.off{background:#fff;color:#37413B;border:1px solid #C9CFC6}
.warn{background:#FFF4E5;border:1px solid #F1D9B5;border-radius:14px;padding:12px 14px}
.warn h2{margin:0 0 6px;font-size:13px;color:#8A4508;text-transform:uppercase;
letter-spacing:.06em}
.lock{font-size:12px;color:#8A4508}
.chips{display:flex;gap:8px;flex-wrap:wrap;margin:0 0 12px}
.chips a{min-height:36px;display:inline-flex;align-items:center;padding:0 14px;
border-radius:18px;border:1px solid #C9CFC6;background:#fff;color:#37413B;font-size:13px}
.chips a[aria-current]{background:#18211C;color:#fff;border-color:#18211C;font-weight:600}
form.search{display:flex;gap:8px;margin:0 0 10px}
form.search input{flex:1;min-width:0;min-height:44px;border:1px solid #D5DAD2;
border-radius:12px;padding:0 12px;font:inherit;background:#fff}
button{min-height:44px;padding:0 16px;border-radius:12px;border:0;background:#0E6B5C;
color:#fff;font:600 15px inherit;cursor:pointer}
.grid{display:grid;grid-template-columns:repeat(3,minmax(0,1fr));gap:8px}
.grid a{background:#fff;border:1px solid #E2E5DF;border-radius:12px;padding:10px;color:#18211C}
.grid b{display:block;font-size:20px}
.empty{color:#56605A;font-size:14px;padding:12px 0}
.note{font-size:12px;color:#56605A;margin:10px 0 0}
nav.tabs{position:fixed;left:0;right:0;bottom:0;background:#fff;border-top:1px solid #E2E5DF;
display:flex;justify-content:center;padding:4px 6px calc(10px + env(safe-area-inset-bottom))}
nav.tabs a{flex:1;max-width:8rem;min-height:52px;display:flex;flex-direction:column;
align-items:center;justify-content:center;gap:3px;font-size:11px;font-weight:500;
color:#56605A}
nav.tabs a[aria-current]{color:#0E6B5C;font-weight:650}
nav.tabs svg{width:22px;height:22px;fill:none;stroke:currentColor;stroke-width:1.8;
stroke-linecap:round;stroke-linejoin:round}
"""

_TABS: Final = (
    ("home", "Home", "/app", '<path d="M4 11l8-7 8 7v9h-5v-6H9v6H4z"/>'),
    (
        "parents",
        "Parents",
        "/app/parents",
        '<circle cx="8" cy="8" r="3"/><circle cx="16" cy="9" r="2.5"/>'
        '<path d="M2.5 20c0-3.5 2.5-6 5.5-6s5.5 2.5 5.5 6M14 14.5c3 0 7 1.5 7 5.5"/>',
    ),
    (
        "documents",
        "Documents",
        "/app/documents",
        '<path d="M6 3h8l4 4v14H6z"/><path d="M14 3v4h4M9 12h6M9 16h6"/>',
    ),
    (
        "dates",
        "Dates",
        "/app/dates",
        '<rect x="4" y="5" width="16" height="15" rx="2"/><path d="M4 10h16M9 3v4M15 3v4"/>',
    ),
    ("activity", "Activity", "/app/activity", '<path d="M3 12h4l3-7 4 14 3-7h4"/>'),
)


def page(title: str, body: str, active: str | None = None) -> str:
    nav = ""
    if active is not None:
        links = "".join(
            f'<a href="{href}"{" aria-current=page" if key == active else ""}>'
            f'<svg viewBox="0 0 24 24" aria-hidden="true">{icon}</svg>{label}</a>'
            for key, label, href, icon in _TABS
        )
        nav = f'<nav class="tabs" aria-label="Main">{links}</nav>'
    return (
        "<!DOCTYPE html><html lang=en><head><meta charset=utf-8>"
        '<meta name=viewport content="width=device-width,initial-scale=1">'
        '<meta name=robots content="noindex,nofollow">'
        f"<title>{_e(title)} · Family Vault</title><style>{_CSS}</style></head><body>"
        f'<div class="wrap">{body}</div>{nav}</body></html>'
    )


def _header(title: str, sub: str) -> str:
    return f'<header class="top"><h1>{_e(title)}</h1><p class="sub">{_e(sub)}</p></header>'


def _date_box(when: dt.date) -> str:
    return (
        f'<div class="date" aria-hidden="true"><span>{when.strftime("%b").upper()}</span>'
        f"<b>{when.day:02d}</b></div>"
    )


def _due_row(due: Due, today: dt.date) -> str:
    meta = [due.person, _rupees(due.amount), _days_text((due.due_on - today).days)]
    state = (
        '<span class="pill on">Reminder on</span>'
        if due.reminder_on
        else '<span class="pill off">Reminder off</span>'
    )
    if due.done:
        state = '<span class="pill off">Done</span>'
    return (
        f'<div class="card row">{_date_box(due.due_on)}<div class="grow">'
        f'<div class="t">{_e(_due_label(due))}</div>'
        f'<div class="m">{_e(" · ".join(part for part in meta if part))}</div></div>'
        f"{state}</div>"
    )


# ---- pages ---------------------------------------------------------------------------


def home(index: Index, member: Member, today: dt.date) -> str:
    soon = [
        due
        for due in index.dates
        if not due.done and 0 <= (due.due_on - today).days <= UPCOMING_DAYS
    ]
    look = [due for due in soon if not due.reminder_on and due.kind != BIRTHDAY]
    body = [_header(f"Hello, {first_name(member.name)}", f"{len(index.docs)} papers in the vault")]
    if look:
        items = "".join(
            f'<a class="row" href="/app/dates" style="color:#18211C;min-height:28px">'
            f'<span class="grow">Reminder is off: {_e(_due_label(due))}, '
            f"{_e(due.due_on.strftime('%d %b'))}</span><span aria-hidden=true>›</span></a>"
            for due in look
        )
        body.append(
            f'<section class="warn"><h2>Needs a look · {len(look)}</h2>'
            f'<div class="stack">{items}</div></section>'
        )
    body.append(
        f'<h2>Coming up · next {UPCOMING_DAYS} days <a href="/app/dates" class="m">'
        "All dates</a></h2>"
    )
    if soon:
        body.append('<div class="stack">' + "".join(_due_row(d, today) for d in soon) + "</div>")
    else:
        body.append('<p class="empty">Nothing due in the next two months.</p>')
    body.append("<h2>Recently filed</h2>")
    recent = sorted(index.docs, key=lambda doc: doc.added_on, reverse=True)[:RECENT_FILED]
    if recent:
        rows = "".join(
            f'<a href="/app/documents?{urlencode({"q": doc.title})}" style="color:#18211C">'
            f'<div class="t">{_e(doc.title)}</div><div class="m">{_e(_filed_meta(doc))}</div></a>'
            for doc in recent
        )
        body.append(f'<div class="list">{rows}</div>')
    else:
        body.append('<p class="empty">Nothing filed yet. Send the bot a photo or PDF.</p>')
    return page("Home", "".join(body), "home")


def parents_page(index: Index, people: list[str], who: str) -> str:
    if not people:
        empty = _header("Parents", "Nobody yet") + (
            '<p class="empty">Add your parents to the Members tab with the role "parent".</p>'
        )
        return page("Parents", empty, "parents")
    chosen = next((name for name in people if same_person(name, who)), people[0])
    chips = "".join(
        f'<a href="/app/parents?{urlencode({"who": name})}"'
        f"{' aria-current=page' if name == chosen else ''}>{_e(first_name(name))}</a>"
        for name in people
    )
    docs = [doc for doc in index.docs if same_person(doc.person, chosen)]
    body = [
        f'<nav class="chips" aria-label="Parent" style="margin-top:20px">{chips}</nav>',
        _header(chosen, f"{len(docs)} papers"),
        "<h2>Papers</h2>",
    ]
    counts = Counter(doc.category or "other" for doc in docs)
    if counts:
        cells = "".join(
            f'<a href="/app/documents?{urlencode({"who": chosen, "q": cat})}">'
            f'<b>{n}</b><span class="m">{_e(cat.capitalize())}</span></a>'
            for cat, n in counts.most_common()
        )
        body.append(f'<div class="grid">{cells}</div>')
    else:
        body.append('<p class="empty">No papers filed for them yet.</p>')

    facts = [fact for fact in index.facts if same_person(fact.person, chosen)]
    body.append("<h2>Key facts</h2>")
    if facts:
        rows = []
        for fact in facts:
            opener = (
                '<a href="/app/open?tab=Facts" style="white-space:nowrap;font-size:13px">'
                "Open in Sheet</a>"
                if fact.sensitive
                else ""
            )
            rows.append(
                f'<div class="row"><div class="grow"><div class="m">{_e(fact.topic)}</div>'
                f'<div class="t">{_e(fact.value)}</div></div>{opener}</div>'
            )
        body.append(f'<div class="list">{"".join(rows)}</div>')
        body.append(
            '<p class="note">Id numbers show the last 4 only. The full number is in your '
            "Google Sheet.</p>"
        )
    else:
        body.append('<p class="empty">Tell the bot a fact, like a doctor\'s number.</p>')

    meds = [
        row
        for row in index.medicines
        if same_person(row[0], chosen)
        and row[1].strip()
        and row[5].strip().lower() not in ("no", "false")
    ]
    if meds:
        med_rows = "".join(
            f'<div><div class="t">{_e(name)}</div>'
            f'<div class="m">{_e(" · ".join(p for p in (dose, schedule) if p))}</div></div>'
            for _, name, dose, schedule, *_ in meds
        )
        body.append(f'<h2>Medicines</h2><div class="list">{med_rows}</div>')

    contacts = [
        row
        for row in index.contacts
        if row[1].strip() and (not row[0].strip() or same_person(row[0], chosen))
    ]
    if contacts:
        contact_rows = []
        for _, name, role, phone, *_ in contacts:
            digits = "".join(ch for ch in phone if ch.isdigit() or ch == "+")
            call = f'<a href="tel:{quote(digits)}" class="t">Call</a>' if digits else ""
            contact_rows.append(
                f'<div class="row"><div class="grow"><div class="t">{_e(name)}</div>'
                f'<div class="m">{_e(role)}</div></div>{call}</div>'
            )
        body.append(f'<h2>Doctors and contacts</h2><div class="list">{"".join(contact_rows)}</div>')
    return page("Parents", "".join(body), "parents")


def documents_page(index: Index, who: str, query: str) -> str:
    people = list(dict.fromkeys(doc.person for doc in index.docs if doc.person.strip()))
    needle = query.strip().lower()
    shown = [
        doc
        for doc in index.docs
        if (not who or same_person(doc.person, who))
        and (
            not needle or needle in f"{doc.title} {doc.summary} {doc.category} {doc.person}".lower()
        )
    ]
    shown.sort(key=lambda doc: doc.added_on, reverse=True)

    def chip(label: str, value: str) -> str:
        params = {k: v for k, v in (("who", value), ("q", query)) if v}
        current = " aria-current=page" if (value == who) else ""
        return f'<a href="/app/documents?{urlencode(params)}"{current}>{_e(label)}</a>'

    chips = chip("All", "") + "".join(chip(first_name(p), p) for p in people)
    hidden_who = f'<input type="hidden" name="who" value="{_e(who)}">' if who else ""
    body = [
        _header("Documents", f"{len(index.docs)} papers in the Family Vault, in Google Drive"),
        '<form class="search" method="get" action="/app/documents" role="search">'
        '<label for="q" style="position:absolute;left:-9999px">Search documents</label>'
        f'<input id="q" type="search" name="q" value="{_e(query)}" '
        'placeholder="Search: LIC, PAN, insurance">'
        f"{hidden_who}<button>Search</button></form>",
        f'<nav class="chips" aria-label="Whose papers">{chips}</nav>',
    ]
    if not shown:
        body.append('<p class="empty">No papers match. Ask the bot on WhatsApp, it may know.</p>')
    for doc in shown:
        foot = (
            '<span class="lock">Sensitive · opens in Drive only</span>'
            if doc.sensitive
            else f'<span class="m">Filed {_e(doc.added_on)}</span>'
        )
        opener = (
            f'<a href="{_e(open_url(doc))}" class="t" style="font-size:13px">Open in Drive</a>'
            if doc.file_id and _safe_url(doc.link)
            else ""
        )
        tag = " · ".join(p for p in (first_name(doc.person), doc.category.capitalize()) if p)
        body.append(
            '<article class="card stack" style="margin-bottom:8px;gap:6px">'
            f'<div class="row" style="align-items:flex-start"><div class="grow t">{_e(doc.title)}'
            f'</div><span class="pill off">{_e(tag)}</span></div>'
            f'<div class="m">{_e(doc.summary)}</div>'
            f'<div class="row" style="justify-content:space-between">{foot}{opener}</div>'
            "</article>"
        )
    return page("Documents", "".join(body), "documents")


def dates_page(index: Index, today: dt.date) -> str:
    body = [_header("Dates", "Dates as on the papers, in India time")]
    upcoming = [due for due in index.dates if due.due_on >= today]
    if not upcoming:
        body.append('<p class="empty">No dates coming up.</p>')
    month = ""
    for due in upcoming:
        label = due.due_on.strftime("%B %Y")
        if label != month:
            month = label
            body.append(f'<h2 class="cap">{_e(label)}</h2>')
        body.append(f'<div style="margin-bottom:8px">{_due_row(due, today)}</div>')
    body.append(
        '<p class="note">When a reminder is on, the bot tells everyone on WhatsApp: 6 months, '
        "3 months, 30 days and 7 days before a paper expires, 2 days before a birthday and on "
        "the day, and 30, 7 and 1 day before anything else.</p>"
    )
    return page("Dates", "".join(body), "dates")


_ACTIONS: Final = {
    "added": "filed",
    "sent again": "sent a copy we already had:",
    "removed copy": "removed an extra copy:",
    "saved": "saved a fact:",
    "sent": "got this on WhatsApp:",
    "link": "opened",
    "read": "asked about",
    "signed in": "signed in to the dashboard",
    "welcomed": "started using the bot",
}


def activity_page(index: Index) -> str:
    body = [_header("Activity", "Everything that happened in the family vault, newest first")]
    seen_reminders: set[tuple[str, str]] = set()
    entries: list[tuple[str, str]] = []
    for time_, who, action, what, *_ in reversed(index.log):
        day = time_[:10]
        if action == "reminded":
            # One row per member per date: show it once.
            if (day, what) in seen_reminders:
                continue
            seen_reminders.add((day, what))
            entries.append((day, f"<b>Bot</b> sent a reminder: {_e(what)}"))
        else:
            verb = _ACTIONS.get(action, action)
            thing = "" if action == "signed in" else f" {_e(what)}"
            entries.append((time_, f"<b>{_e(who)}</b> {_e(verb)}{thing}"))
        if len(entries) >= ACTIVITY_ROWS:
            break
    if not entries:
        body.append('<p class="empty">Nothing yet.</p>')
    current = ""
    rows: list[str] = []
    for when, text in entries:
        day = when[:10]
        if day != current:
            if rows:
                body.append(f'<div class="list">{"".join(rows)}</div>')
                rows = []
            current = day
            body.append(f'<h2 class="cap">{_e(_day_label(day))}</h2>')
        clock = when[11:16]
        rows.append(f'<div><div>{text}</div><div class="m">{_e(clock)}</div></div>')
    if rows:
        body.append(f'<div class="list">{"".join(rows)}</div>')
    body.append(
        '<p class="note">This is the Log tab of your Family Index Sheet. Every sign-in and '
        "every sensitive paper opened is written there.</p>"
        '<form method="post" action="/app/logout" style="margin-top:16px">'
        '<button style="background:#fff;color:#37413B;border:1px solid #C9CFC6">Sign out'
        "</button></form>"
    )
    return page("Activity", "".join(body), "activity")


# ---- sign-in pages -------------------------------------------------------------------


def login_page(token: str) -> str:
    """A button, not an automatic sign-in, so link previews can't use up the link."""
    body = (
        _header("Family Vault", "Your family's papers, dates and facts")
        + '<form method="post" action="/app/login" class="card stack">'
        f'<input type="hidden" name="t" value="{_e(token)}">'
        "<p style=margin:0>You'll stay signed in on this device for 7 days.</p>"
        "<button>Open the family dashboard</button></form>"
    )
    return page("Sign in", body)


def signed_out_page(reason: str = "") -> str:
    body = _header("Family Vault", reason or "You're signed out") + (
        '<div class="card"><p style="margin:0">Send <b>dashboard</b> to the family bot on '
        "WhatsApp and it will reply with a sign-in link. Links work once, for 15 minutes."
        "</p></div>"
    )
    return page("Signed out", body)
