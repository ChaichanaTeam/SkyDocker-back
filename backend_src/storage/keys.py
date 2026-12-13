from uuid import uuid4


def verification_key(request_id: int, document_type: str, ext: str) -> str:
    return f"requests/{request_id}/{document_type}/{uuid4().hex}.{ext}"


def organizer_prefix(pilot_id: int) -> str:
    # The trailing slash keeps pilot 1 out of the files of pilot 12
    return f"pilots/{pilot_id}/"


def organizer_key(pilot_id: int, document_type: str, ext: str) -> str:
    return f"{organizer_prefix(pilot_id)}{document_type}/{uuid4().hex}.{ext}"


def geometry_prefix(country_tag: str) -> str:
    return f"geometry/{country_tag}/"


def geometry_key(country_tag: str, state_id: str) -> str:
    return f"{geometry_prefix(country_tag)}{state_id}.json"


def geometry_diff_prefix(country_tag: str) -> str:
    return f"{geometry_prefix(country_tag)}diff/"


def geometry_diff_key(country_tag: str, from_state_id: str, to_state_id: str) -> str:
    return f"{geometry_diff_prefix(country_tag)}{from_state_id}_{to_state_id}.json"


def geometry_manifest_key(country_tag: str) -> str:
    return f"{geometry_prefix(country_tag)}manifest.json"


def activity_prefix(country_tag: str) -> str:
    return f"activity/{country_tag}/"


def activity_key(country_tag: str, state_id: str) -> str:
    return f"{activity_prefix(country_tag)}{state_id}.json"


def activity_manifest_key(country_tag: str) -> str:
    return f"{activity_prefix(country_tag)}manifest.json"

def model_photo_prefix(model_id: int) -> str:
    return f"models/{model_id}/"


def model_photo_key(model_id: int, ext: str) -> str:
    # A new key for every photo, an object is never overwritten and caches forever
    return f"{model_photo_prefix(model_id)}{uuid4().hex}.{ext}"
