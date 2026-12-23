"""Application and DataOps pipeline configuration."""

from pathlib import Path

from pydantic_settings import BaseSettings, SettingsConfigDict

BASE_DIR = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    """Centralized configuration loaded from environment variables or .env."""

    model_config = SettingsConfigDict(
        env_file=str(BASE_DIR / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "ShopPulse E-Commerce DataOps Platform"
    app_env: str = "development"
    app_host: str = "0.0.0.0"
    app_port: int = 8000

    # Medallion storage directories (absolute by default, env-overridable)
    base_dir: Path = BASE_DIR
    data_dir: Path = BASE_DIR / "data"
    incoming_dir: Path = BASE_DIR / "data" / "incoming"
    bronze_dir: Path = BASE_DIR / "data" / "bronze"
    silver_dir: Path = BASE_DIR / "data" / "silver"
    gold_dir: Path = BASE_DIR / "data" / "gold"
    gold_db_path: Path = BASE_DIR / "data" / "gold" / "ecommerce_dw.db"
    logs_dir: Path = BASE_DIR / "logs"

    # Pre-hardening authentication / secrets defaults
    # (documented in SECURITY_HANDOFF.md, findings SEC-02 / SEC-03)
    require_ingest_auth: bool = False
    ingest_api_key: str = "dev-ecom-ingest-key-1234"
    jwt_secret: str = "supersecret-dev-jwt-key-change-me"
    admin_user: str = "admin"
    admin_password: str = "admin123"

    # Data quality thresholds
    min_quality_score: float = 80.0
    max_quarantine_rate: float = 0.35

    # Scheduler
    watch_interval_seconds: int = 30

    def ensure_directories(self) -> None:
        """Create all required Medallion and log directories if missing."""
        for folder in (
            self.incoming_dir,
            self.bronze_dir,
            self.silver_dir,
            self.gold_dir,
            self.logs_dir,
        ):
            Path(folder).mkdir(parents=True, exist_ok=True)


settings = Settings()
