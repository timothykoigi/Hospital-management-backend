"""Activity log for important administrative actions (never stores medical details)."""
import logging

from app.services.json_storage import StorageError
from app.utils.helpers import new_id, now_iso

logger = logging.getLogger(__name__)
MAX_ENTRIES = 5000


def log_activity(store, actor, action, entity_type, entity_id=None, details=""):
    entry = {
        "id": new_id("log"),
        "actor_id": actor["id"],
        "actor_name": actor["full_name"],
        "action": action,
        "entity_type": entity_type,
        "entity_id": entity_id,
        "details": details,
        "timestamp": now_iso(),
    }
    try:
        with store.transaction("activity_log") as entries:
            entries.append(entry)
            if len(entries) > MAX_ENTRIES:
                del entries[: len(entries) - MAX_ENTRIES]
    except StorageError:
        logger.exception("Could not write activity log entry")  # never break the main action
