"""Tests for LibraryManager and library helpers."""

import json
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from pydantic import ValidationError


def test_atomic_write_json_creates_file(tmp_path: Path) -> None:
    from flopsy.library import atomic_write_json

    target = tmp_path / "library.json"
    payload = {"schema_version": 1, "variables": [], "saved_prompts": []}

    atomic_write_json(target, payload)

    assert target.exists()
    loaded = json.loads(target.read_text())
    assert loaded == payload


def test_atomic_write_json_overwrites_existing(tmp_path: Path) -> None:
    from flopsy.library import atomic_write_json

    target = tmp_path / "library.json"
    target.write_text('{"old": true}')

    atomic_write_json(target, {"new": True})

    assert json.loads(target.read_text()) == {"new": True}


def test_atomic_write_json_no_temp_left_behind(tmp_path: Path) -> None:
    from flopsy.library import atomic_write_json

    target = tmp_path / "library.json"
    atomic_write_json(target, {"ok": True})

    siblings = list(tmp_path.iterdir())
    assert [s.name for s in siblings] == ["library.json"]


def test_variable_accepts_valid_name() -> None:
    from flopsy.library import Variable

    v = Variable(id="var_01", name="subject", values=["a", "b"], created_at=1, updated_at=1)
    assert v.name == "subject"


@pytest.mark.parametrize("bad_name", ["Subject", "1subject", "sub-ject", "sub ject", "", "a" * 33])
def test_variable_rejects_invalid_name(bad_name: str) -> None:
    from flopsy.library import Variable

    with pytest.raises(ValidationError):
        Variable(id="var_01", name=bad_name, values=["a"], created_at=1, updated_at=1)


def test_variable_rejects_empty_values() -> None:
    from flopsy.library import Variable

    with pytest.raises(ValidationError):
        Variable(id="var_01", name="subject", values=[], created_at=1, updated_at=1)


def test_library_file_defaults() -> None:
    from flopsy.library import LibraryFile

    lf = LibraryFile()
    assert lf.schema_version == 1
    assert lf.variables == []
    assert lf.saved_prompts == []


def test_saved_prompt_roundtrip() -> None:
    from flopsy.library import SavedPrompt, SavedPromptSettings

    sp = SavedPrompt(
        id="sp_01",
        title="Test",
        prompt="a $subject",
        negative_prompt="",
        model_id="test",
        settings=SavedPromptSettings(width=512, height=512, steps=20, guidance_scale=7.5),
        created_at=1,
        updated_at=1,
    )
    assert sp.settings.seed is None
    assert sp.prompt == "a $subject"


