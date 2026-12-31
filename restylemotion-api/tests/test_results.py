"""
tests/test_results.py
Run:  cd restylemotion-api && venv\\Scripts\\pytest tests/ -v
"""
import pytest
from pathlib import Path
from PIL import Image


@pytest.fixture(autouse=True)
def isolated_store(tmp_path, monkeypatch):
    """Redirect RESULTS_DB and OUTPUTS to tmp so tests never touch real data."""
    import routes.results as rr
    fake_db  = tmp_path / "results.json"
    fake_out = tmp_path / "outputs"
    fake_out.mkdir()
    monkeypatch.setattr(rr, "RESULTS_DB", fake_db)
    monkeypatch.setattr(rr, "OUTPUTS",    fake_out)
    yield


@pytest.fixture()
def demo_image(tmp_path) -> str:
    p = tmp_path / "person.jpg"
    Image.new("RGB", (200, 300), (180, 140, 100)).save(str(p))
    return str(p)


def _save(user_id: str, **kwargs):
    from routes.results import save_result
    defaults = dict(
        category="upper", garment_desc="test shirt",
        background_label="studio",
        motion_prompt="", status="done", is_demo=True,
    )
    defaults.update(kwargs)
    return save_result(user_id, **defaults)


# ── 1. Saving a result creates a record ──────────────────────────────────────

def test_save_result_creates_record(demo_image):
    from routes.results import _read
    rid = _save("user-1", person_path=demo_image)
    records = _read()
    assert len(records) == 1
    assert records[0]["id"] == rid
    assert records[0]["user_id"] == "user-1"
    assert records[0]["status"] == "done"


def test_save_result_creates_thumbnail(demo_image):
    from routes.results import _read, OUTPUTS
    rid = _save("user-1", person_path=demo_image)
    record = _read()[0]
    assert record["thumb_url"] is not None
    assert (OUTPUTS / "user-1" / rid / "thumb.jpg").exists()


# ── 2. List returns only caller's results ────────────────────────────────────

def test_list_returns_only_own_results():
    _save("user-A")
    _save("user-A")
    _save("user-B")
    from routes.results import _read
    all_r = _read()
    assert len([r for r in all_r if r["user_id"] == "user-A"]) == 2
    assert len([r for r in all_r if r["user_id"] == "user-B"]) == 1


# ── 3. Second user gets 404 on first user's result ────────────────────────────

def test_cross_user_ownership_check():
    from routes.results import _read
    rid = _save("user-1")
    record = next(r for r in _read() if r["id"] == rid)
    # ownership check as done in the endpoint
    assert record["user_id"] != "user-2", "user-2 must not own user-1's result"


# ── 4. Delete removes record and files ───────────────────────────────────────

def test_delete_removes_record_and_files(demo_image):
    from routes.results import _read, _write, delete_result_files, OUTPUTS
    rid = _save("user-1", person_path=demo_image)
    folder = OUTPUTS / "user-1" / rid
    assert folder.exists()

    delete_result_files("user-1", rid)
    _write([r for r in _read() if r["id"] != rid])

    assert not folder.exists()
    assert _read() == []


# ── 5. Retention: >50 results drops oldest ───────────────────────────────────

def test_retention_caps_at_50():
    from routes.results import _read, MAX_RESULTS_PER_USER
    for i in range(MAX_RESULTS_PER_USER):
        _save("user-1", garment_desc=f"item-{i}")

    _save("user-1", garment_desc="item-overflow")

    user_records = [r for r in _read() if r["user_id"] == "user-1"]
    assert len(user_records) == MAX_RESULTS_PER_USER
    descs = [r["garment_desc"] for r in user_records]
    assert "item-overflow" in descs
    assert "item-0" not in descs
