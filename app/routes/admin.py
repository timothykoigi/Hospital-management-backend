"""Dashboard statistics, user-account management, reports and the activity log."""
from datetime import date, datetime

from flask import Blueprint, request

from app.models.constants import APPOINTMENT_STATUSES
from app.models.serializers import appointment_views, public_user
from app.services.activity_service import log_activity
from app.services.json_storage import get_store
from app.services.user_service import create_user, set_account_active
from app.utils.decorators import auth_required, current_doctor, current_patient, current_user, roles_required
from app.utils.errors import Forbidden, NotFound
from app.utils.responses import paginate, success
from app.utils.validators import Validator, get_json_body

bp = Blueprint("admin", __name__, url_prefix="/api")


def _upcoming(appointments):
    now_key = datetime.now().strftime("%Y-%m-%d %H:%M")
    items = [
        a
        for a in appointments
        if a["status"] in ("pending", "approved") and f"{a['appointment_date']} {a['appointment_time']}" >= now_key
    ]
    items.sort(key=lambda a: (a["appointment_date"], a["appointment_time"]))
    return items


def _count_by(items, key):
    counts = {}
    for item in items:
        counts[item[key]] = counts.get(item[key], 0) + 1
    return counts


def _recent_months(n):
    year, month = date.today().year, date.today().month
    months = []
    for _ in range(n):
        months.append(f"{year:04d}-{month:02d}")
        month -= 1
        if month == 0:
            month, year = 12, year - 1
    return list(reversed(months))


# -- dashboard ---------------------------------------------------------------
@bp.get("/dashboard/stats")
@auth_required
def dashboard_stats():
    """Role-aware statistics: each role only receives numbers about its own scope."""
    store = get_store()
    user = current_user()
    appointments = store.read("appointments")
    today = date.today().isoformat()

    if user["role"] == "admin":
        by_status = {s: 0 for s in APPOINTMENT_STATUSES} | _count_by(appointments, "status")
        recent = sorted(appointments, key=lambda a: a["created_at"], reverse=True)[:5]
        data = {
            "role": "admin",
            "active_doctors": sum(1 for d in store.read("doctors") if d["is_active"]),
            "active_patients": sum(1 for p in store.read("patients") if p["is_active"]),
            "departments": sum(1 for d in store.read("departments") if d["is_active"]),
            "total_appointments": len(appointments),
            "appointments_today": sum(1 for a in appointments if a["appointment_date"] == today),
            "pending_appointments": by_status["pending"],
            "appointments_by_status": by_status,
            "recent_appointments": appointment_views(store, recent),
        }
    elif user["role"] == "doctor":
        me = current_doctor()["id"]
        mine = [a for a in appointments if a["doctor_id"] == me]
        data = {
            "role": "doctor",
            "appointments_today": sum(
                1 for a in mine if a["appointment_date"] == today and a["status"] in ("pending", "approved")
            ),
            "upcoming_appointments": len(_upcoming(mine)),
            "pending_requests": sum(1 for a in mine if a["status"] == "pending"),
            "completed_appointments": sum(1 for a in mine if a["status"] == "completed"),
            "total_patients": len({a["patient_id"] for a in mine if a["status"] != "cancelled"}),
            "next_appointments": appointment_views(store, _upcoming(mine)[:5]),
        }
    else:
        me = current_patient()["id"]
        mine = [a for a in appointments if a["patient_id"] == me]
        upcoming = _upcoming(mine)
        data = {
            "role": "patient",
            "upcoming_appointments": len(upcoming),
            "past_appointments": len(mine) - len(upcoming),
            "medical_records": sum(1 for r in store.read("medical_records") if r["patient_id"] == me),
            "prescriptions": sum(1 for p in store.read("prescriptions") if p["patient_id"] == me),
            "next_appointment": appointment_views(store, upcoming[:1])[0] if upcoming else None,
            "next_appointments": appointment_views(store, upcoming[:5]),
        }
    return success(data)


