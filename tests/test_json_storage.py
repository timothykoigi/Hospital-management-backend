import json
import threading

import pytest

from app.services.json_storage import JsonStore, StorageError


@pytest.fixture
def fresh(tmp_path):
    s = JsonStore(tmp_path / "d")
    s.initialize(("things",))
    return s


def test_initialize_creates_empty_file(fresh):
    assert fresh.read("things") == []
    assert (fresh.data_dir / "things.json").exists()


def test_insert_get_update_delete(fresh):
    fresh.insert("things", {"id": "a", "name": "one", "updated_at": "x"})
    assert fresh.get("things", "a")["name"] == "one"
    updated = fresh.update("things", "a", {"name": "two"})
    assert updated["name"] == "two" and updated["updated_at"] != "x"
    assert fresh.update("things", "missing", {"name": "x"}) is None
    assert fresh.delete("things", "a") is True
    assert fresh.delete("things", "a") is False


def test_transaction_rolls_back_on_error(fresh):
    with pytest.raises(RuntimeError):
        with fresh.transaction("things") as items:
            items.append({"id": "x"})
            raise RuntimeError("boom")
    assert fresh.read("things") == []


def test_malformed_json_raises_storage_error_without_path(fresh):
    (fresh.data_dir / "things.json").write_text("{not valid json", encoding="utf-8")
    with pytest.raises(StorageError) as exc:
        fresh.read("things")
    assert str(fresh.data_dir) not in str(exc.value)


def test_wrong_json_shape_is_rejected(fresh):
    (fresh.data_dir / "things.json").write_text('{"a": 1}', encoding="utf-8")
    with pytest.raises(StorageError):
        fresh.read("things")


def test_atomic_write_leaves_no_temp_files(fresh):
    for i in range(5):
        fresh.insert("things", {"id": str(i)})
    leftovers = [p.name for p in fresh.data_dir.iterdir() if p.name.endswith(".tmp")]
    assert leftovers == []
    json.loads((fresh.data_dir / "things.json").read_text())  # still valid JSON


def test_concurrent_writes_do_not_lose_data(fresh):
    def worker(n):
        fresh.insert("things", {"id": f"item{n}"})

    threads = [threading.Thread(target=worker, args=(n,)) for n in range(25)]
    [t.start() for t in threads]
    [t.join() for t in threads]
    assert len(fresh.read("things")) == 25


def test_invalid_collection_name_rejected(fresh):
    with pytest.raises(ValueError):
        fresh.read("../etc/passwd")


def test_api_hides_paths_when_data_file_is_corrupt(app, client, store):
    (store.data_dir / "users.json").write_text("garbage", encoding="utf-8")
    response = client.get("/api/health")
    assert response.status_code == 500
    body = response.get_data(as_text=True)
    assert str(store.data_dir) not in body and ".json" not in body
    assert response.get_json()["error"]["code"] == "storage_error"
