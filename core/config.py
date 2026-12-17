"""Settings from environment / .env. Secrets are never printed: use `status()` to see which keys are set."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _load_env():
    for p in (os.environ.get("SUITE_ENV"), str(ROOT / ".env")):
        if p and Path(p).is_file():
            for line in Path(p).read_text().splitlines():
                line = line.strip()
                if not line or line.startswith("#") or "=" not in line:
                    continue
                k, v = line.split("=", 1)
                os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))
            return p
    return None


ENV_FILE = _load_env()


def get(key, default=None):
    return os.environ.get(key, default)


def has(key):
    return bool(os.environ.get(key))


DATA_DIR = Path(get("SUITE_DATA", str(ROOT / "data")))
ARCHIVE_DIR = Path(get("SUITE_ARCHIVE", str(DATA_DIR / "archive")))
DATABASE_URL = get("DATABASE_URL", f"sqlite:///{DATA_DIR / 'suite.db'}")
DOMAIN = get("DOMAIN", "localhost")
# "direct": connect to the vetted IP (production). "proxy": use the environment's HTTP proxy (dev sandboxes only).
EGRESS = get("SUITE_EGRESS", "direct")

OPTIONAL_KEYS = [
    "TELEGRAM_BOT_TOKEN", "TELEGRAM_ADMIN_CHAT_ID", "SMTP_HOST", "SMTP_USER", "SMTP_PASSWORD", "ALERT_EMAIL_FROM",
    "WEBHOOK_SECRET", "ANTHROPIC_API_KEY", "URLHAUS_AUTH_KEY", "GOOGLE_SAFE_BROWSING_KEY", "COPERNICUS_CLIENT_ID",
    "COPERNICUS_CLIENT_SECRET", "UN_COMTRADE_KEY", "OPENSANCTIONS_API_KEY", "COMPANIES_HOUSE_KEY", "FIRMS_MAP_KEY",
    "CONGRESS_API_KEY", "FEC_API_KEY", "PHISHTANK_APP_KEY", "GEMI_API_KEY", "OPENCORPORATES_API_KEY",
]


def status():
    """Which optional keys are configured (True/False only, never values)."""
    return {k: has(k) for k in OPTIONAL_KEYS}


def ensure_dirs():
    DATA_DIR.mkdir(parents=True, exist_ok=True)
    ARCHIVE_DIR.mkdir(parents=True, exist_ok=True)