# -- reports -------------------------------------------------------------------
@bp.get("/admin/reports")
@roles_required("admin")
def reports():
    store = get_store()
    appointments = store.read("appointments")
    departments = {d["id"]: d["name"] for d in store.read("departments")}
    doctors = store.read("doctors")
    patients = store.read("patients")

    months = _recent_months(6)
    monthly = []
    for month in months:
        in_month = [a for a in appointments if a["appointment_date"].startswith(month)]
        monthly.append(
            {
                "month": month,
                "appointments": len(in_month),
                "completed": sum(1 for a in in_month if a["status"] == "completed"),
                "cancelled": sum(1 for a in in_month if a["status"] == "cancelled"),
                "new_patients": sum(1 for p in patients if p["created_at"].startswith(month)),
            }
        )

    by_department = _count_by(appointments, "department_id")
    completed_by_doctor = _count_by([a for a in appointments if a["status"] == "completed"], "doctor_id")
    names = {d["id"]: d["full_name"] for d in doctors}
    top_doctors = sorted(
        ({"doctor_id": k, "doctor_name": names.get(k, "Unknown"), "completed": v} for k, v in completed_by_doctor.items()),
        key=lambda x: x["completed"],
        reverse=True,
    )[:5]

    return success(
        {
            "appointments_by_status": {s: 0 for s in APPOINTMENT_STATUSES} | _count_by(appointments, "status"),
            "appointments_by_department": [
                {"department_id": k, "department_name": departments.get(k, "Unknown"), "appointments": v}
                for k, v in sorted(by_department.items(), key=lambda kv: kv[1], reverse=True)
            ],
            "monthly_activity": monthly,
            "top_doctors": top_doctors,
            "doctors_per_department": [
                {"department_name": name, "doctors": sum(1 for d in doctors if d["department_id"] == dep_id and d["is_active"])}
                for dep_id, name in departments.items()
            ],
        }
    )


# -- user accounts -------------------------------------------------------------
@bp.get("/admin/users")
@roles_required("admin")
def list_users():
    users = get_store().read("users")
    role = request.args.get("role")
    if role:
        users = [u for u in users if u["role"] == role]
    flag = request.args.get("is_active")
    if flag in ("true", "false"):
        users = [u for u in users if u["is_active"] == (flag == "true")]
    query = request.args.get("q", "").strip().lower()
    if query:
        users = [u for u in users if query in u["full_name"].lower() or query in u["email"]]
    users.sort(key=lambda u: u["full_name"].lower())
    page, meta = paginate(users)
    return success([public_user(u) for u in page], meta=meta)


@bp.post("/admin/users")
@roles_required("admin")
def create_admin_user():
    """Create another administrator account (doctors/patients have their own endpoints)."""
    store = get_store()
    v = Validator(get_json_body())
    v.text("full_name", min_length=2, max_length=100)
    v.email("email")
    v.password("password")
    clean = v.validate()
    user = create_user(store, role="admin", **clean)
    log_activity(store, current_user(), "user.create_admin", "user", user["id"], user["email"])
    return success(public_user(user), "Administrator account created.", 201)


@bp.patch("/admin/users/<user_id>/status")
@roles_required("admin")
def update_user_status(user_id):
    store = get_store()
    me = current_user()
    v = Validator(get_json_body())
    v.boolean("is_active")
    active = v.validate()["is_active"]
    target = store.get("users", user_id)
    if not target:
        raise NotFound("User not found.")
    if target["id"] == me["id"] and not active:
        raise Forbidden("You cannot deactivate your own account.")
    set_account_active(store, user_id, active)
    log_activity(store, me, "user.activate" if active else "user.deactivate", "user", user_id, target["email"])
    return success(public_user(store.get("users", user_id)), "Account status updated.")


# -- activity log -------------------------------------------------------------
@bp.get("/admin/activity-log")
@roles_required("admin")
def activity_log():
    entries = get_store().read("activity_log")
    action = request.args.get("action")
    if action:
        entries = [e for e in entries if e["action"].startswith(action)]
    query = request.args.get("q", "").strip().lower()
    if query:
        entries = [
            e for e in entries
            if query in e["actor_name"].lower() or query in e["action"] or query in (e.get("details") or "").lower()
        ]
    entries.sort(key=lambda e: e["timestamp"], reverse=True)
    page, meta = paginate(entries, default_per_page=20)
    return success(page, meta=meta)
