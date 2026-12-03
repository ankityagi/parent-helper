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

    # Google OAuth (one OAuth client, kept in "testing" mode for the alpha)
    google_client_id: str
    google_client_secret: SecretStr

    # Where this service is reachable, e.g. https://parent-helper-xyz.a.run.app
    public_base_url: str

    # Shared secret that protects /connect, so only the admin can link a Drive.
    admin_connect_key: SecretStr

    # Where the family's vault state (refresh token, folder and sheet ids) is kept.
    # "secret-manager" in production, "memory" for local runs and tests.
    state_backend: str = "secret-manager"
    gcp_project: str = ""
    state_secret_id: str = "family-vault-state"  # noqa: S105 - a secret name, not a value


@lru_cache
def get_settings() -> Settings:
    return Settings()  # type: ignore[call-arg]
