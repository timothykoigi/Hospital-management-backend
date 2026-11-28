"""Departments and specialities."""
from flask import Blueprint

from app.models.serializers import department_view
from app.services.activity_service import log_activity
from app.services.json_storage import get_store
from app.utils.decorators import auth_required, current_user, roles_required
from app.utils.errors import Conflict, NotFound, ValidationError
from app.utils.helpers import new_id, now_iso
from app.utils.responses import success
from app.utils.validators import Validator, get_json_body

bp = Blueprint("departments", __name__, url_prefix="/api")


def _clean_specialities(data):
    raw = data.get("specialities")
    if not isinstance(raw, list) or not raw:
        raise ValidationError({"specialities": "Provide a non-empty list of speciality names."})
    cleaned = []
    for item in raw:
        if not isinstance(item, str) or not item.strip() or len(item.strip()) > 100:
            raise ValidationError({"specialities": "Each speciality must be text of 1-100 characters."})
        if item.strip() not in cleaned:
            cleaned.append(item.strip())
    return cleaned


def _doctor_counts(store):
    counts = {}
    for doctor in store.read("doctors"):
        if doctor["is_active"]:
            counts[doctor["department_id"]] = counts.get(doctor["department_id"], 0) + 1
    return counts


@bp.get("/departments")
@auth_required
def list_departments():
    store = get_store()
    counts = _doctor_counts(store)
    departments = store.read("departments")
    if current_user()["role"] != "admin":
        departments = [d for d in departments if d["is_active"]]
    departments.sort(key=lambda d: d["name"].lower())
    return success([department_view(d, counts.get(d["id"], 0)) for d in departments])


@bp.get("/departments/<department_id>")
@auth_required
def get_department(department_id):
    store = get_store()
    department = store.get("departments", department_id)
    if not department or (not department["is_active"] and current_user()["role"] != "admin"):
        raise NotFound("Department not found.")
    return success(department_view(department, _doctor_counts(store).get(department_id, 0)))


@bp.get("/specialities")
@auth_required
def list_specialities():
    """Every speciality offered by an active department (for search drop-downs)."""
    items = []
    for department in get_store().read("departments"):
        if department["is_active"]:
            for name in department["specialities"]:
                items.append(
                    {"name": name, "department_id": department["id"], "department_name": department["name"]}
                )
    items.sort(key=lambda i: i["name"].lower())
    return success(items)


def _name_taken(departments, name, exclude_id=None):
    return any(d["name"].lower() == name.lower() and d["id"] != exclude_id for d in departments)


@bp.post("/departments")
@roles_required("admin")
def create_department():
    store = get_store()
    data = get_json_body()
    v = Validator(data)
    v.text("name", min_length=2, max_length=100)
    v.text("description", required=False, max_length=500)
    clean = v.validate()
    specialities = _clean_specialities(data)
    stamp = now_iso()
    department = {
        "id": new_id("dep"),
        "name": clean["name"],
        "description": clean.get("description", ""),
        "specialities": specialities,
        "is_active": True,
        "created_at": stamp,
        "updated_at": stamp,
    }
    with store.transaction("departments") as departments:
        if _name_taken(departments, clean["name"]):
            raise Conflict("A department with this name already exists.", code="department_exists",
                           details={"name": "Name already in use."})
        departments.append(department)
    log_activity(store, current_user(), "department.create", "department", department["id"], department["name"])
    return success(department_view(department, 0), "Department created.", 201)


@bp.put("/departments/<department_id>")
@roles_required("admin")
def update_department(department_id):
    store = get_store()
    data = get_json_body()
    v = Validator(data, partial=True)
    v.text("name", min_length=2, max_length=100)
    v.text("description", required=False, max_length=500)
    v.boolean("is_active", required=False)
    changes = v.validate()
    if "specialities" in data:
        changes["specialities"] = _clean_specialities(data)
    with store.transaction("departments") as departments:
        department = next((d for d in departments if d["id"] == department_id), None)
        if not department:
            raise NotFound("Department not found.")
        if "name" in changes and _name_taken(departments, changes["name"], department_id):
            raise Conflict("A department with this name already exists.", code="department_exists",
                           details={"name": "Name already in use."})
        department.update(changes)
        department["updated_at"] = now_iso()
        result = dict(department)
    log_activity(store, current_user(), "department.update", "department", department_id, result["name"])
    return success(department_view(result, _doctor_counts(store).get(department_id, 0)), "Department updated.")


@bp.delete("/departments/<department_id>")
@roles_required("admin")
def delete_department(department_id):
    """Departments that still have doctors cannot be deleted (deactivate them instead)."""
    store = get_store()
    department = store.get("departments", department_id)
    if not department:
        raise NotFound("Department not found.")
    if any(d["department_id"] == department_id for d in store.read("doctors")):
        raise Conflict(
            "This department still has doctors assigned. Move them first, or deactivate the department.",
            code="department_in_use",
        )
    store.delete("departments", department_id)
    log_activity(store, current_user(), "department.delete", "department", department_id, department["name"])
    return success(None, "Department deleted.")
