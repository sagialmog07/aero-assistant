from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """App configuration. Values come from environment variables, or from a local .env file.

    Nothing secret has a default here: real values live in the environment, never in git.
    """

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    # Used from the data model slice onward. Defaults to the local Docker database.
    database_url: str = "postgresql://aero:aero@localhost:5432/aero"


def get_settings() -> Settings:
    return Settings()
