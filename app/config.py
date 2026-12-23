"""Settings, read from environment variables (Secret Manager mounts them on Cloud Run)."""

from functools import lru_cache

from pydantic import SecretStr
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # WhatsApp Cloud API
    whatsapp_verify_token: SecretStr
    whatsapp_app_secret: SecretStr
    whatsapp_access_token: SecretStr
    whatsapp_phone_number_id: str
    graph_api_version: str = "v23.0"

    # Echo mode: reply to every 1:1 message with what was sent, without Google.
    # Only for checking the WhatsApp wiring with Meta's test number.
    echo_mode: bool = False

    # Google OAuth (one OAuth client, kept in "testing" mode for the alpha)
    # Optional while testing in echo mode; /connect stays off until all are set.
    google_client_id: str = ""
    google_client_secret: SecretStr = SecretStr("")

    # Claude reads each document to fill in the Index row.
    anthropic_api_key: SecretStr = SecretStr("")
    extraction_model: str = "claude-haiku-5-5"

    # Where this service is reachable, e.g. https://parent-helper-xyz.a.run.app
    public_base_url: str = "http://localhost:8080"

    # Shared secret that protects /connect, so only the admin can link a Drive.
    admin_connect_key: SecretStr = SecretStr("")

    # Signs dashboard sign-in links and cookies. Optional: without it, a key derived
    # from admin_connect_key is used, so the dashboard works with no new secret.
    dashboard_secret: SecretStr = SecretStr("")

    # Where the family's vault state (refresh token, folder and sheet ids) is kept.
    # "secret-manager" in production; "file" for local runs (survives restarts,
    # gitignored); "memory" for tests.
    state_backend: str = "secret-manager"
    state_file: str = ".vault-state.json"
    gcp_project: str = ""
    # Full name of the Cloud Tasks queue that holds photos and documents until they are
    # filed: projects/<project>/locations/<region>/queues/<name>. Empty (local runs):
    # files are handled in memory, and a crash loses them.
    file_queue: str = ""
    state_secret_id: str = "family-vault-state"  # noqa: S105 - a secret name, not a value

    @property
    def google_configured(self) -> bool:
        return bool(
            self.google_client_id
            and self.google_client_secret.get_secret_value()
            and self.admin_connect_key.get_secret_value()
        )


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
