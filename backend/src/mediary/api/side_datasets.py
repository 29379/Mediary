"""SIDE DATASET CRUD (thin; logic in mediary.side_datasets.service)."""

import uuid
from collections.abc import Callable
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field, computed_field

from mediary.api.deps import Db, read_image_body
from mediary.library.enums import Visibility
from mediary.side_datasets import images, service, stats
from mediary.side_datasets.models import SideDataset, SideItem, SideSubject
from mediary.side_datasets.parameters import DatasetParameters
from mediary.side_datasets.service import DictionaryRow, ItemChange

router = APIRouter(prefix="/api/side-datasets", tags=["side datasets"])

NonEmpty = Field(min_length=1)


class SideDatasetIn(BaseModel):
    name: str = NonEmpty
    rating_min: int | None = None  # None = the default scale (side_datasets.toml)
    rating_max: int | None = None
    zero_unrated: bool = True
    visibility: Visibility = Visibility.FRIENDS
    parameters: DatasetParameters | None = None


class SideDatasetPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1)
    rating_min: int | None = None
    rating_max: int | None = None
    zero_unrated: bool | None = None
    visibility: Visibility | None = None


class SideDatasetSummaryOut(BaseModel):
    id: uuid.UUID
    name: str
    visibility: Visibility
    subjects: int
    items: int


