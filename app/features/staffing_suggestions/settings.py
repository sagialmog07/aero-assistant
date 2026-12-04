"""The feature's own settings. Off unless turned on."""

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    suggestions_enabled: bool = False
