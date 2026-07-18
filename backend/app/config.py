import os
from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class AppSettings:
    data_dir: Path
    admin_username: str | None
    admin_password: str | None
    chat_url: str

    @classmethod
    def from_environment(cls) -> "AppSettings":
        return cls(
            data_dir=Path(os.getenv("DATA_DIR", "data")),
            admin_username=_optional_environment_value("ADMIN_USERNAME"),
            admin_password=_optional_environment_value("ADMIN_PASSWORD"),
            chat_url=os.getenv("CHAT_URL", "http://localhost:8501").rstrip("/"),
        )

    @property
    def admin_configured(self) -> bool:
        return bool(self.admin_username and self.admin_password)


def _optional_environment_value(name: str) -> str | None:
    value = os.getenv(name, "").strip()
    return value or None

