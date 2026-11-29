from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT_DIR = Path(__file__).resolve().parents[3]


class Settings(BaseSettings):
    """Konfigurasi aplikasi MediFinder yang dibaca dari file .env."""

    app_name: str = "MediFinder Semantic Drug API"
    app_version: str = "0.3.0"

    fuseki_url: str = "http://localhost:3030"
    fuseki_dataset: str = "obat"
    fuseki_user: str = "admin"
    fuseki_password: str = "admin"
    fuseki_timeout: float = 10.0

    gemini_api_key: str = ""
    llm_base_url: str = ""
    llm_api_key: str = ""
    llm_model: str = ""
    ollama_base_url: str = ""
    ollama_model: str = "llama3.1"
    llm_chat_temperature: float = 0.45

    admin_dashboard_token: str = ""
    runtime_dir: str = "runtime"

    model_config = SettingsConfigDict(
        env_file=(ROOT_DIR / ".env", ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    @property
    def fuseki_query_endpoint(self) -> str:
        return f"{self.fuseki_url.rstrip('/')}/{self.fuseki_dataset}/sparql"

    @property
    def fuseki_ping_endpoint(self) -> str:
        return f"{self.fuseki_url.rstrip('/')}/$/ping"


@lru_cache
def get_settings() -> Settings:
    return Settings()
