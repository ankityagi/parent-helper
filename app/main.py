"""The alpha app: WhatsApp webhook, Drive connect, and (later) the daily reminder job."""

import contextlib
import dataclasses
import datetime as dt
import hmac
import html
from dataclasses import dataclass, field
from urllib.parse import parse_qs, urlencode

from fastapi import BackgroundTasks, FastAPI, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, PlainTextResponse, RedirectResponse, Response

from app import dashboard, pages, replies
from app.answer import Answerer, ClaudeAnswerer
from app.config import Settings, get_settings
from app.conversation import handle_button, handle_text
from app.dedupe import remove_copies
from app.drive import folder_url, sheet_url
from app.family import WELCOMED, Family, GoogleFamily, SeenMessages, VaultNotConnected, Welcomed
from app.google_auth import GoogleOAuth, check_state, make_state
from app.intake import FILEABLE_TYPES, INDIA, already_filed, file_document
from app.llm import ClaudeExtractor, Extractor
from app.log import log_event
from app.notify import send_due_reminders, tell_family_about_filing
from app.queue import (
    RETRY_HEADER,
    SIGNATURE_HEADER,
    CloudTasksQueue,
    FileQueue,
    check_task,
    is_last_try,
)
from app.scan import Scanned, scan_filed_papers
from app.sheet import Member, find_member
from app.state import FileStateStore, MemoryStateStore, SecretManagerStateStore, StateStore
from app.web_auth import (
    COOKIE,
    LINK_SECONDS,
    SESSION_SECONDS,
    Signer,
    UsedLinks,
    is_dashboard_request,
    signing_key,
)
from app.whatsapp import (
    IncomingMessage,
    Messenger,
    SendError,
    WhatsAppClient,
    parse_messages,
    verify_signature,
)


@dataclass
class Services:
    settings: Settings
    messenger: Messenger
    family: Family
    extractor: Extractor | None = None
    answerer: Answerer | None = None
    seen: SeenMessages = field(default_factory=SeenMessages)
    told_strangers: set[str] = field(default_factory=set)
    used_links: UsedLinks = field(default_factory=UsedLinks)
    welcomed: Welcomed = field(default_factory=Welcomed)
    file_queue: FileQueue | None = None

    @property
    def signer(self) -> Signer | None:
        key = signing_key(
            self.settings.dashboard_secret.get_secret_value(),
            self.settings.admin_connect_key.get_secret_value(),
        )
        return Signer(key) if key else None


def build_services(settings: Settings) -> Services:
    store: StateStore
    if settings.state_backend == "memory":
        store = MemoryStateStore()
    elif settings.state_backend == "file":
        store = FileStateStore(settings.state_file)
    else:
        store = SecretManagerStateStore(settings.gcp_project, settings.state_secret_id)
    oauth = GoogleOAuth(
        settings.google_client_id,
        settings.google_client_secret.get_secret_value(),
        f"{settings.public_base_url.rstrip('/')}/oauth/callback",
    )
    messenger = WhatsAppClient(
        settings.whatsapp_access_token.get_secret_value(),
        settings.whatsapp_phone_number_id,
        settings.graph_api_version,
    )
    api_key = settings.anthropic_api_key.get_secret_value()
    extractor = ClaudeExtractor(api_key, settings.extraction_model) if api_key else None
    answerer = ClaudeAnswerer(api_key, settings.extraction_model) if api_key else None
    file_queue = None
    if settings.file_queue:
        file_queue = CloudTasksQueue(
            settings.file_queue,
            f"{settings.public_base_url.rstrip('/')}/tasks/file",
            settings.whatsapp_app_secret.get_secret_value(),
        )
    return Services(
        settings=settings,
        messenger=messenger,
        family=GoogleFamily(oauth, store),
        extractor=extractor,
        answerer=answerer,
        file_queue=file_queue,
    )


def handle_message(services: Services, message: IncomingMessage) -> None:
    """Runs after the webhook has answered Meta. Message text never leaves memory."""
    try:
        _handle(services, message)
    except SendError as error:
        log_event(
            "send_failed",
            severity="ERROR",
            wa_message_id=message.id,
            http_status=error.http_status,
            error_code=error.error_code,
        )
    except VaultNotConnected:
        log_event("vault_not_connected", severity="WARNING", wa_message_id=message.id)
    except Exception as error:
        # Drive, Sheets or the token failed. Say sorry once; never log the content.
        log_event(
            "intake_failed",
            severity="ERROR",
            wa_message_id=message.id,
            error_type=type(error).__name__,
        )
        _say_sorry(services, message)


