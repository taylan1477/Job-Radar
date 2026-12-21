import json
import logging
import os
import tempfile
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Dict, List, Optional, Tuple

from src.clients.gmail_tracker import GmailTracker
from src.utils.config import (
    DAILY_EASY_APPLY_LIMIT,
    DAILY_EASY_APPLY_RESET_HOUR,
    EASY_APPLY_HISTORY_PATH,
)

logger = logging.getLogger(__name__)


def _ensure_aware(dt: Optional[datetime]) -> datetime:
    if dt is None:
        return datetime.now().astimezone()
    if dt.tzinfo is None:
        return dt.replace(tzinfo=datetime.now().astimezone().tzinfo)
    return dt


def get_reset_window(
    now: Optional[datetime] = None,
    reset_hour: int = DAILY_EASY_APPLY_RESET_HOUR,
) -> Tuple[datetime, datetime]:
    """
    Günlük kota sıfırlanma penceresini döndürür: (window_start, next_reset).
    Örn: reset_hour=11 ise bugün 11:00 -> yarın 11:00.
    """
    current = _ensure_aware(now)
    today_reset = current.replace(hour=reset_hour % 24, minute=0, second=0, microsecond=0)
    if current >= today_reset:
        return today_reset, today_reset + timedelta(days=1)
    return today_reset - timedelta(days=1), today_reset


def _default_history() -> Dict[str, Any]:
    return {"timestamps": [], "window_start": "", "window_floor": 0}


def _load_history(history_path: Path) -> Dict[str, Any]:
    if not history_path.exists():
        return _default_history()
    try:
        raw = json.loads(history_path.read_text(encoding="utf-8"))
        if not isinstance(raw, dict):
            return _default_history()
        timestamps = raw.get("timestamps", [])
        if not isinstance(timestamps, list):
            timestamps = []
        floor_val = raw.get("window_floor", 0)
        try:
            floor_int = max(0, int(floor_val))
        except (TypeError, ValueError):
            floor_int = 0
        return {
            "timestamps": [str(t) for t in timestamps],
            "window_start": str(raw.get("window_start", "")),
            "window_floor": floor_int,
        }
    except Exception as e:
        logger.warning(f"Easy Apply geçmiş dosyası okunamadı ({history_path}): {e}")
        return _default_history()


def _save_history(history_path: Path, data: Dict[str, Any]) -> None:
    history_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=str(history_path.parent),
        prefix=f".{history_path.name}.",
        suffix=".tmp",
    )
    tmp_path = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(data, fh, ensure_ascii=False, indent=2)
        os.replace(tmp_path, history_path)
    except Exception:
        try:
            tmp_path.unlink(missing_ok=True)
        except Exception:
            pass
        raise


def _parse_iso_ts(value: str, fallback_tz: Any) -> Optional[datetime]:
    try:
        dt = datetime.fromisoformat(value)
        if dt.tzinfo is None:
            dt = dt.replace(tzinfo=fallback_tz)
        return dt
    except Exception:
        return None


def _count_timestamps_since(timestamps: List[str], window_start: datetime) -> int:
    count = 0
    for ts in timestamps:
        dt = _parse_iso_ts(ts, window_start.tzinfo)
        if dt is not None and dt >= window_start:
            count += 1
    return count


def load_local_easy_apply_count(
    window_start: datetime,
    history_path: Path = EASY_APPLY_HISTORY_PATH,
) -> int:
    """Yerel geçmiş dosyasından mevcut penceredeki Easy Apply sayısını döndürür."""
    window_start = _ensure_aware(window_start)
    data = _load_history(Path(history_path))
    ts_count = _count_timestamps_since(data["timestamps"], window_start)
    if data["window_start"] == window_start.isoformat():
        return max(ts_count, data["window_floor"])
    return ts_count


def record_easy_apply(
    now: Optional[datetime] = None,
    reset_hour: int = DAILY_EASY_APPLY_RESET_HOUR,
    history_path: Path = EASY_APPLY_HISTORY_PATH,
    min_window_count: Optional[int] = None,
) -> int:
    """Başarılı bir LinkedIn Easy Apply gönderimini yerel geçmişe atomik olarak kaydeder."""
    current = _ensure_aware(now)
    window_start, _ = get_reset_window(now=current, reset_hour=reset_hour)
    path = Path(history_path)
    data = _load_history(path)

    cutoff = current - timedelta(days=7)
    pruned: List[str] = []
    for ts in data["timestamps"]:
        dt = _parse_iso_ts(ts, current.tzinfo)
        if dt is not None and dt >= cutoff:
            pruned.append(ts)
    pruned.append(current.isoformat())

    ts_count = _count_timestamps_since(pruned, window_start)
    prev_floor = data["window_floor"] if data["window_start"] == window_start.isoformat() else 0

    if min_window_count is not None:
        new_floor = max(prev_floor, ts_count, max(0, int(min_window_count)))
    else:
        new_floor = max(prev_floor + 1 if prev_floor >= ts_count else ts_count, ts_count)

    _save_history(
        path,
        {
            "timestamps": pruned,
            "window_start": window_start.isoformat(),
            "window_floor": new_floor,
        },
    )
    return new_floor


def get_daily_easy_apply_status(
    limit: int = DAILY_EASY_APPLY_LIMIT,
    reset_hour: int = DAILY_EASY_APPLY_RESET_HOUR,
    history_path: Path = EASY_APPLY_HISTORY_PATH,
    gmail_tracker: Optional[GmailTracker] = None,
    now: Optional[datetime] = None,
) -> Dict[str, Any]:
    """Gmail IMAP ve yerel geçmişi birleştirerek günlük LinkedIn Easy Apply kotasını döndürür."""
    current = _ensure_aware(now)
    window_start, next_reset = get_reset_window(now=current, reset_hour=reset_hour)
    local_count = load_local_easy_apply_count(window_start, history_path=Path(history_path))

    tracker = gmail_tracker if gmail_tracker is not None else GmailTracker()
    gmail_count = tracker.count_linkedin_easy_applies_since(window_start) if tracker.is_configured() else None

    used = max(local_count, gmail_count or 0)
    remaining = max(0, limit - used)

    return {
        "used": used,
        "limit": limit,
        "remaining": remaining,
        "window_start": window_start,
        "next_reset": next_reset,
        "source": "gmail+local" if gmail_count is not None else "local",
        "gmail_count": gmail_count,
        "local_count": local_count,
    }
