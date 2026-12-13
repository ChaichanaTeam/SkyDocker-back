from contextlib import asynccontextmanager
from typing import Any, AsyncIterator

from fastapi import Request
from fastapi.concurrency import run_in_threadpool
from loguru import logger
from starlette.datastructures import UploadFile as StarletteUploadFile

from backend_src.api.exceptions import APIExceptions, EntityError
from backend_src.api.v1.verification.schema import ReviewHolder
from backend_src.cache import AsyncRedisSession, REVIEW_LOCK_TTL_SECONDS, acquire_review_lock, release_review_lock
from backend_src.db import AsyncDBSession, Queries
from backend_src.dronepark import class_mass_conflict, model_key, take_off_mass
from backend_src.models import AfdModerator, Drone, Model
from backend_src.photo import PhotoError, PhotoTooLarge, PhotoTooSmall, UnreadablePhoto, compress_photo
from backend_src.storage import (
    CATALOG_BUCKET, MAX_PHOTO_SIZE, MULTIPART_OVERHEAD, PHOTO_CACHE_CONTROL, DocumentTooLarge, Storage, UnsupportedDocument,
    check_photo_size, detect_photo_format, model_photo_key,
)
from .schema import (
    ClassConflict, DroneModelCreate, ModelCorrection, ModelDroneRead, ModelReplacement, ModelReview, UnverifiedModelRead,
)


async def get_catalog(db: AsyncDBSession) -> list[Model]:
    return await Queries.Model.get_verified(db)


async def create(data: DroneModelCreate, db: AsyncDBSession) -> Model:
    """Puts the model straight into the catalog, no pilot typed it in."""
    key = model_key(data.manufacturer, data.model_name)
    for listed in await Queries.Model.get_verified(db):
        if model_key(listed.manufacturer, listed.model_name) == key:
            raise APIExceptions.conflict({
                "msg": f"{listed.manufacturer} {listed.model_name} is in the catalog already",
                "model_id": listed.id,
            })

    typed_in = [
        model.id for model in await Queries.Model.get_unverified(db)
        if model_key(model.manufacturer, model.model_name) == key
    ]
    if typed_in:
        raise APIExceptions.conflict({
            "msg": f"Pilots typed in {data.manufacturer} {data.model_name} already, "
                   "approve one of the models and replace the others with it",
            "unverified_model_ids": typed_in,
        })

    model = Model(**data.model_dump(), is_model_verified=True)
    db.add(model)
    await db.flush()
    model_id = model.id
    await db.commit()

    return await Queries.Model.get_by_id(model_id, db) # type: ignore[return-value]


_PHOTO_ERROR_TYPES: dict[type[PhotoError], str] = {
    UnreadablePhoto: "unreadable_photo",
    PhotoTooSmall: "photo_too_small",
    PhotoTooLarge: "photo_too_large",
}


def _photo_error(msg: str, type: str, input: Any) -> EntityError:
    return {
        "type": f"drone_model.{type}",
        "loc": ["body", "photo"],
        "msg": msg,
        "input": input,
    }


async def set_photo(model_id: int, request: Request, db: AsyncDBSession, storage: Storage) -> Model:
    """Stores the photo as a WebP square under a new key, then points the model to it and removes the previous one."""
    # The body is not touched until the model is known to be in the catalog
    model = await _catalog_model(model_id, db)

    # A chunked body has no length to trust, the limit is enforced before reading it
    limit = MAX_PHOTO_SIZE + MULTIPART_OVERHEAD
    if int(request.headers.get("content-length") or limit + 1) > limit:
        raise APIExceptions.content_too_large(f"Photo is larger than {MAX_PHOTO_SIZE // (1024 * 1024)} MB")

    async with request.form(max_files=1, max_fields=1) as form:
        upload = form.get("photo")
        if not isinstance(upload, StarletteUploadFile):
            raise APIExceptions.unprocessable([_photo_error("Pass one photo file in the photo field", "photo_missing", None)])

        try:
            check_photo_size(upload)
        except DocumentTooLarge as e:
            raise APIExceptions.content_too_large(str(e))

        # The signature check stays: it is cheap and keeps other files away from the decoder
        try:
            await detect_photo_format(upload)
        except UnsupportedDocument as e:
            raise APIExceptions.unprocessable([_photo_error(str(e), "unsupported_photo", upload.filename)])

        filename = upload.filename
        body = await upload.read()

    # Decoding and encoding hold the CPU, the event loop must not wait for it
    try:
        body = await run_in_threadpool(compress_photo, body)
    except PhotoError as e:
        raise APIExceptions.unprocessable([_photo_error(str(e), _PHOTO_ERROR_TYPES[type(e)], filename)])

    key = model_photo_key(model_id, "webp")
    await storage.put_object(CATALOG_BUCKET, key, body, "image/webp", cache_control=PHOTO_CACHE_CONTROL)

    previous = model.photo_path
    model.photo_path = key
    try:
        await db.commit()
    except Exception:
        await db.rollback()
        await _drop_photo(storage, key)
        raise

    if previous is not None:
        await _drop_photo(storage, previous)

    return await Queries.Model.get_by_id(model_id, db) # type: ignore[return-value]


async def delete_photo(model_id: int, db: AsyncDBSession, storage: Storage) -> None:
    model = await _catalog_model(model_id, db)

    previous = model.photo_path
    if previous is None:
        return

    model.photo_path = None
    await db.commit()
    await _drop_photo(storage, previous)