def _say_sorry(services: Services, message: IncomingMessage) -> None:
    member = find_member(services.family.members() or {}, message.sender)
    if member is not None:
        with contextlib.suppress(SendError):
            services.messenger.send_text(
                message.sender, replies.in_language(replies.FAILED, member.language)
            )


def goes_to_queue(services: Services, message: IncomingMessage) -> bool:
    return (
        services.file_queue is not None
        and message.type in FILEABLE_TYPES
        and not message.group_id
        and not services.settings.echo_mode
    )


def handle_queued_file(services: Services, message: IncomingMessage, last_try: bool) -> bool:
    """One try at a queued photo or document. False asks the queue to try again later."""
    try:
        _handle(services, message, queued=True)
    except VaultNotConnected:
        log_event("vault_not_connected", severity="WARNING", wa_message_id=message.id)
    except Exception as error:
        log_event(
            "queued_file_failed",
            severity="ERROR" if last_try else "WARNING",
            wa_message_id=message.id,
            error_type=type(error).__name__,
            action="gave_up" if last_try else "retry",
        )
        if not last_try:
            return False
        with contextlib.suppress(Exception):
            _say_sorry(services, message)
    return True


def _handle(services: Services, message: IncomingMessage, queued: bool = False) -> None:
    # A queued file comes back under the same id when it is retried; the Log tab says
    # whether it was already filed.
    if not queued and not services.seen.first_time(message.id):
        log_event("message_duplicate", wa_message_id=message.id)
        return
    if message.group_id:
        # Groups arrive in Phase 2, once the number has Official Business Account status.
        log_event("group_message_ignored", wa_message_id=message.id)
        return
    if services.settings.echo_mode:
        log_event("message_received", wa_message_id=message.id, message_type=message.type)
        services.messenger.send_text(message.sender, replies.echo(message.type, message.text))
        return
    members = services.family.members()
    if members is None:
        log_event("vault_not_connected", severity="WARNING", wa_message_id=message.id)
        return
    member = find_member(members, message.sender)
    if member is None:
        # Someone may have just been added to the Members tab: read it again once.
        members = services.family.members(refresh=True) or members
        member = find_member(members, message.sender)
    if member is not None and member.number != message.sender:
        # Typed without the country code: always answer the number WhatsApp gave us.
        member = dataclasses.replace(member, number=message.sender)
    log_event(
        "message_received",
        wa_message_id=message.id,
        message_type=message.type,
        known_sender=member is not None,
        member_role=member.role if member else None,
    )
    if member is None:
        if message.sender not in services.told_strangers:
            services.told_strangers.add(message.sender)
            services.messenger.send_text(message.sender, replies.STRANGER)
        return
    first_contact = services.welcomed.claim(services.family, member.name)
    if welcome_if_needed(services, member, message, first_contact):
        return
    if message.type == "text" and is_dashboard_request(message.text):
        send_dashboard_link(services, member, message.id)
        return
    if message.button_id:
        handle_button(services.family, services.messenger, member, message)
        return
    if message.type == "text":
        if services.answerer is None or not (message.text or "").strip():
            if not first_contact:
                services.messenger.send_text(
                    message.sender, replies.welcome(member.name, member.language)
                )
            return
        people = [known.name for known in members.values()]
        handle_text(services.family, services.messenger, services.answerer, member, message, people)
        return
    if services.extractor is None:
        if not first_contact:
            services.messenger.send_text(
                message.sender, replies.welcome(member.name, member.language)
            )
        return
    if queued and already_filed(services.family, message.id):
        log_event("message_duplicate", wa_message_id=message.id)
        return
    filed = file_document(
        services.family, services.messenger, services.extractor, member, members, message
    )
    if filed is not None:
        tell_family_about_filing(services.messenger, member, members, filed.title, filed.person)


def welcome_if_needed(
    services: Services, member: Member, message: IncomingMessage, first_contact: bool
) -> bool:
    """Send the welcome on a member's first message, and on "hi" or "help".

    True when the message was only a greeting, so there's nothing else to do with it.
    On first contact anything else (a paper, a question) is still handled after it.
    """
    asked = message.type == "text" and replies.is_help_request(message.text)
    if not (first_contact or asked):
        return False
    services.messenger.send_text(member.number, replies.welcome(member.name, member.language))
    log_event("welcome_sent", wa_message_id=message.id, action="first" if first_contact else "help")
    if first_contact:
        moment = dt.datetime.now(INDIA).isoformat(timespec="seconds")
        try:
            services.family.append_rows("Log", [[moment, member.name, WELCOMED, "", message.id]])
        except Exception as error:  # the welcome went out; a missing row only means a repeat
            log_event("welcome_log_failed", severity="WARNING", error_type=type(error).__name__)
    return asked


