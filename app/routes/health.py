from flask import Blueprint

from app.services.json_storage import get_store
from app.utils.helpers import now_iso
from app.utils.responses import success

bp = Blueprint("health", __name__, url_prefix="/api")


@bp.get("/health")
def health():
    get_store().read("users")  # proves the data files are readable
    return success({"status": "ok", "time": now_iso(), "service": "hospital-management-api"})
