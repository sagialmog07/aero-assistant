from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """App configuration. Values come from environment variables, or from a local .env file.

    Nothing secret has a default here: real values live in the environment, never in git.
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Defaults point at the local Docker database. "+psycopg" selects the psycopg 3 driver.
    database_url: str = "postgresql+psycopg://aero:aero@localhost:5432/aero"
    # A separate database that the tests erase and recreate. Its name must end in "_test".
    test_database_url: str = "postgresql+psycopg://aero:aero@localhost:5432/aero_test"
    # The login cookie is sent over HTTPS only. Turn off just for local development.
    cookie_secure: bool = True
    # The app's own address. Browsers may change data only from a page at this address (D9).
    app_origin: str = "http://localhost:8000"
    # The interactive API description at /docs. Off unless turned on, so production never has it.
    docs_enabled: bool = False
    # How many proxies in front of the app add to X-Forwarded-For. 0 ignores the header.
    trusted_proxy_hops: int = Field(default=0, ge=0, le=5)
    # After this long, a scheduler run stops and leaves the remaining positions missing.
    scheduler_time_limit_seconds: float = Field(default=10, gt=0, le=60)


def get_settings() -> Settings:
    return Settings()
