from app.core.config import get_settings
from app.core.errors import AppError


def require_synthetic_demo_org(org_id: str) -> None:
    """A request flag or user-chosen organization name is never demo authorization."""
    settings = get_settings()
    allowed = {
        value.strip() for value in settings.synthetic_demo_org_ids.split(",") if value.strip()
    }
    if settings.app_env == "production" or org_id not in allowed:
        raise AppError(
            403,
            "SYNTHETIC_DEMO_NOT_AUTHORIZED",
            "Synthetic tax exceptions require a server-allowlisted demo outside production.",
        )
