from functools import lru_cache
from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=str(BASE_DIR / ".env"), env_file_encoding="utf-8", extra="ignore")

    app_name: str = "LearnSphere"
    environment: str = "development"
    debug: bool = False
    secret_key: str = "learnsphere-local-development-secret-change-me"
    access_token_minutes: int = 60 * 24 * 7
    frontend_url: str = "http://127.0.0.1:5173"
    backend_url: str = "http://127.0.0.1:8000"
    cors_origins: str = "http://127.0.0.1:5173,http://localhost:5173"

    database_url: str = "sqlite:///./data/learnsphere.db"

    ai_generation_mode: str = "auto"
    # auto = use the cloud provider when it is fully configured, else Ollama.
    # ollama = local Ollama only. openai = OpenAI-compatible cloud endpoint only.
    ai_provider: str = "auto"
    ollama_base_url: str = "http://127.0.0.1:11434"
    ollama_model: str = "llama3.2:3b"
    ollama_embed_model: str = ""
    # Any OpenAI-compatible endpoint (Groq, OpenRouter, Google Gemini compatible API, etc.)
    openai_base_url: str = ""
    openai_api_key: str = ""
    openai_model: str = ""
    ai_timeout_seconds: int = 180

    tts_provider: str = "browser"

    supabase_url: str = ""
    supabase_anon_key: str = ""
    supabase_service_role_key: str = ""
    supabase_jwt_secret: str = ""
    supabase_jwt_algs: str = "ES256,RS256,HS256"
    supabase_storage_bucket: str = "learnsphere-materials"
    storage_backend: str = "local"

    google_client_id: str = ""
    google_client_secret: str = ""

    smtp_host: str = ""
    smtp_port: int = 587
    smtp_user: str = ""
    smtp_password: str = ""
    smtp_from: str = "LearnSphere <no-reply@learnsphere.local>"
    expose_reset_token: bool = True

    upload_dir: str = "./data/uploads"
    audio_dir: str = "./data/audio"
    max_upload_mb: int = 30

    # ---- Digital book library ----
    # Comma-separated emails that can manage the book catalog and upload licensed books.
    admin_emails: str = ""
    max_book_upload_mb: int = 80
    # First-user book admin claim. Only allowed in development unless this is set to true.
    allow_admin_claim: bool = False

    # ---- API rate limits (requests per minute per client) ----
    rate_limit_enabled: bool = True
    rate_limit_global: int = 600
    rate_limit_auth: int = 30
    rate_limit_ai: int = 30
    rate_limit_search: int = 60
    rate_limit_upload: int = 20

    seed_demo_user: bool = False
    demo_email: str = "demo@learnsphere.local"
    demo_password: str = "learnsphere-demo"

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]

    @property
    def admin_email_list(self) -> list[str]:
        return [e.strip().lower() for e in self.admin_emails.split(",") if e.strip()]

    @property
    def is_production(self) -> bool:
        return self.environment.strip().lower() in ("production", "prod")

    @property
    def admin_claim_allowed(self) -> bool:
        return bool(self.allow_admin_claim or self.environment.strip().lower() == "development")

    @property
    def openai_configured(self) -> bool:
        return bool(self.openai_base_url.strip() and self.openai_api_key.strip() and self.openai_model.strip())

    @property
    def use_cloud_ai(self) -> bool:
        provider = self.ai_provider.strip().lower()
        if provider == "openai":
            return self.openai_configured
        if provider == "ollama":
            return False
        return self.openai_configured

    @property
    def upload_path(self) -> Path:
        p = Path(self.upload_dir)
        if not p.is_absolute():
            p = BASE_DIR / p
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def audio_path(self) -> Path:
        p = Path(self.audio_dir)
        if not p.is_absolute():
            p = BASE_DIR / p
        p.mkdir(parents=True, exist_ok=True)
        return p

    @property
    def local_data_dir(self) -> Path:
        p = BASE_DIR / "data"
        p.mkdir(parents=True, exist_ok=True)
        return p


@lru_cache
def get_settings() -> Settings:
    return Settings()


settings = get_settings()
