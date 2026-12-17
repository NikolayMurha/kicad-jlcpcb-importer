"""Update reminder for the locally installed parts catalog."""

from datetime import date, timedelta
import os
import time
from typing import Optional


def stale_install_date(database: str, *, now: Optional[float] = None) -> Optional[date]:
    """Extraction writes a fresh file even when the published build is unchanged."""
    try:
        installed = os.path.getmtime(database)
    except OSError:
        return None
    if now is None:
        now = time.time()
    if now - installed > timedelta(days=7).total_seconds():
        return date.fromtimestamp(installed)
    return None
