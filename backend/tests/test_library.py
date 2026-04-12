"""Tests for LibraryManager and library helpers."""

import json
from pathlib import Path

import pytest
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