class SideDictionaryEntry(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    category: str = NonEmpty
    group: str = NonEmpty
    source: str = NonEmpty


class SideSubjectOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    label: str
    short_label: str
    position: int
    entry_id: uuid.UUID | None
    items: int


class SideDatasetOut(BaseModel):
    id: uuid.UUID
    name: str
    rating_min: int
    rating_max: int
    zero_unrated: bool
    visibility: Visibility
    parameters: DatasetParameters
    dictionary: list[SideDictionaryEntry]
    subjects: list[SideSubjectOut]


class SideSubjectIn(BaseModel):
    label: str = NonEmpty
    short_label: str | None = Field(default=None, min_length=1)  # None = the label
    entry_id: uuid.UUID | None = None


class SideSubjectPatch(BaseModel):
    label: str | None = Field(default=None, min_length=1)
    short_label: str | None = Field(default=None, min_length=1)
    entry_id: uuid.UUID | None = None
    unlink_entry: bool = False


class SideItemOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    subject_id: uuid.UUID
    name: str
    category: str
    rating: int
    play_order: int
    image_path: str | None  # `upload:<file>` for an uploaded image, else the sheet's text
    note: str | None

    @computed_field  # type: ignore[prop-decorator]
    @property
    def image_url(self) -> str | None:
        """The uploaded image's URL; None when there is no file (no image, or a sheet path)."""
        return images.image_url(self.image_path)


class SideItemIn(BaseModel):
    name: str = NonEmpty
    category: str = NonEmpty
    rating: int = 0
    image_path: str | None = None
    note: str | None = None


class SideItemPatch(BaseModel):
    name: str | None = Field(default=None, min_length=1)
    category: str | None = Field(default=None, min_length=1)
    rating: int | None = None
    image_path: str | None = None
    note: str | None = None
    clear: list[Literal["image_path", "note"]] = []


class SideOrderIn(BaseModel):
    item_ids: list[uuid.UUID]  # every item of the subject, in the new PLAY ORDER


class SideSubjectOrderIn(BaseModel):
    subject_ids: list[uuid.UUID]  # every subject of the dataset, in the new order


class SideChangesIn(BaseModel):
    changes: list[ItemChange]  # from an import result; the user may drop some


class SideChangesOut(BaseModel):
    applied: int


def _dataset_out(dataset: SideDataset) -> SideDatasetOut:
    return SideDatasetOut(
        id=dataset.id,
        name=dataset.name,
        rating_min=dataset.rating_min,
        rating_max=dataset.rating_max,
        zero_unrated=dataset.zero_unrated,
        visibility=dataset.visibility,
        parameters=service.parameters_of(dataset),
        dictionary=[SideDictionaryEntry.model_validate(entry) for entry in dataset.dictionary],
        subjects=[_subject_out(subject) for subject in dataset.subjects],
    )


def _subject_out(subject: SideSubject) -> SideSubjectOut:
    return SideSubjectOut(
        id=subject.id,
        label=subject.label,
        short_label=subject.short_label,
        position=subject.position,
        entry_id=subject.entry_id,
        items=len(subject.items),
    )


def _dataset_or_404(db: Db, dataset_id: uuid.UUID) -> SideDataset:
    dataset = service.get_dataset(db, dataset_id)
    if dataset is None:
        raise HTTPException(404, "side dataset not found")
    return dataset


def _subject_or_404(db: Db, dataset_id: uuid.UUID, subject_id: uuid.UUID) -> SideSubject:
    subject = service.get_subject(db, _dataset_or_404(db, dataset_id), subject_id)
    if subject is None:
        raise HTTPException(404, "subject not found")
    return subject


def _item_or_404(db: Db, dataset_id: uuid.UUID, item_id: uuid.UUID) -> SideItem:
    item = service.get_item(db, _dataset_or_404(db, dataset_id), item_id)
    if item is None:
        raise HTTPException(404, "item not found")
    return item


def _run[T](action: Callable[[], T]) -> T:
    """Service errors → 409 (a name taken) or 422 (an invalid value)."""
    try:
        return action()
    except service.DuplicateNameError as error:
        raise HTTPException(409, str(error)) from error
    except service.InvalidValueError as error:
        raise HTTPException(422, str(error)) from error


# --- datasets ------------------------------------------------------------------------------


@router.get("")
def list_datasets(db: Db) -> list[SideDatasetSummaryOut]:
    return [
        SideDatasetSummaryOut(
            id=summary.dataset.id,
            name=summary.dataset.name,
            visibility=summary.dataset.visibility,
            subjects=summary.subjects,
            items=summary.items,
        )
        for summary in service.list_datasets(db)
    ]


@router.post("", status_code=201)
def create_dataset(body: SideDatasetIn, db: Db) -> SideDatasetOut:
    dataset = _run(
        lambda: service.create_dataset(
            db, **body.model_dump(exclude={"parameters"}), parameters=body.parameters
        )
    )
    return _dataset_out(dataset)


@router.get("/{dataset_id}")
def get_dataset(dataset_id: uuid.UUID, db: Db) -> SideDatasetOut:
    """The dataset with its PARAMETERS, DICTIONARY and SUBJECTS (in order, with item counts)."""
    return _dataset_out(_dataset_or_404(db, dataset_id))


@router.patch("/{dataset_id}")
def update_dataset(dataset_id: uuid.UUID, body: SideDatasetPatch, db: Db) -> SideDatasetOut:
    dataset = _dataset_or_404(db, dataset_id)
    _run(lambda: service.update_dataset(db, dataset, **body.model_dump()))
    return _dataset_out(dataset)


@router.delete("/{dataset_id}", status_code=204)
def delete_dataset(dataset_id: uuid.UUID, db: Db) -> Response:
    service.delete_dataset(db, _dataset_or_404(db, dataset_id))
    return Response(status_code=204)


@router.put("/{dataset_id}/parameters")
def set_parameters(dataset_id: uuid.UUID, body: DatasetParameters, db: Db) -> SideDatasetOut:
    dataset = _dataset_or_404(db, dataset_id)
    service.set_parameters(db, dataset, body)
    return _dataset_out(dataset)


@router.put("/{dataset_id}/dictionary")
def set_dictionary(
    dataset_id: uuid.UUID, body: list[SideDictionaryEntry], db: Db
) -> SideDatasetOut:
    """Replace the DICTIONARY (category → group, source) with the given rows, in order."""
    dataset = _dataset_or_404(db, dataset_id)
    rows = [DictionaryRow(row.category, row.group, row.source) for row in body]
    _run(lambda: service.set_dictionary(db, dataset, rows))
    return _dataset_out(dataset)


@router.get("/{dataset_id}/stats")
def get_stats(dataset_id: uuid.UUID, db: Db) -> stats.SideDatasetStats:
    """Every panel table and chart series, computed from the current data."""
    dataset = _dataset_or_404(db, dataset_id)
    return stats.compute_stats(service.stats_input(db, dataset))


@router.get("/{dataset_id}/explorer")
def get_explorer(
    dataset_id: uuid.UUID, subject: uuid.UUID, db: Db, perspective: str = stats.ALL
) -> stats.SideExplorer:
    """One subject's rated items in PLAY ORDER with the moving average.

    `perspective` = `all` or `group:<group label>`.
    """
    subject_row = _subject_or_404(db, dataset_id, subject)
    data = service.stats_input(db, subject_row.dataset)
    try:
        return stats.explore(data, subject_row.id, perspective)
    except stats.UnknownPerspectiveError as error:
        raise HTTPException(422, str(error)) from error


@router.post("/{dataset_id}/import-changes")
def apply_import_changes(dataset_id: uuid.UUID, body: SideChangesIn, db: Db) -> SideChangesOut:
    """Apply the re-import changes the user confirmed (from the import job's result)."""
    dataset = _dataset_or_404(db, dataset_id)
    return SideChangesOut(applied=_run(lambda: service.apply_changes(db, dataset, body.changes)))


# --- subjects ------------------------------------------------------------------------------


@router.post("/{dataset_id}/subjects", status_code=201)
def add_subject(dataset_id: uuid.UUID, body: SideSubjectIn, db: Db) -> SideSubjectOut:
    dataset = _dataset_or_404(db, dataset_id)
    subject = _run(
        lambda: service.add_subject(db, dataset, body.label, body.short_label, body.entry_id)
    )
    return _subject_out(subject)


@router.put("/{dataset_id}/subjects/order")
def reorder_subjects(
    dataset_id: uuid.UUID, body: SideSubjectOrderIn, db: Db
) -> list[SideSubjectOut]:
    """Set the SUBJECT order (tables, charts and the Data tab follow it); returns the subjects."""
    dataset = _dataset_or_404(db, dataset_id)
    _run(lambda: service.reorder_subjects(db, dataset, body.subject_ids))
    return [_subject_out(subject) for subject in dataset.subjects]


@router.patch("/{dataset_id}/subjects/{subject_id}")
def update_subject(
    dataset_id: uuid.UUID, subject_id: uuid.UUID, body: SideSubjectPatch, db: Db
) -> SideSubjectOut:
    subject = _subject_or_404(db, dataset_id, subject_id)
    _run(lambda: service.update_subject(db, subject, **body.model_dump()))
    return _subject_out(subject)


@router.delete("/{dataset_id}/subjects/{subject_id}", status_code=204)
def delete_subject(dataset_id: uuid.UUID, subject_id: uuid.UUID, db: Db) -> Response:
    """Delete a subject and all its items."""
    service.delete_subject(db, _subject_or_404(db, dataset_id, subject_id))
    return Response(status_code=204)


@router.put("/{dataset_id}/subjects/{subject_id}/order")
def reorder_items(
    dataset_id: uuid.UUID, subject_id: uuid.UUID, body: SideOrderIn, db: Db
) -> list[SideItemOut]:
    """Set the subject's PLAY ORDER; returns its items in the new order."""
    subject = _subject_or_404(db, dataset_id, subject_id)
    _run(lambda: service.reorder_items(db, subject, body.item_ids))
    return [SideItemOut.model_validate(item) for item in subject.items]


# --- items ---------------------------------------------------------------------------------


@router.get("/{dataset_id}/items")
def list_items(
    dataset_id: uuid.UUID, db: Db, subject: uuid.UUID | None = None
) -> list[SideItemOut]:
    """Items by subject, then PLAY ORDER; `subject` limits them to one subject."""
    dataset = _dataset_or_404(db, dataset_id)
    only = _subject_or_404(db, dataset_id, subject) if subject is not None else None
    return [SideItemOut.model_validate(item) for item in service.list_items(db, dataset, only)]


@router.post("/{dataset_id}/subjects/{subject_id}/items", status_code=201)
def add_item(dataset_id: uuid.UUID, subject_id: uuid.UUID, body: SideItemIn, db: Db) -> SideItemOut:
    """Add an item at the end of the subject's PLAY ORDER."""
    subject = _subject_or_404(db, dataset_id, subject_id)
    item = _run(
        lambda: service.add_item(
            db,
            subject,
            body.name,
            body.category,
            body.rating,
            image_path=body.image_path,
            note=body.note,
        )
    )
    return SideItemOut.model_validate(item)


@router.patch("/{dataset_id}/items/{item_id}")
def update_item(
    dataset_id: uuid.UUID, item_id: uuid.UUID, body: SideItemPatch, db: Db
) -> SideItemOut:
    item = _item_or_404(db, dataset_id, item_id)
    _run(lambda: service.update_item(db, item, **body.model_dump()))
    return SideItemOut.model_validate(item)


def _image_store(request: Request) -> images.ItemImageStore:
    return images.ItemImageStore.for_data_dir(request.app.state.settings.data_dir)


@router.post(
    "/{dataset_id}/items/{item_id}/image",
    openapi_extra={
        "requestBody": {
            "required": True,
            "content": {"image/*": {"schema": {"type": "string", "format": "binary"}}},
        }
    },
)
async def upload_item_image(
    dataset_id: uuid.UUID, item_id: uuid.UUID, request: Request
) -> SideItemOut:
    """Upload an item's image (the raw bytes as the body; PNG, JPEG, WebP or GIF). It replaces
    the current image; a boss re-import never proposes to change it."""
    store = _image_store(request)
    data = await read_image_body(request, store.settings.max_bytes)
    with request.app.state.sessions.begin() as db:
        item = _item_or_404(db, dataset_id, item_id)
        unused = _run(lambda: service.set_item_image(db, store, item, data))
        out = SideItemOut.model_validate(item)
    store.discard(unused)
    return out


@router.delete("/{dataset_id}/items/{item_id}/image")
def remove_item_image(dataset_id: uuid.UUID, item_id: uuid.UUID, request: Request) -> SideItemOut:
    """Remove an item's image; an uploaded file no other item uses is deleted."""
    store = _image_store(request)
    with request.app.state.sessions.begin() as db:
        item = _item_or_404(db, dataset_id, item_id)
        unused = service.remove_item_image(db, item)
        out = SideItemOut.model_validate(item)
    store.discard(unused)
    return out


@router.get("/images/{file_name}", response_class=FileResponse)
def item_image_file(file_name: str, request: Request) -> FileResponse:
    """An uploaded item image (URLs come with each item as `image_url`)."""
    path = _image_store(request).path(file_name)
    if path is None:
        raise HTTPException(404, "no such image")
    media_type = images.MEDIA_TYPES.get(path.suffix.removeprefix("."), "application/octet-stream")
    return FileResponse(path, media_type=media_type, headers=images.IMMUTABLE)


@router.delete("/{dataset_id}/items/{item_id}", status_code=204)
def delete_item(dataset_id: uuid.UUID, item_id: uuid.UUID, db: Db) -> Response:
    """Delete an item; the items after it move up in the PLAY ORDER."""
    service.delete_item(db, _item_or_404(db, dataset_id, item_id))
    return Response(status_code=204)
