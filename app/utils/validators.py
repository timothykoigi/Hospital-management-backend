"""Request validation helpers.

Usage:
    v = Validator(get_json_body())
    v.text("full_name", min_length=2, max_length=100)
    v.email("email")
    clean = v.validate()      # raises ValidationError (HTTP 422) if anything is wrong

With partial=True (used for updates) missing fields are simply skipped.
Only fields you explicitly validate end up in `clean`, which protects against
"mass assignment" (clients sneaking in fields like role or is_active).
"""
import re
from datetime import date, datetime

from flask import request

from app.utils.errors import APIError, ValidationError

EMAIL_RE = re.compile(r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
PHONE_RE = re.compile(r"^[0-9+()\-\s]{7,20}$")
DATE_RE = re.compile(r"^\d{4}-\d{2}-\d{2}$")
TIME_RE = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")


def get_json_body():
    data = request.get_json(silent=True)
    if not isinstance(data, dict):
        raise APIError("Request body must be a valid JSON object.", code="invalid_json")
    return data


def check_password_strength(password):
    """Return an error message, or None if the password is acceptable."""
    if len(password) < 8:
        return "Password must be at least 8 characters long."
    if len(password) > 128:
        return "Password must be at most 128 characters long."
    if not re.search(r"[A-Za-z]", password) or not re.search(r"\d", password):
        return "Password must contain at least one letter and one number."
    return None


class Validator:
    def __init__(self, data, partial=False):
        self.data = data
        self.partial = partial
        self.errors = {}
        self.clean = {}

    # -- internals ---------------------------------------------------------
    def _raw(self, field, required):
        """Return (found, value). Records an error if a required value is missing."""
        value = self.data.get(field)
        empty = value is None or (isinstance(value, str) and not value.strip())
        if empty:
            if field in self.data and not required:
                return True, ""  # optional field explicitly cleared
            if required and (not self.partial or field in self.data):
                self.errors[field] = "This field is required."
            return False, None
        return True, value

    def _string(self, field, required):
        found, value = self._raw(field, required)
        if not found:
            return None
        if value == "":
            self.clean[field] = ""
            return None
        if not isinstance(value, str):
            self.errors[field] = "Must be text."
            return None
        return value.strip()

    # -- validators --------------------------------------------------------
    def text(self, field, required=True, min_length=1, max_length=200, choices=None, lower=False):
        value = self._string(field, required)
        if value is None:
            return
        if lower:
            value = value.lower()
        if len(value) < min_length:
            self.errors[field] = f"Must be at least {min_length} characters."
        elif len(value) > max_length:
            self.errors[field] = f"Must be at most {max_length} characters."
        elif choices is not None and value not in choices:
            self.errors[field] = "Must be one of: " + ", ".join(choices) + "."
        else:
            self.clean[field] = value

    def email(self, field="email", required=True):
        value = self._string(field, required)
        if value is None:
            return
        value = value.lower()
        if len(value) > 254 or not EMAIL_RE.match(value):
            self.errors[field] = "Enter a valid email address."
        else:
            self.clean[field] = value

    def phone(self, field="phone", required=False):
        value = self._string(field, required)
        if value is None:
            return
        if not PHONE_RE.match(value):
            self.errors[field] = "Enter a valid phone number (7-20 digits, +, -, spaces or brackets)."
        else:
            self.clean[field] = value

    def password(self, field="password"):
        found, value = self._raw(field, True)
        if not found:
            return
        if not isinstance(value, str):
            self.errors[field] = "Must be text."
            return
        problem = check_password_strength(value)
        if problem:
            self.errors[field] = problem
        else:
            self.clean[field] = value

    def date(self, field, required=True):
        value = self._string(field, required)
        if value is None:
            return
        try:
            if not DATE_RE.match(value):
                raise ValueError
            date.fromisoformat(value)
        except ValueError:
            self.errors[field] = "Use a real date in the format YYYY-MM-DD."
            return
        self.clean[field] = value

    def birth_date(self, field="date_of_birth", required=True):
        self.date(field, required)
        value = self.clean.get(field)
        if value:
            born = date.fromisoformat(value)
            if born > date.today():
                self.errors[field] = "Date of birth cannot be in the future."
                self.clean.pop(field)
            elif (date.today() - born).days > 365 * 130:
                self.errors[field] = "Enter a realistic date of birth."
                self.clean.pop(field)

    def time(self, field, required=True):
        value = self._string(field, required)
        if value is None:
            return
        if not TIME_RE.match(value):
            self.errors[field] = "Use 24-hour time in the format HH:MM."
        else:
            self.clean[field] = value

    def integer(self, field, required=False, minimum=0, maximum=1000):
        found, value = self._raw(field, required)
        if not found or value == "":
            return
        if isinstance(value, bool):
            self.errors[field] = "Must be a whole number."
            return
        if isinstance(value, str) and re.fullmatch(r"-?\d+", value.strip()):
            value = int(value)
        if not isinstance(value, int):
            self.errors[field] = "Must be a whole number."
        elif value < minimum or value > maximum:
            self.errors[field] = f"Must be between {minimum} and {maximum}."
        else:
            self.clean[field] = value

    def number(self, field, required=False, minimum=0, maximum=100000):
        found, value = self._raw(field, required)
        if not found or value == "":
            return
        try:
            if isinstance(value, bool):
                raise ValueError
            number = float(value)
        except (TypeError, ValueError):
            self.errors[field] = "Must be a number."
            return
        if number < minimum or number > maximum:
            self.errors[field] = f"Must be between {minimum} and {maximum}."
        else:
            self.clean[field] = round(number, 2)

    def boolean(self, field, required=True):
        found, value = self._raw(field, required)
        if not found:
            return
        if not isinstance(value, bool):
            self.errors[field] = "Must be true or false."
        else:
            self.clean[field] = value

    def weekdays(self, field, required=False):
        """List of weekday numbers: 0 = Monday ... 6 = Sunday."""
        if field not in self.data:
            if required and not self.partial:
                self.errors[field] = "This field is required."
            return
        value = self.data[field]
        ok = (
            isinstance(value, list)
            and value
            and all(isinstance(d, int) and not isinstance(d, bool) and 0 <= d <= 6 for d in value)
        )
        if not ok:
            self.errors[field] = "Provide a list of weekday numbers from 0 (Monday) to 6 (Sunday)."
        else:
            self.clean[field] = sorted(set(value))

    # -- result ------------------------------------------------------------
    def validate(self):
        if self.errors:
            raise ValidationError(self.errors)
        return self.clean