async def _catalog_model(model_id: int, db: AsyncDBSession) -> Model:
    model = await Queries.Model.get_by_id(model_id, db)
    if model is None:
        raise APIExceptions.not_found("Drone model not found")

    if not model.is_model_verified:
        raise APIExceptions.conflict("Only a catalog model has a photo, approve the model first")

    return model


async def _drop_photo(storage: Storage, key: str) -> None:
    """Removes a photo no model points to, a leftover object is better than a failed request."""
    try:
        await storage.delete_objects(CATALOG_BUCKET, [key])
    except Exception as e:
        logger.warning(f"Drone model photo {key} was not deleted from the storage: {e}")


async def list_unverified(db: AsyncDBSession) -> list[UnverifiedModelRead]:
    models = await Queries.Model.get_unverified(db)
    drones = await Queries.Model.get_drones_of([model.id for model in models], db)

    return [
        UnverifiedModelRead.model_validate({
            **{field: getattr(model, field) for field in UnverifiedModelRead.model_fields if field != "drones"},
            "drones": [ModelDroneRead.from_drone(drone) for drone in drones if drone.model_id == model.id],
        })
        for model in models
    ]


_REVIEW_LOCK_KIND = "drone_model"


@asynccontextmanager
async def _deciding(model_id: int, moderator: AfdModerator, db: AsyncDBSession, redis: AsyncRedisSession) -> AsyncIterator[None]:
    """Holds the model for the moderator while the decision runs, so two moderators never decide on it at once."""
    moderator_id = moderator.id
    lock = await acquire_review_lock(redis, _REVIEW_LOCK_KIND, model_id, moderator_id, REVIEW_LOCK_TTL_SECONDS)
    if not lock.taken:
        holder = await Queries.Moderator.get_by_id(lock.holder_id, db)
        raise APIExceptions.conflict({
            "msg": "Another moderator decides on the drone model",
            "moderator": ReviewHolder.model_validate(holder).model_dump() if holder is not None else None,
            "expires_in": lock.expires_in,
        })

    try:
        yield
    finally:
        await release_review_lock(redis, _REVIEW_LOCK_KIND, model_id, moderator_id)


async def approve(
    model_id: int, correction: ModelCorrection, moderator: AfdModerator, db: AsyncDBSession, redis: AsyncRedisSession,
) -> ModelReview:
    async with _deciding(model_id, moderator, db, redis):
        return await _approve(model_id, correction, db)


async def _approve(model_id: int, correction: ModelCorrection, db: AsyncDBSession) -> ModelReview:
    model = await _unverified_model(model_id, db)

    for field, value in correction.model_dump(exclude_unset=True).items():
        setattr(model, field, value)

    key = model_key(model.manufacturer, model.model_name)
    for listed in await Queries.Model.get_verified(db):
        if model_key(listed.manufacturer, listed.model_name) == key:
            raise APIExceptions.conflict({
                "msg": f"{listed.manufacturer} {listed.model_name} is in the catalog already, replace the model with it",
                "model_id": listed.id,
            })

    model.is_model_verified = True
    await db.commit()

    return await _review(model_id, db)


async def replace(
    model_id: int, replacement: ModelReplacement, moderator: AfdModerator, db: AsyncDBSession, redis: AsyncRedisSession,
) -> ModelReview:
    async with _deciding(model_id, moderator, db, redis):
        return await _replace(model_id, replacement, db)


async def _replace(model_id: int, replacement: ModelReplacement, db: AsyncDBSession) -> ModelReview:
    await _unverified_model(model_id, db)

    if await Queries.Model.get_verified_by_id(replacement.model_id, db) is None:
        raise APIExceptions.not_found("Catalog drone model not found")

    moved = {drone.id for drone in await Queries.Model.get_drones_of([model_id], db)}
    await Queries.Model.replace(model_id, replacement.model_id, db)
    await db.commit()

    return await _review(replacement.model_id, db, moved)


async def delete(model_id: int, db: AsyncDBSession, storage: Storage) -> dict[str, str]:
    model = await Queries.Model.get_by_id(model_id, db)
    if model is None:
        raise APIExceptions.not_found("Drone model not found")
    photo_path = model.photo_path

    if not await Queries.Model.delete_unused(model_id, db):
        raise APIExceptions.conflict("A drone in a drone park or a check-in or mission uses the drone model")

    await db.commit()
    if photo_path is not None:
        await _drop_photo(storage, photo_path)

    return {"message": f"Drone model {model_id} deleted"}


async def _unverified_model(model_id: int, db: AsyncDBSession) -> Model:
    model = await Queries.Model.get_by_id(model_id, db)
    if model is None:
        raise APIExceptions.not_found("Drone model not found")

    if model.is_model_verified:
        raise APIExceptions.conflict("The drone model is in the catalog already")

    return model


async def _review(model_id: int, db: AsyncDBSession, drone_ids: set[int] | None = None) -> ModelReview:
    """The model with the class conflicts of its drones, only of the given ones when passed."""
    model = await Queries.Model.get_by_id(model_id, db)
    drones = [
        drone for drone in await Queries.Model.get_drones_of([model_id], db)
        if drone_ids is None or drone.id in drone_ids
    ]

    return ModelReview(model=model, class_conflicts=[c for drone in drones if (c := _class_conflict(drone))]) # type: ignore[arg-type]


def _class_conflict(drone: Drone) -> ClassConflict | None:
    mass_g = take_off_mass(drone)
    msg = class_mass_conflict(drone.category, mass_g)
    if msg is None:
        return None

    return ClassConflict(drone_id=drone.id, pilot_email=drone.pilot.email, category=drone.category, mass_g=mass_g, msg=msg)
