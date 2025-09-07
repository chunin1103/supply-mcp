from pydantic_settings import BaseSettings, SettingsConfigDict

class Settings(BaseSettings):
    """
    Loads and validates application settings from environment variables.
    """
    # By default, pydantic-settings reads from a .env file
    model_config = SettingsConfigDict(env_file='.env', env_file_encoding='utf-8')

    # Application settings
    APP_PORT: int = 8000
    APP_LOG_LEVEL: str = "INFO"
    APP_VERSION: str = "0.1.0"

    # Security
    AUTH_TOKEN: str

    # Database
    DB_DSN: str


# Create a single, reusable instance of the settings
settings = Settings()