import random
from string import ascii_uppercase, digits
from typing import Any

from fastapi.concurrency import run_in_threadpool
from sqlalchemy import select

from backend_src.api.exceptions import APIExceptions
from backend_src.db import AsyncDBSession, Queries
from backend_src.models import Drone, Model
from backend_src.models.enum import DroneCategory
from backend_src.photo import compress_photo
from backend_src.storage import CATALOG_BUCKET, PHOTO_CACHE_CONTROL, Storage, model_photo_key
from .constants import DEMO_MODELS, PHOTOS_DIR, SERIAL_LENGTH, SERIAL_PREFIX


def _model_title(manufacturer: str, model_name: str) -> str:
    return f"{manufacturer} {model_name}"


def _random_serial() -> str:
    return SERIAL_PREFIX + ''.join(random.choices(ascii_uppercase + digits, k=SERIAL_LENGTH))


async def _verified_models(db: AsyncDBSession) -> list[Model]:
    result = await db.execute(select(Model).where(Model.is_model_verified.is_(True)))
    return list(result.scalars().all())


async def _seed_rows(db: AsyncDBSession) -> list[dict[str, Any]]:
    """Adds the demo models that are missing by name, returns the added specs."""
    existing = set(
        (await db.execute(select(Model.manufacturer, Model.model_name))).tuples().all()
    )

    missing = [
        spec for spec in DEMO_MODELS
        if (spec["manufacturer"], spec["model_name"]) not in existing
    ]

    if missing:
        db.add_all(
            Model(**{field: value for field, value in spec.items() if field != "photo"}, is_model_verified=True)
            for spec in missing
        )
        await db.commit()

    return missing


async def _seed_photos(db: AsyncDBSession, storage: Storage) -> list[str]:
    """Gives a photo to every demo catalog model that has a photo file and no photo yet, also to ones seeded before."""
    files = {(spec["manufacturer"], spec["model_name"]): spec["photo"] for spec in DEMO_MODELS if "photo" in spec}
    result = await db.execute(
        select(Model).where(Model.is_model_verified.is_(True), Model.photo_path.is_(None))
    )

    added = []
    for model in result.scalars().all():
        name = files.get((model.manufacturer, model.model_name))
        if name is None:
            continue

        body = await run_in_threadpool(compress_photo, (PHOTOS_DIR / name).read_bytes())
        key = model_photo_key(model.id, "webp")
        await storage.put_object(CATALOG_BUCKET, key, body, "image/webp", cache_control=PHOTO_CACHE_CONTROL)
        model.photo_path = key
        added.append(_model_title(model.manufacturer, model.model_name))

    await db.commit()
    return added


async def seed_models(db: AsyncDBSession, storage: Storage) -> dict[str, Any]:
    missing = await _seed_rows(db)
    photos = await _seed_photos(db, storage)

    return {
        "message": f"Created {len(missing)} of {len(DEMO_MODELS)} drone models, {len(photos)} photos added",
        "added": [_model_title(spec["manufacturer"], spec["model_name"]) for spec in missing],
        "skipped": [
            _model_title(spec["manufacturer"], spec["model_name"])
            for spec in DEMO_MODELS
            if spec not in missing
        ],
        "photos_added": photos,
        "total": len(DEMO_MODELS),
    }


def _map_category_by_mtom(mtom: int) -> DroneCategory:
    if mtom < 250:
        return DroneCategory.C0

    if mtom < 900:
        return DroneCategory.C1
    
    if mtom < 4000:
        return DroneCategory.C2
    
    return DroneCategory.C5


async def create_random_drones(db: AsyncDBSession, email: str, count: int) -> dict[str, Any]:
    pilot = await Queries.Pilot.get_by_email(email, db)
    if pilot is None:
        raise APIExceptions.not_found(f"Pilot {email} not found")
    pilot_id = pilot.id

    models = await _verified_models(db)
    if not models:
        await _seed_rows(db)
        models = await _verified_models(db)

    drones: list[tuple[Drone, Model]] = []
    for _ in range(count):
        model = random.choice(models)
        drone = Drone(pilot_id=pilot_id, category=_map_category_by_mtom(model.mtom), model_id=model.id, serial_number=_random_serial())
        drones.append((drone, model))

    db.add_all(drone for drone, _ in drones)
    await db.flush()

    created = [
        {
            "id": drone.id,
            "serial_number": drone.serial_number,
            "model_id": model.id,
            "model": _model_title(model.manufacturer, model.model_name),
        }
        for drone, model in drones
    ]
    await db.commit()

    return {
        "message": f"Created {len(created)} drone(s) for {email}",
        "created": len(created),
        "pilot_id": pilot_id,
        "drones": created,
    }
