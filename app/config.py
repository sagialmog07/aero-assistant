from pydantic import AliasChoices, Field, SecretStr, field_validator
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """App configuration. Values come from environment variables, or from a local .env file.

    Nothing secret has a default here: real values live in the environment, never in git.
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Defaults point at the local Docker database. "+psycopg" selects the psycopg 3 driver.
    database_url: str = "postgresql+psycopg://aero:aero@localhost:5432/aero"
    # The database's owner, used only by the release step to run migrations. When set,
    # DATABASE_URL names a weaker role for the app itself (app/release.py).
    migration_database_url: str | None = None
    # A separate database that the tests erase and recreate. Its name must end in "_test".
    test_database_url: str = "postgresql+psycopg://aero:aero@localhost:5432/aero_test"
    # The login cookie is sent over HTTPS only. Turn off just for local development.
    cookie_secure: bool = True
    # The app's own address. Browsers may change data only from a page at this address (D9).
    # Render sets RENDER_EXTERNAL_URL itself; APP_ORIGIN wins, for example with an own domain.
    app_origin: str = Field(
        default="http://localhost:8000",
        validation_alias=AliasChoices("app_origin", "render_external_url"),
    )
    # Every user chooses a new password after this many days: the data security regulations
    # ask for at least every six months (D16). 0 turns it off.
    password_max_age_days: int = Field(default=180, ge=0, le=3650)
    # Phone notifications (web push). Off while either key is empty. Make a pair with
    # `python -m app.cli push-keys`. The subject is how a push service can reach the owner.
    vapid_public_key: str | None = None
    vapid_private_key: SecretStr | None = None
    vapid_subject: str = "mailto:admin@example.com"
    # Run timed jobs in this process. The production entry point always does (app/serve.py).
    run_jobs: bool = False
    # The interactive API description at /docs. Off unless turned on, so production never has it.
    docs_enabled: bool = False
    # Personal agents (MCP, D22) are on unless this is turned off. Off removes the agent
    # connection addresses, the requests behind the agent screens, and the screens themselves.
    agents_enabled: bool = True
    # How many proxies in front of the app add to X-Forwarded-For. 0 ignores the header.
    trusted_proxy_hops: int = Field(default=0, ge=0, le=5)
    # After this long, a scheduler run stops and leaves the remaining positions missing.
    scheduler_time_limit_seconds: float = Field(default=60, gt=0, le=60)

    @field_validator("database_url", "migration_database_url", "test_database_url")
    @classmethod
    def _use_psycopg(cls, url: str | None) -> str | None:
        """Hosts give "postgresql://..."; SQLAlchemy needs the driver's name too."""
        if url is None:
            return None
        for prefix in ("postgresql://", "postgres://"):
            if url.startswith(prefix):
                return "postgresql+psycopg://" + url.removeprefix(prefix)
        return url


def get_settings() -> Settings:
    return Settings()
