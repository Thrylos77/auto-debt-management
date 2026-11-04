"""TLS CCA settings package with an explicit deployment profile selector.

Use ``DJANGO_ENV=development|test|production`` with the aggregate
``DJANGO_SETTINGS_MODULE=config.settings`` entry point. Direct settings modules
such as ``config.settings.test`` remain available to test runners.
"""

import os
from pathlib import Path

from dotenv import load_dotenv

_SETTINGS_DIR = Path(__file__).resolve().parent
_PROJECT_ROOT = _SETTINGS_DIR.parent.parent
load_dotenv(_PROJECT_ROOT / ".env")

_ALLOWED_ENVIRONMENTS = {"development", "test", "production"}
_ENV = os.getenv("DJANGO_ENV", "").strip().lower()
_SETTINGS_MODULE = os.getenv("DJANGO_SETTINGS_MODULE", "")

if _ENV and _ENV not in _ALLOWED_ENVIRONMENTS:
    raise RuntimeError(
        "DJANGO_ENV must be one of: development, test, production. "
        f"Received: {_ENV!r}."
    )

from .base import *  # noqa: F401,F403,E402

if _SETTINGS_MODULE in {"", "config.settings"}:
    if not _ENV:
        raise RuntimeError(
            "DJANGO_ENV must be explicitly set when using DJANGO_SETTINGS_MODULE=config.settings."
        )
    if _ENV == "development":
        from .development import *  # noqa: F401,F403,E402
    elif _ENV == "test":
        from .test import *  # noqa: F401,F403,E402
    elif _ENV == "production":
        from .production import *  # noqa: F401,F403,E402
