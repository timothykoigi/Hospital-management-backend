"""Consistent success responses and pagination.

Success: {"success": true, "data": ..., "message": "...", "meta": {...}}
Error:   {"success": false, "error": {"code": "...", "message": "...", "details": {...}}}
"""
import math

from flask import jsonify, request

from app.utils.errors import ValidationError


def success(data=None, message=None, status=200, meta=None):
    body = {"success": True, "data": data}
    if message:
        body["message"] = message
    if meta is not None:
        body["meta"] = meta
    return jsonify(body), status


def _int_arg(name, default, minimum, maximum):
    raw = request.args.get(name)
    if raw is None or raw == "":
        return default
    try:
        value = int(raw)
    except ValueError:
        raise ValidationError({name: "Must be a whole number."})
    if value < minimum or value > maximum:
        raise ValidationError({name: f"Must be between {minimum} and {maximum}."})
    return value


def paginate(items, default_per_page=10, max_per_page=100):
    """Slice a list using ?page= and ?per_page= and return (items, meta)."""
    page = _int_arg("page", 1, 1, 1_000_000)
    per_page = _int_arg("per_page", default_per_page, 1, max_per_page)
    total = len(items)
    total_pages = max(1, math.ceil(total / per_page))
    start = (page - 1) * per_page
    meta = {"page": page, "per_page": per_page, "total": total, "total_pages": total_pages}
    return items[start : start + per_page], meta
