"""Library variable, saved prompt, and import/export routes."""

from __future__ import annotations

from typing import Literal

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import Response
from pydantic import BaseModel, field_validator

from flopsy.api.deps import get_library
from flopsy.library import (
    LibraryFile as LibraryFileModel,
    LibraryManager,
    NameCollisionError,
    NotFoundError,
    SavedPromptSettings,
)

router = APIRouter()

# FastAPI emits separate LibraryFile-Input and LibraryFile-Output schemas for
# this shared persistence model, so name the API-facing roles explicitly here.
LibraryFileInput = LibraryFileModel
LibraryFileOutput = LibraryFileModel


class VariableResponse(BaseModel):
    id: str
    name: str
    values: list[str]
    created_at: int
    updated_at: int


class VariableListResponse(BaseModel):
    variables: list[VariableResponse]


class VariableCreateRequest(BaseModel):
    name: str
    values: list[str]

    @field_validator("values")
    @classmethod
    def values_not_empty(cls, v: list[str]) -> list[str]:
        if not v:
            raise ValueError("values must not be empty")
        return v


class VariableUpdateRequest(BaseModel):
    name: str | None = None
    values: list[str] | None = None


def _variable_to_response(v) -> VariableResponse:
    return VariableResponse.model_validate(v.model_dump())


@router.get("/api/library/variables", response_model=VariableListResponse)
async def list_variables(library: LibraryManager = Depends(get_library)):
    vars_ = await library.list_variables()
    return VariableListResponse(variables=[_variable_to_response(v) for v in vars_])


@router.post("/api/library/variables", response_model=VariableResponse, status_code=201)
async def create_variable(
    body: VariableCreateRequest,
    library: LibraryManager = Depends(get_library),
):
    try:
        v = await library.create_variable(name=body.name, values=body.values)
    except NameCollisionError as e:
        raise HTTPException(409, str(e))
    return _variable_to_response(v)


@router.patch("/api/library/variables/{var_id}", response_model=VariableResponse)
async def update_variable(
    var_id: str,
    body: VariableUpdateRequest,
    library: LibraryManager = Depends(get_library),
):
    patch = body.model_dump(exclude_unset=True)
    try:
        v = await library.update_variable(var_id, **patch)
    except NotFoundError:
        raise HTTPException(404, f"Variable {var_id} not found")
    except NameCollisionError as e:
        raise HTTPException(409, str(e))
    return _variable_to_response(v)


class VariableRenameRequest(BaseModel):
    new_name: str
    cascade: bool = True


class RenameResultResponse(BaseModel):
    variable_id: str
    old_name: str
    new_name: str
    updated_prompt_ids: list[str]


@router.post(
    "/api/library/variables/{var_id}/rename", response_model=RenameResultResponse
)
async def rename_variable(
    var_id: str,
    body: VariableRenameRequest,
    library: LibraryManager = Depends(get_library),
):
    target = await library.get_variable(var_id)
    if not target:
        raise HTTPException(404, f"Variable {var_id} not found")
    try:
        result = await library.rename_variable(
            target.name,
            body.new_name,
            cascade=body.cascade,
        )
    except NameCollisionError as e:
        raise HTTPException(409, str(e))
    except NotFoundError:
        raise HTTPException(404, f"Variable {var_id} not found")
    except ValueError as e:
        raise HTTPException(422, str(e))
    return RenameResultResponse(
        variable_id=result.variable_id,
        old_name=result.old_name,
        new_name=result.new_name,
        updated_prompt_ids=result.updated_prompt_ids,
    )


@router.delete("/api/library/variables/{var_id}", status_code=204)
async def delete_variable(var_id: str, library: LibraryManager = Depends(get_library)):
    try:
        await library.delete_variable(var_id)
    except NotFoundError:
        raise HTTPException(404, f"Variable {var_id} not found")
    return Response(status_code=204)


class SavedPromptResponse(BaseModel):
    id: str
    title: str
    prompt: str
    negative_prompt: str
    model_id: str
    settings: SavedPromptSettings
    created_at: int
    updated_at: int


class SavedPromptListResponse(BaseModel):
    prompts: list[SavedPromptResponse]


class SavedPromptCreateRequest(BaseModel):
    title: str
    prompt: str
    negative_prompt: str = ""
    model_id: str
    settings: SavedPromptSettings


class SavedPromptUpdateRequest(BaseModel):
    title: str | None = None
    prompt: str | None = None
    negative_prompt: str | None = None
    model_id: str | None = None
    settings: SavedPromptSettings | None = None


def _saved_prompt_to_response(sp) -> SavedPromptResponse:
    return SavedPromptResponse.model_validate(sp.model_dump())


@router.get("/api/library/prompts", response_model=SavedPromptListResponse)
async def list_saved_prompts(library: LibraryManager = Depends(get_library)):
    prompts = await library.list_saved_prompts()
    return SavedPromptListResponse(
        prompts=[_saved_prompt_to_response(sp) for sp in prompts]
    )


@router.post(
    "/api/library/prompts", response_model=SavedPromptResponse, status_code=201
)
async def create_saved_prompt(
    body: SavedPromptCreateRequest,
    library: LibraryManager = Depends(get_library),
):
    sp = await library.create_saved_prompt(
        title=body.title,
        prompt=body.prompt,
        negative_prompt=body.negative_prompt,
        model_id=body.model_id,
        settings=body.settings,
    )
    return _saved_prompt_to_response(sp)


@router.patch("/api/library/prompts/{sp_id}", response_model=SavedPromptResponse)
async def update_saved_prompt(
    sp_id: str,
    body: SavedPromptUpdateRequest,
    library: LibraryManager = Depends(get_library),
):
    patch = body.model_dump(exclude_unset=True)
    if "settings" in patch and patch["settings"] is not None:
        patch["settings"] = SavedPromptSettings.model_validate(patch["settings"])
    try:
        sp = await library.update_saved_prompt(sp_id, **patch)
    except NotFoundError:
        raise HTTPException(404, f"Saved prompt {sp_id} not found")
    return _saved_prompt_to_response(sp)


@router.delete("/api/library/prompts/{sp_id}", status_code=204)
async def delete_saved_prompt(
    sp_id: str, library: LibraryManager = Depends(get_library)
):
    try:
        await library.delete_saved_prompt(sp_id)
    except NotFoundError:
        raise HTTPException(404, f"Saved prompt {sp_id} not found")
    return Response(status_code=204)


@router.get("/api/library/export", response_model=LibraryFileOutput)
async def export_library(library: LibraryManager = Depends(get_library)):
    return library.export_data()


class ImportRequest(BaseModel):
    mode: Literal["replace", "merge"]
    data: LibraryFileInput


class ImportConflict(BaseModel):
    kind: str
    original_name: str
    renamed_to: str
    reason: str


class ImportResultResponse(BaseModel):
    imported_variables: int
    imported_prompts: int
    conflicts: list[ImportConflict]


@router.post("/api/library/import", response_model=ImportResultResponse)
async def import_library(
    body: ImportRequest,
    library: LibraryManager = Depends(get_library),
):
    imported_vars, imported_prompts, conflicts = await library.import_library(
        mode=body.mode, data=body.data
    )
    return ImportResultResponse(
        imported_variables=imported_vars,
        imported_prompts=imported_prompts,
        conflicts=[ImportConflict(**c) for c in conflicts],
    )