async def test_library_manager_loads_empty_on_missing_file(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager

    mgr = LibraryManager(tmp_path / "library.json")
    await mgr.load()

    assert mgr.snapshot() == {}


async def test_library_manager_roundtrips_file(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager, LibraryFile, Variable

    target = tmp_path / "library.json"
    initial = LibraryFile(
        variables=[
            Variable(id="var_01", name="subject", values=["a", "b"], created_at=100, updated_at=100)
        ],
    )
    target.write_text(initial.model_dump_json())

    mgr = LibraryManager(target)
    await mgr.load()

    assert "subject" in mgr.snapshot()
    assert mgr.snapshot()["subject"] == ["a", "b"]


async def test_library_manager_renames_broken_file(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager

    target = tmp_path / "library.json"
    target.write_text("{not json")

    mgr = LibraryManager(target)
    await mgr.load()

    assert mgr.snapshot() == {}
    broken = list(tmp_path.glob("library.json.broken-*"))
    assert len(broken) == 1


async def test_library_manager_rejects_oversized_file(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager, MAX_FILE_SIZE_BYTES

    target = tmp_path / "library.json"
    target.write_bytes(b"x" * (MAX_FILE_SIZE_BYTES + 1))

    mgr = LibraryManager(target)
    await mgr.load()

    assert mgr.snapshot() == {}
    broken = list(tmp_path.glob("library.json.broken-*"))
    assert len(broken) == 1


async def test_library_manager_rejects_unknown_schema_version(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager

    target = tmp_path / "library.json"
    target.write_text('{"schema_version": 99, "variables": [], "saved_prompts": []}')

    mgr = LibraryManager(target)
    await mgr.load()

    assert mgr.snapshot() == {}
    broken = list(tmp_path.glob("library.json.broken-*"))
    assert len(broken) == 1


async def test_create_variable(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager

    mgr = LibraryManager(tmp_path / "library.json")
    await mgr.load()

    v = await mgr.create_variable(name="subject", values=["a", "b"])
    assert v.name == "subject"
    assert v.id.startswith("var_")
    assert mgr.snapshot() == {"subject": ["a", "b"]}


async def test_create_variable_rejects_duplicate_name(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager, NameCollisionError

    mgr = LibraryManager(tmp_path / "library.json")
    await mgr.load()
    await mgr.create_variable(name="subject", values=["a"])

    with pytest.raises(NameCollisionError):
        await mgr.create_variable(name="subject", values=["x"])


async def test_update_variable_partial(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager

    mgr = LibraryManager(tmp_path / "library.json")
    await mgr.load()
    v = await mgr.create_variable(name="subject", values=["a"])

    updated = await mgr.update_variable(v.id, values=["x", "y"])
    assert updated.values == ["x", "y"]
    assert updated.name == "subject"  # unchanged


async def test_update_variable_rename_collision(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager, NameCollisionError

    mgr = LibraryManager(tmp_path / "library.json")
    await mgr.load()
    await mgr.create_variable(name="subject", values=["a"])
    v2 = await mgr.create_variable(name="outfit", values=["x"])

    with pytest.raises(NameCollisionError):
        await mgr.update_variable(v2.id, name="subject")


async def test_delete_variable(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager

    mgr = LibraryManager(tmp_path / "library.json")
    await mgr.load()
    v = await mgr.create_variable(name="subject", values=["a"])

    await mgr.delete_variable(v.id)
    assert mgr.snapshot() == {}


async def test_crud_persists_to_disk(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager

    target = tmp_path / "library.json"

    mgr1 = LibraryManager(target)
    await mgr1.load()
    await mgr1.create_variable(name="subject", values=["a", "b"])

    mgr2 = LibraryManager(target)
    await mgr2.load()
    assert mgr2.snapshot() == {"subject": ["a", "b"]}


async def test_update_unknown_id_raises(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager, NotFoundError

    mgr = LibraryManager(tmp_path / "library.json")
    await mgr.load()

    with pytest.raises(NotFoundError):
        await mgr.update_variable("var_missing", values=["a"])


async def test_delete_unknown_id_raises(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager, NotFoundError

    mgr = LibraryManager(tmp_path / "library.json")
    await mgr.load()

    with pytest.raises(NotFoundError):
        await mgr.delete_variable("var_missing")


async def test_list_variables(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager

    mgr = LibraryManager(tmp_path / "library.json")
    await mgr.load()
    await mgr.create_variable(name="subject", values=["a"])
    await mgr.create_variable(name="outfit", values=["x", "y"])

    all_vars = await mgr.list_variables()
    assert len(all_vars) == 2
    assert {v.name for v in all_vars} == {"subject", "outfit"}


# ── Integration tests: variable CRUD routes ───────────────────────


@pytest.fixture
def client_with_library(tmp_path: Path):
    """Return (client, library) with get_library overridden for isolation."""
    from flopsy.server import app, get_library
    from flopsy.library import LibraryManager
    import asyncio

    library = LibraryManager(tmp_path / "library.json")
    asyncio.get_event_loop().run_until_complete(library.load())

    async def override_get_library():
        return library

    app.dependency_overrides[get_library] = override_get_library
    try:
        yield TestClient(app), library
    finally:
        app.dependency_overrides.clear()


def test_post_variable_returns_201(client_with_library) -> None:
    client, _ = client_with_library
    r = client.post("/api/library/variables", json={"name": "subject", "values": ["a", "b"]})
    assert r.status_code == 201
    body = r.json()
    assert body["name"] == "subject"
    assert body["values"] == ["a", "b"]
    assert body["id"].startswith("var_")


def test_get_variables_after_post(client_with_library) -> None:
    client, _ = client_with_library
    client.post("/api/library/variables", json={"name": "subject", "values": ["a"]})
    r = client.get("/api/library/variables")
    assert r.status_code == 200
    assert len(r.json()["variables"]) == 1


def test_post_duplicate_name_returns_409(client_with_library) -> None:
    client, _ = client_with_library
    client.post("/api/library/variables", json={"name": "subject", "values": ["a"]})
    r = client.post("/api/library/variables", json={"name": "subject", "values": ["x"]})
    assert r.status_code == 409


def test_post_empty_values_returns_422(client_with_library) -> None:
    client, _ = client_with_library
    r = client.post("/api/library/variables", json={"name": "subject", "values": []})
    assert r.status_code == 422


def test_patch_variable(client_with_library) -> None:
    client, _ = client_with_library
    created = client.post("/api/library/variables", json={"name": "subject", "values": ["a"]}).json()
    r = client.patch(f"/api/library/variables/{created['id']}", json={"values": ["x", "y"]})
    assert r.status_code == 200
    assert r.json()["values"] == ["x", "y"]


def test_delete_variable_returns_204_empty_body(client_with_library) -> None:
    client, _ = client_with_library
    created = client.post("/api/library/variables", json={"name": "subject", "values": ["a"]}).json()
    r = client.delete(f"/api/library/variables/{created['id']}")
    assert r.status_code == 204
    assert r.content == b""


def test_delete_unknown_returns_404(client_with_library) -> None:
    client, _ = client_with_library
    r = client.delete("/api/library/variables/var_missing")
    assert r.status_code == 404


# ── Unit tests: SavedPrompt CRUD + rename_variable ───────────────


@pytest.mark.asyncio
async def test_create_saved_prompt(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager, SavedPromptSettings

    mgr = LibraryManager(tmp_path / "library.json")
    await mgr.load()

    sp = await mgr.create_saved_prompt(
        title="Test",
        prompt="a $subject",
        negative_prompt="",
        model_id="test-model",
        settings=SavedPromptSettings(width=512, height=512, steps=20, guidance_scale=7.5),
    )
    assert sp.id.startswith("sp_")
    assert sp.prompt == "a $subject"


@pytest.mark.asyncio
async def test_list_saved_prompts(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager, SavedPromptSettings

    mgr = LibraryManager(tmp_path / "library.json")
    await mgr.load()
    settings = SavedPromptSettings(width=512, height=512, steps=20, guidance_scale=7.5)
    await mgr.create_saved_prompt(title="A", prompt="x", negative_prompt="", model_id="m", settings=settings)
    await mgr.create_saved_prompt(title="B", prompt="y", negative_prompt="", model_id="m", settings=settings)

    prompts = await mgr.list_saved_prompts()
    assert len(prompts) == 2


@pytest.mark.asyncio
async def test_delete_saved_prompt(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager, SavedPromptSettings

    mgr = LibraryManager(tmp_path / "library.json")
    await mgr.load()
    sp = await mgr.create_saved_prompt(
        title="T", prompt="x", negative_prompt="", model_id="m",
        settings=SavedPromptSettings(width=512, height=512, steps=20, guidance_scale=7.5),
    )
    await mgr.delete_saved_prompt(sp.id)
    assert await mgr.list_saved_prompts() == []


@pytest.mark.asyncio
async def test_update_saved_prompt(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager, SavedPromptSettings

    mgr = LibraryManager(tmp_path / "library.json")
    await mgr.load()
    sp = await mgr.create_saved_prompt(
        title="T", prompt="x", negative_prompt="", model_id="m",
        settings=SavedPromptSettings(width=512, height=512, steps=20, guidance_scale=7.5),
    )
    updated = await mgr.update_saved_prompt(sp.id, title="New Title")
    assert updated.title == "New Title"
    assert updated.prompt == "x"


@pytest.mark.asyncio
async def test_update_saved_prompt_unknown_raises(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager, NotFoundError

    mgr = LibraryManager(tmp_path / "library.json")
    await mgr.load()
    with pytest.raises(NotFoundError):
        await mgr.update_saved_prompt("sp_missing", title="X")


@pytest.mark.asyncio
async def test_delete_saved_prompt_unknown_raises(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager, NotFoundError

    mgr = LibraryManager(tmp_path / "library.json")
    await mgr.load()
    with pytest.raises(NotFoundError):
        await mgr.delete_saved_prompt("sp_missing")


@pytest.mark.asyncio
async def test_rename_variable_with_cascade(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager, SavedPromptSettings

    mgr = LibraryManager(tmp_path / "library.json")
    await mgr.load()
    await mgr.create_variable(name="subject", values=["a"])
    sp = await mgr.create_saved_prompt(
        title="T",
        prompt="a $subject wearing blue",
        negative_prompt="",
        model_id="m",
        settings=SavedPromptSettings(width=512, height=512, steps=20, guidance_scale=7.5),
    )

    result = await mgr.rename_variable("subject", "character", cascade=True)
    assert sp.id in result.updated_prompt_ids

    prompts = await mgr.list_saved_prompts()
    assert prompts[0].prompt == "a $character wearing blue"


@pytest.mark.asyncio
async def test_rename_variable_no_cascade_leaves_references(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager, SavedPromptSettings

    mgr = LibraryManager(tmp_path / "library.json")
    await mgr.load()
    await mgr.create_variable(name="subject", values=["a"])
    await mgr.create_saved_prompt(
        title="T",
        prompt="a $subject wearing blue",
        negative_prompt="",
        model_id="m",
        settings=SavedPromptSettings(width=512, height=512, steps=20, guidance_scale=7.5),
    )

    await mgr.rename_variable("subject", "character", cascade=False)
    prompts = await mgr.list_saved_prompts()
    assert prompts[0].prompt == "a $subject wearing blue"


@pytest.mark.asyncio
async def test_rename_variable_collision_raises(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager, NameCollisionError

    mgr = LibraryManager(tmp_path / "library.json")
    await mgr.load()
    await mgr.create_variable(name="subject", values=["a"])
    await mgr.create_variable(name="character", values=["b"])

    with pytest.raises(NameCollisionError):
        await mgr.rename_variable("subject", "character", cascade=True)


@pytest.mark.asyncio
async def test_rename_variable_unknown_raises(tmp_path: Path) -> None:
    from flopsy.library import LibraryManager, NotFoundError

    mgr = LibraryManager(tmp_path / "library.json")
    await mgr.load()
    with pytest.raises(NotFoundError):
        await mgr.rename_variable("nonexistent", "new_name", cascade=False)


# ── Integration tests: saved prompt CRUD routes ──────────────────


def test_post_saved_prompt_201(client_with_library) -> None:
    client, _ = client_with_library
    body = {
        "title": "Test",
        "prompt": "a $subject",
        "negative_prompt": "",
        "model_id": "m",
        "settings": {"width": 512, "height": 512, "steps": 20, "guidance_scale": 7.5},
    }
    r = client.post("/api/library/prompts", json=body)
    assert r.status_code == 201
    assert r.json()["title"] == "Test"


def test_get_saved_prompts(client_with_library) -> None:
    client, _ = client_with_library
    body = {
        "title": "Test",
        "prompt": "x",
        "negative_prompt": "",
        "model_id": "m",
        "settings": {"width": 512, "height": 512, "steps": 20, "guidance_scale": 7.5},
    }
    client.post("/api/library/prompts", json=body)
    r = client.get("/api/library/prompts")
    assert r.status_code == 200
    assert len(r.json()["prompts"]) == 1


def test_delete_saved_prompt_204(client_with_library) -> None:
    client, _ = client_with_library
    body = {
        "title": "Test",
        "prompt": "x",
        "negative_prompt": "",
        "model_id": "m",
        "settings": {"width": 512, "height": 512, "steps": 20, "guidance_scale": 7.5},
    }
    created = client.post("/api/library/prompts", json=body).json()
    r = client.delete(f"/api/library/prompts/{created['id']}")
    assert r.status_code == 204


def test_patch_saved_prompt(client_with_library) -> None:
    client, _ = client_with_library
    body = {
        "title": "Test",
        "prompt": "x",
        "negative_prompt": "",
        "model_id": "m",
        "settings": {"width": 512, "height": 512, "steps": 20, "guidance_scale": 7.5},
    }
    created = client.post("/api/library/prompts", json=body).json()
    r = client.patch(f"/api/library/prompts/{created['id']}", json={"title": "Updated"})
    assert r.status_code == 200
    assert r.json()["title"] == "Updated"


def test_delete_unknown_saved_prompt_404(client_with_library) -> None:
    client, _ = client_with_library
    r = client.delete("/api/library/prompts/sp_missing")
    assert r.status_code == 404


# ── Integration tests: export/import routes ────────────────────


def test_export_returns_library_file(client_with_library) -> None:
    client, _ = client_with_library
    client.post("/api/library/variables", json={"name": "subject", "values": ["a"]})
    r = client.get("/api/library/export")
    assert r.status_code == 200
    data = r.json()
    assert data["schema_version"] == 1
    assert len(data["variables"]) == 1


def test_import_replace_mode(client_with_library) -> None:
    client, _ = client_with_library
    payload = {
        "mode": "replace",
        "data": {
            "schema_version": 1,
            "variables": [
                {"id": "var_imported", "name": "imported", "values": ["x"],
                 "created_at": 100, "updated_at": 100}
            ],
            "saved_prompts": [],
        },
    }
    r = client.post("/api/library/import", json=payload)
    assert r.status_code == 200
    body = r.json()
    assert body["imported_variables"] == 1
    assert body["imported_prompts"] == 0
    assert body["conflicts"] == []


def test_import_merge_with_collision(client_with_library) -> None:
    client, _ = client_with_library
    client.post("/api/library/variables", json={"name": "subject", "values": ["old"]})
    payload = {
        "mode": "merge",
        "data": {
            "schema_version": 1,
            "variables": [
                {"id": "var_new", "name": "subject", "values": ["new"],
                 "created_at": 100, "updated_at": 100}
            ],
            "saved_prompts": [],
        },
    }
    r = client.post("/api/library/import", json=payload)
    assert r.status_code == 200
    assert r.json()["conflicts"][0]["renamed_to"] == "subject_2"


def test_import_merge_deduplicates_prompt_ids(client_with_library) -> None:
    client, _ = client_with_library
    body = {
        "title": "Test",
        "prompt": "x",
        "negative_prompt": "",
        "model_id": "m",
        "settings": {"width": 512, "height": 512, "steps": 20, "guidance_scale": 7.5},
    }
    created = client.post("/api/library/prompts", json=body).json()
    # Import the same prompt by ID — should not duplicate
    payload = {
        "mode": "merge",
        "data": {
            "schema_version": 1,
            "variables": [],
            "saved_prompts": [
                {"id": created["id"], "title": "Test", "prompt": "x",
                 "negative_prompt": "", "model_id": "m",
                 "settings": {"width": 512, "height": 512, "steps": 20, "guidance_scale": 7.5},
                 "created_at": 100, "updated_at": 100}
            ],
        },
    }
    r = client.post("/api/library/import", json=payload)
    assert r.status_code == 200
    prompts = client.get("/api/library/prompts").json()["prompts"]
    assert len(prompts) == 1


def test_import_invalid_mode_returns_422(client_with_library) -> None:
    client, _ = client_with_library
    payload = {"mode": "invalid", "data": {"schema_version": 1, "variables": [], "saved_prompts": []}}
    r = client.post("/api/library/import", json=payload)
    assert r.status_code == 422


def test_import_invalid_data_returns_422(client_with_library) -> None:
    client, _ = client_with_library
    payload = {
        "mode": "replace",
        "data": {
            "schema_version": 1,
            "variables": [{"id": "bad", "name": "INVALID NAME", "values": ["x"], "created_at": 1, "updated_at": 1}],
            "saved_prompts": [],
        },
    }
    r = client.post("/api/library/import", json=payload)
    assert r.status_code == 422