def send_dashboard_link(services: Services, member: Member, message_id: str) -> None:
    signer = services.signer
    if signer is None:
        text = replies.in_language(replies.DASHBOARD_OFF, member.language)
    else:
        token = signer.make("link", member.number, LINK_SECONDS)
        base = services.settings.public_base_url.rstrip("/")
        link = f"{base}/app/login?{urlencode({'t': token})}"
        text = replies.in_language(replies.DASHBOARD_LINK, member.language).format(link=link)
    log_event("dashboard_link", wa_message_id=message_id, action="sent" if signer else "off")
    services.messenger.send_text(member.number, text)


# Pages hold family data: never cache them, never send a Referer, never frame them.
_PRIVATE_HEADERS = {
    "Cache-Control": "no-store",
    "Referrer-Policy": "no-referrer",
    "X-Frame-Options": "DENY",
    "X-Content-Type-Options": "nosniff",
    "Content-Security-Policy": (
        "default-src 'none'; style-src 'unsafe-inline'; form-action 'self'; "
        "frame-ancestors 'none'; base-uri 'none'"
    ),
}


def _html(body: str, status: int = 200) -> HTMLResponse:
    return HTMLResponse(body, status_code=status, headers=_PRIVATE_HEADERS)


def create_app(services: Services | None = None) -> FastAPI:
    app = FastAPI(title="Parent Helper", docs_url=None, redoc_url=None, openapi_url=None)

    def svc() -> Services:
        if services is not None:
            return services
        if not hasattr(app.state, "services"):
            app.state.services = build_services(get_settings())
        built: Services = app.state.services
        return built

    def cron_members(request: Request) -> dict[str, Member]:
        """Everyone on the list, for a caller with the admin key in X-Cron-Key."""
        services_ = svc()
        key = services_.settings.admin_connect_key.get_secret_value()
        given = request.headers.get("x-cron-key", "")
        if not key or not hmac.compare_digest(given, key):
            raise HTTPException(status_code=403)
        members = services_.family.members(refresh=True)
        if members is None:
            raise HTTPException(status_code=503, detail="Drive is not connected")
        return members

    def scan(members: dict[str, Member]) -> Scanned:
        services_ = svc()
        if services_.extractor is None:
            return Scanned(read=0, left=0)
        people = [member.name for member in members.values()]
        day = dt.datetime.now(INDIA).date()
        return scan_filed_papers(services_.family, services_.extractor, people, day)

    @app.post("/cron/scan")
    def cron_scan(request: Request) -> dict[str, int]:
        """Look for dates in papers filed before reminders were automatic. Sends nothing."""
        return dataclasses.asdict(scan(cron_members(request)))

    @app.post("/cron/reminders")
    def cron_reminders(request: Request) -> dict[str, int]:
        """Called once a day by Cloud Scheduler."""
        members = cron_members(request)
        services_ = svc()
        now = dt.datetime.now(INDIA)
        try:
            # Before the reminders, so a paper filed twice doesn't remind twice.
            removed = remove_copies(services_.family, now)
        except Exception as error:  # reminders matter more; the next run tries again
            log_event("remove_copies_failed", severity="ERROR", error_type=type(error).__name__)
            removed = 0
        sent = send_due_reminders(services_.family, services_.messenger, members, now.date())
        try:
            scanned = scan(members).read
        except Exception as error:  # the reminders are out; the next run tries again
            log_event("scan_failed", severity="ERROR", error_type=type(error).__name__)
            scanned = 0
        return {"sent": sent, "copies_removed": removed, "papers_scanned": scanned}

    @app.get("/", response_class=HTMLResponse)
    def home() -> str:
        return pages.HOME

    @app.get("/privacy", response_class=HTMLResponse)
    def privacy() -> str:
        return pages.PRIVACY

    @app.get("/terms", response_class=HTMLResponse)
    def terms() -> str:
        return pages.TERMS

    # Cloud Run's front end answers /healthz itself, so check /health there.
    @app.get("/health", response_class=PlainTextResponse)
    @app.get("/healthz", response_class=PlainTextResponse)
    def healthz() -> str:
        return "ok"

    @app.get("/webhook", response_class=PlainTextResponse)
    def verify_webhook(
        mode: str = Query("", alias="hub.mode"),
        token: str = Query("", alias="hub.verify_token"),
        challenge: str = Query("", alias="hub.challenge"),
    ) -> str:
        expected = svc().settings.whatsapp_verify_token.get_secret_value()
        if mode == "subscribe" and token == expected:
            return challenge
        raise HTTPException(status_code=403)

    @app.post("/webhook")
    async def receive_webhook(request: Request, background: BackgroundTasks) -> dict[str, str]:
        services_ = svc()
        body = await request.body()
        secret = services_.settings.whatsapp_app_secret.get_secret_value()
        if not verify_signature(secret, body, request.headers.get("x-hub-signature-256")):
            log_event("webhook_bad_signature", severity="WARNING", http_status=401)
            raise HTTPException(status_code=401)
        messages = parse_messages(await request.json())
        queued = [message for message in messages if goes_to_queue(services_, message)]
        if services_.file_queue is not None:
            try:
                for message in queued:
                    await run_in_threadpool(services_.file_queue.add, message)
            except Exception as error:
                # Not saved, so don't say "received": Meta sends it again after a 503.
                log_event("queue_failed", severity="ERROR", error_type=type(error).__name__)
                raise HTTPException(status_code=503) from error
        for message in messages:
            if message not in queued:
                background.add_task(handle_message, services_, message)
        log_event("webhook_received", count=len(messages))
        return {"status": "ok"}

    @app.post("/tasks/file")
    async def file_task(request: Request) -> dict[str, str]:
        """Called by the Cloud Tasks queue, once per photo or document."""
        services_ = svc()
        body = await request.body()
        secret = services_.settings.whatsapp_app_secret.get_secret_value()
        if not check_task(secret, body, request.headers.get(SIGNATURE_HEADER)):
            raise HTTPException(status_code=403)
        message = IncomingMessage.model_validate_json(body)
        last_try = is_last_try(request.headers.get(RETRY_HEADER))
        if not await run_in_threadpool(handle_queued_file, services_, message, last_try):
            raise HTTPException(status_code=500, detail="Try again")
        return {"status": "ok"}

    @app.get("/connect")
    def connect(key: str = "") -> RedirectResponse:
        if not svc().settings.google_configured:
            raise HTTPException(status_code=503, detail="Google sign-in is not set up yet")
        admin_key = svc().settings.admin_connect_key.get_secret_value()
        if not key or key != admin_key:
            raise HTTPException(status_code=403)
        return RedirectResponse(svc().family.connect_url(make_state(admin_key)))

    @app.get("/oauth/callback", response_class=HTMLResponse)
    def oauth_callback(code: str = "", state: str = "", error: str = "") -> str:
        if not svc().settings.google_configured:
            raise HTTPException(status_code=503, detail="Google sign-in is not set up yet")
        admin_key = svc().settings.admin_connect_key.get_secret_value()
        if error or not code or not check_state(admin_key, state):
            raise HTTPException(status_code=400, detail="Google sign-in did not complete")
        vault = svc().family.finish_connect(code)
        log_event("drive_connected", action="connect")
        folder = html.escape(folder_url(vault.folder_id))
        index = html.escape(sheet_url(vault.sheet_id))
        return (
            "<h1>Family Vault connected</h1>"
            f'<p>Your documents will go in <a href="{folder}">the Family Vault folder</a>.</p>'
            f'<p>Next, add everyone to the Members tab of <a href="{index}">the Family Index</a>'
            " (name, WhatsApp number with country code, role, language).</p>"
        )

    # ---- Family dashboard ------------------------------------------------------------

    def current_member(request: Request) -> Member | None:
        services_ = svc()
        signer = services_.signer
        cookie = request.cookies.get(COOKIE, "")
        if signer is None or not cookie:
            return None
        found = signer.read(cookie, "session")
        if found is None:
            return None
        members = services_.family.members()
        # Removing someone from the Members tab signs them out.
        return find_member(members, found[0]) if members else None

    def signed_out() -> HTMLResponse:
        response = _html(dashboard.signed_out_page(), 401)
        response.delete_cookie(COOKIE, path="/app")
        return response

    def today() -> dt.date:
        return dt.datetime.now(INDIA).date()

    @app.get("/app/login", response_class=HTMLResponse)
    def login_form(t: str = "") -> HTMLResponse:
        signer = svc().signer
        found = signer.read(t, "link") if signer else None
        if found is None or svc().used_links.seen(found[1]):
            return _html(dashboard.signed_out_page("That link has expired"), 400)
        return _html(dashboard.login_page(t))

    @app.post("/app/login")
    async def login(request: Request) -> Response:
        services_ = svc()
        form = parse_qs((await request.body()).decode(errors="replace"))
        token = (form.get("t") or [""])[0]
        signer = services_.signer
        found = signer.read(token, "link") if signer else None
        if signer is None or found is None or not services_.used_links.use(found[1]):
            return _html(dashboard.signed_out_page("That link has expired"), 400)
        members = services_.family.members(refresh=True)
        member = find_member(members, found[0]) if members else None
        if member is None:
            return _html(dashboard.signed_out_page("You're not on the family's list"), 403)
        moment = dt.datetime.now(INDIA).isoformat(timespec="seconds")
        services_.family.append_rows("Log", [[moment, member.name, "signed in", "dashboard", ""]])
        log_event("dashboard_sign_in", member_role=member.role)
        response = RedirectResponse("/app", status_code=303, headers=_PRIVATE_HEADERS)
        response.set_cookie(
            COOKIE,
            signer.make("session", member.number, SESSION_SECONDS),
            max_age=SESSION_SECONDS,
            path="/app",
            secure=services_.settings.public_base_url.startswith("https://"),
            httponly=True,
            samesite="lax",
        )
        return response

    @app.post("/app/logout")
    def logout() -> Response:
        response = RedirectResponse("/app", status_code=303, headers=_PRIVATE_HEADERS)
        response.delete_cookie(COOKIE, path="/app")
        return response

    @app.get("/app", response_class=HTMLResponse)
    def app_home(request: Request) -> HTMLResponse:
        member = current_member(request)
        if member is None:
            return signed_out()
        index = dashboard.load_index(svc().family, ("Documents", "Dates"), today())
        return _html(dashboard.home(index, member, today()))

    @app.get("/app/parents", response_class=HTMLResponse)
    def app_parents(request: Request, who: str = "") -> HTMLResponse:
        if current_member(request) is None:
            return signed_out()
        family = svc().family
        index = dashboard.load_index(
            family, ("Documents", "Facts", "Medicines", "Contacts"), today()
        )
        people = dashboard.parents(family.members() or {}, index.docs)
        return _html(dashboard.parents_page(index, people, who))

    @app.get("/app/documents", response_class=HTMLResponse)
    def app_documents(request: Request, who: str = "", q: str = "") -> HTMLResponse:
        if current_member(request) is None:
            return signed_out()
        index = dashboard.load_index(svc().family, ("Documents",), today())
        return _html(dashboard.documents_page(index, who, q[:100]))

    @app.get("/app/dates", response_class=HTMLResponse)
    def app_dates(request: Request) -> HTMLResponse:
        if current_member(request) is None:
            return signed_out()
        index = dashboard.load_index(svc().family, ("Dates",), today())
        return _html(dashboard.dates_page(index, today()))

    @app.get("/app/activity", response_class=HTMLResponse)
    def app_activity(request: Request) -> HTMLResponse:
        if current_member(request) is None:
            return signed_out()
        index = dashboard.load_index(svc().family, ("Log",), today())
        return _html(dashboard.activity_page(index))

    @app.get("/app/open")
    def app_open(request: Request, f: str = "", tab: str = "") -> Response:
        """Write a Log row, then send the browser to the paper in Drive (or the Facts tab)."""
        member = current_member(request)
        if member is None:
            return signed_out()
        family = svc().family
        moment = dt.datetime.now(INDIA).isoformat(timespec="seconds")
        if tab == "Facts":
            target, title = family.tab_link("Facts"), "Facts tab"
        else:
            doc = next((d for d in dashboard.load_docs(family) if f and d.file_id == f), None)
            if doc is None or not doc.link.strip().startswith("https://"):
                raise HTTPException(status_code=404)
            target, title = doc.link.strip(), doc.title
        family.append_rows("Log", [[moment, member.name, "link", title, ""]])
        log_event("dashboard_open", action="facts" if tab == "Facts" else "document")
        return RedirectResponse(target, status_code=303, headers=_PRIVATE_HEADERS)

    return app


app = create_app()
