"""Reusable JSON file storage.

Each "collection" is one JSON file containing a list of records, e.g. data/users.json.

Safety features
---------------
* Atomic writes: data is written to a temporary file in the same folder, flushed to disk,
  then swapped into place with os.replace(). A crash can never leave a half-written file.
* Locking: every write happens inside `transaction()`, which holds a thread lock AND an
  operating-system file lock (fcntl.flock on Linux/macOS) so two requests or two server
  processes cannot overwrite each other's changes (read-modify-write is serialised).
* Malformed JSON / file problems raise StorageError. The error message never contains file
  paths, so internal paths are never exposed through the API (details go to the server log).
* Files are created automatically (as empty lists) when missing.

Limitations (see README): no indexes, whole file is rewritten on every change, no
multi-file transactions, and locking only works on a single machine.
Do not call transaction() for the same collection from inside another transaction() on that
collection - it would wait for itself forever.
"""
import json
import logging
import os
import re
import tempfile
import threading
from contextlib import contextmanager
from pathlib import Path

try:  # fcntl only exists on Unix-like systems (Ubuntu is fine)
    import fcntl
except ImportError:  # pragma: no cover
    fcntl = None

from flask import current_app

from app.utils.helpers import now_iso

logger = logging.getLogger(__name__)

COLLECTIONS = (
    "users",
    "patients",
    "doctors",
    "departments",
    "appointments",
    "medical_records",
    "prescriptions",
    "sessions",
    "activity_log",
)

_NAME_RE = re.compile(r"^[a-z_]+$")


class StorageError(Exception):
    """Raised when stored data cannot be read or written."""


class JsonStore:
    def __init__(self, data_dir):
        self.data_dir = Path(data_dir).resolve()
        self._locks = {}
        self._guard = threading.Lock()

    # -- setup -------------------------------------------------------------
    def initialize(self, collections=COLLECTIONS):
        try:
            self.data_dir.mkdir(parents=True, exist_ok=True)
        except OSError as exc:
            logger.error("Cannot create data directory: %s", exc)
            raise StorageError("Data storage is not available.") from exc
        for name in collections:
            path = self._path(name)
            if not path.exists():
                with self._thread_lock(name), self._file_lock(name):
                    if not path.exists():
                        self._atomic_write(path, [])

    # -- internals ---------------------------------------------------------
    def _path(self, collection):
        if not _NAME_RE.match(collection):
            raise ValueError("Invalid collection name")
        return self.data_dir / f"{collection}.json"

    def _thread_lock(self, collection):
        with self._guard:
            return self._locks.setdefault(collection, threading.Lock())

    @contextmanager
    def _file_lock(self, collection):
        if fcntl is None:  # pragma: no cover
            yield
            return
        try:
            handle = open(self.data_dir / f".{collection}.lock", "a+")
        except OSError as exc:
            logger.error("Cannot open lock file: %s", exc)
            raise StorageError("Data storage is not available.") from exc
        try:
            fcntl.flock(handle, fcntl.LOCK_EX)
            yield
        finally:
            try:
                fcntl.flock(handle, fcntl.LOCK_UN)
            finally:
                handle.close()

    @staticmethod
    def _read_file(path):
        try:
            with open(path, "r", encoding="utf-8") as handle:
                data = json.load(handle)
        except FileNotFoundError:
            return []
        except json.JSONDecodeError as exc:
            logger.error("Malformed JSON in %s: %s", path.name, exc)
            raise StorageError("Stored data could not be read.") from exc
        except OSError as exc:
            logger.error("Cannot read %s: %s", path.name, exc)
            raise StorageError("Stored data could not be read.") from exc
        if not isinstance(data, list):
            logger.error("%s does not contain a JSON list", path.name)
            raise StorageError("Stored data could not be read.")
        return data

    @staticmethod
    def _atomic_write(path, records):
        tmp_name = None
        try:
            with tempfile.NamedTemporaryFile(
                "w",
                encoding="utf-8",
                dir=path.parent,
                prefix=f".{path.name}.",
                suffix=".tmp",
                delete=False,
            ) as tmp:
                tmp_name = tmp.name
                json.dump(records, tmp, indent=2, ensure_ascii=False)
                tmp.flush()
                os.fsync(tmp.fileno())
            os.replace(tmp_name, path)
        except (OSError, TypeError, ValueError) as exc:
            logger.error("Cannot write %s: %s", path.name, exc)
            if tmp_name and os.path.exists(tmp_name):
                try:
                    os.unlink(tmp_name)
                except OSError:
                    pass
            raise StorageError("Data could not be saved.") from exc

    # -- public API --------------------------------------------------------
    def read(self, collection):
        """Return a fresh list of all records (safe to modify; it is a copy)."""
        return self._read_file(self._path(collection))

    @contextmanager
    def transaction(self, collection):
        """Locked read-modify-write.

            with store.transaction("users") as users:
                users.append({...})          # saved automatically when the block ends

        If an exception is raised inside the block, nothing is saved.
        """
        path = self._path(collection)
        with self._thread_lock(collection), self._file_lock(collection):
            records = self._read_file(path)
            yield records
            self._atomic_write(path, records)

    def replace_all(self, collection, records):
        with self.transaction(collection) as current:
            current[:] = records

    def get(self, collection, record_id):
        for record in self.read(collection):
            if record.get("id") == record_id:
                return record
        return None

    def find(self, collection, predicate):
        return [r for r in self.read(collection) if predicate(r)]

    def insert(self, collection, record):
        with self.transaction(collection) as records:
            records.append(record)
        return record

    def update(self, collection, record_id, changes, touch=True):
        """Merge `changes` into a record. Returns the updated record or None."""
        with self.transaction(collection) as records:
            for record in records:
                if record.get("id") == record_id:
                    record.update(changes)
                    if touch and "updated_at" in record and "updated_at" not in changes:
                        record["updated_at"] = now_iso()
                    return dict(record)
        return None

    def delete(self, collection, record_id):
        with self.transaction(collection) as records:
            before = len(records)
            records[:] = [r for r in records if r.get("id") != record_id]
            return len(records) < before


def get_store():
    """The JsonStore belonging to the running Flask app."""
    return current_app.extensions["store"]
