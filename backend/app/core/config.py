import ipaddress
import re
from functools import lru_cache
from typing import Literal
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import Field, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict
from sqlalchemy import URL

OBVIOUS_SECRETS = frozenset({"1234", "12345678", "123456789", "password", "admin", "changeme"})


def _is_weak_secret(value: str) -> bool:
    lowered = value.lower()
    return lowered.startswith("change-me") or len(value) < 8 or lowered in OBVIOUS_SECRETS


def is_weak_password(value: str) -> bool:
    """The same test production applies to its secrets, for a person's
    password: a placeholder, shorter than 8, or an obvious default."""
    return _is_weak_secret(value)


class Settings(BaseSettings):
    """All configuration comes from environment variables (see .env.example)."""

    model_config = SettingsConfigDict(extra="ignore")

    app_name: str = "PAMS API (PIMS Asset Management System)"
    app_env: Literal["development", "production", "test"] = "development"
    log_level: str = "INFO"
    log_json: bool = False
    cors_origins: list[str] = []

    postgres_user: str = "pims"
    postgres_password: str
    postgres_db: str = "pims"
    postgres_host: str = "db"
    postgres_port: int = 5432
    # Database connections each process may hold: pool + overflow. Every
    # process (2 API workers, scheduler, worker) has its own pool, and
    # Postgres allows 100 in all.
    db_pool_size: int = Field(default=10, ge=1)
    db_max_overflow: int = Field(default=20, ge=0)

    storage_backend: Literal["local"] = "local"
    storage_local_root: str = "/data/photos"

    # Photos are re-encoded to JPEG at upload: longest edge capped, EXIF stripped.
    photo_max_upload_mb: int = 15
    photo_max_dimension: int = 2000
    photo_thumbnail_dimension: int = 400

    # --- area checks ---
    # A photo this close (bits of a 64-bit picture hash) to one the same person
    # sent in the last AREA_CHECK_DUPLICATE_DAYS is refused as the same photo.
    area_check_duplicate_distance: int = Field(default=2, ge=0, le=16)
    area_check_duplicate_days: int = Field(default=7, ge=1)
    # A photo must be submitted within this long of being taken.
    area_check_photo_fresh_minutes: int = Field(default=30, ge=1)
    # Photos in one check. One: a check is a single photo, sent as it is taken.
    # The tables can hold more (a submission has many photos); raising this is
    # all it takes to accept more again.
    area_check_max_photos: int = Field(default=1, ge=1, le=10)
    # Photos whose faces are being blurred at once, in each API process; the
    # rest of a burst waits its turn. Measured on the DGX Spark (20 cores):
    # about 10 at once in all is the most the processor gives (1.1 photos a
    # second); 40 at once was three times slower than that, not faster.
    area_check_blur_concurrency: int = Field(default=5, ge=1, le=64)
    # Area-check uploads held in memory at once per API process (each up to
    # PHOTO_MAX_UPLOAD_MB) while they wait for the blur; past this, 503.
    area_check_upload_queue_max: int = Field(default=40, ge=1, le=1000)
    # The `worker` service: how many checks are sent to the vision model at once.
    # Measured on the DGX Spark on 2026-11-20 with qwen3-vl-30b, a burst of 200
    # checks of 2 photos each (about 31 checklist items a photo), the GPU at 96%
    # throughout: 4 at once = 350 photos an hour (39 s a photo); 8 = 490 an hour
    # (56 s a photo); 16 = 570 an hour (91 s a photo, the slowest 115 s). The
    # GPU is the limit, not this number: more at once mostly means each waits
    # longer. 8 is the best trade; item auto-fill and ANA share the same model
    # server and are slow while the queue is being worked through, at any setting.
    area_check_worker_concurrency: int = Field(default=8, ge=1, le=32)
    # Seconds the model may take over one photo. Must stay well above the time
    # a photo takes at the concurrency above: a photo that runs out of time is
    # put back and done again from the start, so too low a value makes a busy
    # queue slower, not faster (seen at 120 s with 8 at once before the answer
    # format was shortened).
    area_check_analysis_timeout_seconds: float = Field(default=300, gt=0)
    # Longest side, in pixels, of the picture the model is sent.
    area_check_analysis_max_dimension: int = Field(default=1600, ge=512, le=4000)
    # A job whose worker has been silent this long is given to another worker.
    area_check_job_lease_minutes: int = Field(default=15, ge=1)
    # Times a job is tried when the model server cannot be reached.
    area_check_job_max_attempts: int = Field(default=5, ge=1)

    # --- AI auto-fill (models served on this machine) ---
    # Vision model. Empty provider = AI auto-fill switched off.
    ai_vlm_provider: Literal["", "openai_compatible", "ollama"] = ""
    ai_vlm_base_url: str = ""
    ai_vlm_model: str = ""
    ai_vlm_api_key: str = ""
    # How to ask the server for JSON: a full schema, plain JSON mode, or prompt only.
    ai_vlm_json_mode: Literal["json_schema", "json_object", "none"] = "json_schema"
    # OCR model for the label / serial-plate photo. Optional.
    ai_ocr_provider: Literal["none", "openai_compatible"] = "none"
    ai_ocr_base_url: str = ""
    ai_ocr_model: str = ""
    ai_ocr_api_key: str = ""
    ai_ocr_prompt: str = "OCR:"
    ai_extraction_timeout_seconds: int = Field(default=60, ge=5, le=600)
    # Fields below this confidence are highlighted for the user to double-check.
    ai_low_confidence_threshold: float = Field(default=0.7, ge=0, le=1)
    ai_image_max_dimension: int = 1280
    ai_max_images: int = 4

    # --- Assistant (ANA) - chat over the inventory, same local-only rule ---
    ai_chat_enabled: bool = True
    # Empty = use the vision model's server (AI_VLM_*), when it is OpenAI-compatible.
    ai_chat_base_url: str = ""
    ai_chat_model: str = ""
    ai_chat_api_key: str = ""
    ai_chat_timeout_seconds: int = Field(default=60, ge=5, le=600)

    # --- Registering items ---
    # Fields that must be filled in when an item is registered (POST /items),
    # beyond the always-required category, name and department. A JSON list;
    # [] switches the rule off. They can be changed later but not cleared.
    # The hospital's own list (PIMS_Inventory_System_Master.xlsx, "Fields per
    # Category", 2026-11-26): make and location. Name, category and department
    # are always required.
    item_required_fields: list[str] = ["manufacturer", "location_id"]

    # --- Item lifecycle ---
    # true: a staff transfer waits for an admin. false: it is applied at once.
    transfer_approval_required: bool = True
    # An item with this many repairs within the window is flagged as a
    # replacement candidate.
    replacement_repair_threshold: int = Field(default=3, ge=1)
    replacement_repair_window_months: int = Field(default=12, ge=1)

    # Also counted as a replacement candidate on the dashboard: condition
    # rating at or below this.
    replacement_condition_max: int = Field(default=3, ge=1, le=10)
    # Replacement plan: a category with no replacement cost of its own is
    # estimated at the purchase price raised by this much a year (per cent).
    # The plan's screen can try another rate.
    budget_inflation_percent: float = Field(default=12.0, ge=0, le=100)
    # Planned maintenance: a task is "due soon" this many days ahead, and one
    # done up to this many days after its due date still counts as on time.
    pm_due_soon_days: int = Field(default=30, ge=1, le=365)
    pm_grace_days: int = Field(default=7, ge=0, le=90)

    # --- Reports and alerts ---
    # Printed at the top of every PDF report.
    organisation_name: str = "Pakistan Institute of Medical Sciences (PIMS), Islamabad"
    # "Today", report timestamps and the daily alert check use this time zone.
    app_timezone: str = "Asia/Karachi"
    # When the scheduler runs the daily alert check (HH:MM, app_timezone).
    alert_check_time: str = Field(default="07:00", pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    # How many days ahead of the date each kind of alert is raised.
    alert_warranty_lead_days: int = Field(default=30, ge=0, le=365)
    alert_calibration_lead_days: int = Field(default=14, ge=0, le=365)
    alert_amc_lead_days: int = Field(default=30, ge=0, le=365)
    alert_service_lead_days: int = Field(default=14, ge=0, le=365)
    # Extra delivery channels for new alerts (see app/notifications). Alerts
    # always appear in the app; this adds to that.
    alert_channels: list[str] = []

    # --- Push notifications (web push) ---
    # false = nothing is ever pushed; notifications still appear in the app.
    web_push_enabled: bool = True
    # The key pair that identifies this server to the browsers' push services
    # (VAPID, RFC 8292): base64url, as generated by ./run.sh. Without them
    # push is off as well.
    vapid_public_key: str = ""
    vapid_private_key: str = ""
    # Who a push service may contact about this server: mailto: or https:.
    vapid_subject: str = "mailto:pims-inventory@example.org"
    # The only hosts a push message may be sent to (the name itself or any
    # sub-domain): the push services of Chrome/Android, Firefox, Safari/iOS
    # and Edge. A device address anywhere else is refused.
    push_allowed_hosts: list[str] = [
        "fcm.googleapis.com",
        "updates.push.services.mozilla.com",
        "push.apple.com",
        "notify.windows.com",
    ]
    push_timeout_seconds: int = Field(default=10, ge=1, le=60)
    # How long a push service keeps a message for a device that is switched off.
    push_ttl_hours: int = Field(default=24, ge=0, le=672)
    # Notifications older than this are removed from people's inboxes.
    notification_keep_days: int = Field(default=90, ge=1)

    # --- Bulk import ---
    import_max_file_mb: int = Field(default=10, ge=1, le=100)
    # Data rows per file. One import is one request and one transaction.
    import_max_rows: int = Field(default=5000, ge=1, le=50000)

    # --- Hardening ---
    # Sign-in attempts: failures allowed for one username from one address
    # within the window, and the (higher) cap per address / per username.
    login_max_failures: int = Field(default=5, ge=1)
    login_ip_max_failures: int = Field(default=30, ge=1)
    login_window_minutes: int = Field(default=15, ge=1)
    # How long an Idempotency-Key is remembered.
    idempotency_key_ttl_hours: int = Field(default=48, ge=1)
    # Largest request accepted (uploads). JSON requests are capped at 1 MB.
    request_max_body_mb: int = Field(default=160, ge=1)
    # Send Strict-Transport-Security. Only when the site is served over HTTPS.
    hsts_enabled: bool = False
    # The interactive docs page (/api/v1/docs) loads Swagger UI from a public
    # CDN in the browser of whoever opens it. Switch it off in production; the
    # OpenAPI document itself (/api/v1/openapi.json) is always served.
    api_docs_enabled: bool = True
    # Trust X-Forwarded-For from the reverse proxy for the client address
    # (rate limiting, logs). Only behind a proxy that sets it.
    trust_proxy_headers: bool = False

    jwt_secret: str = Field(min_length=32)
    access_token_ttl_minutes: int = 15
    refresh_token_ttl_days: int = 14
    # A session not used for this many hours ends (0 = never): on a ward phone
    # shared by a shift, the next person cannot carry on as the last one.
    refresh_token_idle_hours: int = Field(default=12, ge=0, le=24 * 365)
    # Scan: another department's items one person may be shown per hour
    # (read-only, as the sticker says). Stops a script reading the inventory.
    scan_other_department_per_hour: int = Field(default=30, ge=0, le=10000)

    # Only read by `make seed`.
    seed_admin_username: str | None = None
    seed_admin_password: str | None = None
    seed_staff1_username: str | None = None
    seed_staff1_password: str | None = None
    seed_staff2_username: str | None = None
    seed_staff2_password: str | None = None

    @field_validator("ai_vlm_base_url", "ai_ocr_base_url", "ai_chat_base_url")
    @classmethod
    def _must_be_on_this_network(cls, url: str) -> str:
        """Enforces "no hospital data leaves the machine": photos may only be
        sent to this host, a docker service, or a private-network address."""
        if not url:
            return url
        host = urlsplit(url).hostname or ""
        try:
            address = ipaddress.ip_address(host)
            local = address.is_loopback or address.is_private or address.is_link_local
        except ValueError:
            # Not an IP: allow localhost, the docker host alias and bare
            # (dot-less) names such as compose services; refuse internet names.
            # A bare name must look like one: a number such as 134744072 is
            # an internet address written another way.
            local = host in {"localhost", "host.docker.internal"} or bool(
                re.fullmatch(r"[a-z][a-z0-9-]*", host)
            )
        if not local:
            raise ValueError(
                f"{host!r} is not a local address. AI models must run on this machine "
                "or its private network - hospital photos must not be sent elsewhere."
            )
        return url.rstrip("/")

    @model_validator(mode="after")
    def _no_weak_secrets_in_production(self) -> "Settings":
        """Development and test start with anything, placeholders included.
        Production refuses the values from .env.example (they are public: with
        that JWT_SECRET anyone could sign their own administrator token) and
        passwords that are short or obvious. The error names the setting, never
        its value."""
        if self.app_env != "production":
            return self
        secrets = {
            "JWT_SECRET": self.jwt_secret,
            "POSTGRES_PASSWORD": self.postgres_password,
            "SEED_ADMIN_PASSWORD": self.seed_admin_password,
            "SEED_STAFF1_PASSWORD": self.seed_staff1_password,
            "SEED_STAFF2_PASSWORD": self.seed_staff2_password,
        }
        weak = [name for name, value in secrets.items() if value and _is_weak_secret(value)]
        if weak:
            raise ValueError(
                f"{', '.join(weak)}: placeholder or weak value(s). APP_ENV=production "
                "needs real secrets: at least 8 characters, not starting with "
                '"change-me" and not an obvious default. Generate one with: '
                "openssl rand -hex 32"
            )
        return self

    @field_validator("vapid_subject")
    @classmethod
    def _contactable(cls, subject: str) -> str:
        if not subject.startswith(("mailto:", "https://")) or " " in subject:
            raise ValueError("VAPID_SUBJECT must be mailto:<address> or an https:// URL")
        return subject

    @field_validator("app_timezone")
    @classmethod
    def _known_timezone(cls, name: str) -> str:
        try:
            ZoneInfo(name)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError(f"{name!r} is not a time zone name (e.g. Asia/Karachi)") from None
        return name

    @field_validator("item_required_fields")
    @classmethod
    def _known_item_fields(cls, names: list[str]) -> list[str]:
        allowed = {
            "manufacturer", "model", "serial_number", "manufacture_date", "purchase_date",
            "purchase_cost", "supplier", "po_invoice_number", "funding_source",
            "warranty_expiry", "condition_rating", "location_id",
        }  # fmt: skip
        unknown = sorted(set(names) - allowed)
        if unknown:
            raise ValueError(f"Unknown item field(s) {unknown}; allowed: {sorted(allowed)}")
        return names

    @field_validator("alert_channels")
    @classmethod
    def _known_channels(cls, names: list[str]) -> list[str]:
        from app.notifications import SENDERS

        unknown = sorted(set(names) - set(SENDERS))
        if unknown:
            raise ValueError(f"Unknown alert channel(s) {unknown}; available: {sorted(SENDERS)}")
        return names

    @property
    def timezone(self) -> ZoneInfo:
        return ZoneInfo(self.app_timezone)

    @property
    def push_enabled(self) -> bool:
        return bool(self.web_push_enabled and self.vapid_public_key and self.vapid_private_key)

    @property
    def ai_enabled(self) -> bool:
        return bool(self.ai_vlm_provider and self.ai_vlm_base_url and self.ai_vlm_model)

    @property
    def chat_endpoint(self) -> tuple[str, str, str] | None:
        """(base url, model, api key) for the assistant, or None when it is off."""
        if not self.ai_chat_enabled:
            return None
        if self.ai_chat_base_url and self.ai_chat_model:
            return self.ai_chat_base_url, self.ai_chat_model, self.ai_chat_api_key
        if self.ai_vlm_provider == "openai_compatible" and self.ai_enabled:
            return self.ai_vlm_base_url, self.ai_vlm_model, self.ai_vlm_api_key
        return None

    @property
    def database_url(self) -> URL:
        return URL.create(
            "postgresql+psycopg",
            username=self.postgres_user,
            password=self.postgres_password,
            host=self.postgres_host,
            port=self.postgres_port,
            database=self.postgres_db,
        )

    # --- limits added 2026-11-23 (audit) -------------------------------------------
    # Pushes of one batch go out side by side, at most this many at once ...
    push_concurrency: int = Field(default=8, ge=1, le=64)
    # ... and the whole batch is given this long. What has not gone out by
    # then is dropped: the notification is already in the person's inbox.
    push_delivery_deadline_seconds: int = Field(default=20, ge=1, le=600)
    # Most rows one export may hold; a larger one is refused (narrow the filter).
    export_excel_max_rows: int = Field(default=100_000, ge=1)
    export_pdf_max_rows: int = Field(default=5_000, ge=1)
    # Rotated and expired sign-in tokens are forgotten this long after they expired.
    refresh_token_keep_days: int = Field(default=30, ge=1)

    # Where the backup container leaves `last-success` / `last-failure`
    # (scripts/backup.sh). Empty = the scheduler does not watch backups.
    backup_state_dir: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
