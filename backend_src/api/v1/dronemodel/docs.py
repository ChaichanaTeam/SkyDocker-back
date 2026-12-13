from backend_src.api.v1.moderator.docs import MODERATOR_AUTH, MODERATOR_401
from backend_src.api.v1.pilot.schema import DroneModelRead
from .schema import ModelReview, UnverifiedModelRead


ROUTER = {
    "tags": ["drone-models"],
    "responses": {
        401: { "description": "Invalid or expired access token | Dev: forgot Authorization header or invalid" }
    }
}


GET_CATALOG = {
    "summary": "List the drone model catalog",
    "description": "Checked drone models, sorted by manufacturer and model name, so the app can offer "
                    "a manufacturer and then its model. A drone that is not listed is added with its own model.\n\n"
                    "Authorization header REQUIRED!",
    "response_description": "Drone models",
    "response_model": list[DroneModelRead],
}

MODERATOR_CATALOG = {
    "summary": "List the drone model catalog for moderators",
    "description": "The same catalog as GET /drone-models/, for the moderator dashboard: "
                    "to manage models and their photos and to pick a model to replace a typed-in one with.\n\n"
                    + MODERATOR_AUTH,
    "response_description": "Drone models",
    "response_model": list[DroneModelRead],
    "responses": {
        200: { "description": "Catalog models, sorted by manufacturer and model name" },
        401: MODERATOR_401
    }
}

CREATE = {
    "summary": "Add a drone model to the catalog",
    "description": "For a model no pilot typed in yet: every value comes from the official specification "
                    "and the model goes straight into the catalog. A model pilots already typed in is approved instead.\n\n"
                    + MODERATOR_AUTH,
    "response_model": DroneModelRead,
    "responses": {
        201: { "description": "Model added to the catalog" },
        401: MODERATOR_401,
        409: { "description": "The model is in the catalog already (`detail.model_id`), or pilots typed it in "
                              "and it waits for review (`detail.unverified_model_ids`): approve one of them "
                              "and replace the others with it. Names are compared ignoring case, spaces, dashes and underscores" },
        422: { "description": "Missing or invalid values, `unknown` category" }
    }
}

SET_PHOTO = {
    "summary": "Set the photo of a catalog drone model",
    "description": "Adds the photo or replaces the current one. The photo is converted to a 512x512 WebP: "
                    "turned by its EXIF orientation, scaled to fit whole and centred on a transparent square, "
                    "only the first frame of an animation, no EXIF, GPS or ICC metadata. "
                    "It is served directly, without signing, at `photo_url`; a new photo gets a new address, "
                    "so clients and a CDN may cache it forever.\n\n"
                    "One multipart field `photo`: JPEG, PNG or WebP up to 5 MB, at least 256 px on the longer side "
                    "and at most 40 megapixels; the type is detected by content, not by name.\n\n"
                    + MODERATOR_AUTH,
    "response_model": DroneModelRead,
    "openapi_extra": {
        "requestBody": {
            "required": True,
            "content": {
                "multipart/form-data": {
                    "schema": {
                        "type": "object",
                        "required": ["photo"],
                        "properties": {
                            "photo": { "type": "string", "format": "binary", "description": "JPEG, PNG or WebP up to 5 MB" },
                        },
                    }
                }
            },
        }
    },
    "responses": {
        200: { "description": "Photo stored, `photo_url` points to it" },
        401: MODERATOR_401,
        404: { "description": "Drone model not found" },
        409: { "description": "The model is not in the catalog yet, approve it first" },
        413: { "description": "The photo is larger than 5 MB" },
        422: { "description": "No `photo` file, not a JPEG, PNG or WebP, a damaged file (`drone_model.unreadable_photo`), "
                              "smaller than 256 px (`drone_model.photo_too_small`) or over 40 megapixels (`drone_model.photo_too_large`)" }
    }
}

DELETE_PHOTO = {
    "summary": "Remove the photo of a catalog drone model",
    "description": "The model is left without a photo, `photo_url` points to the generic drone photo. "
                    "Succeeds when the model has no photo already.\n\n" + MODERATOR_AUTH,
    "responses": {
        204: { "description": "The model has no photo now" },
        401: MODERATOR_401,
        404: { "description": "Drone model not found" },
        409: { "description": "The model is not in the catalog yet" }
    }
}

LIST_UNVERIFIED = {
    "summary": "List drone models pilots typed in",
    "description": "Models added with `custom_model` that are not in the catalog yet, the oldest first, "
                    "each with the drones that use it and their pilots. "
                    "A model is approved into the catalog or replaced with a catalog model.\n\n" + MODERATOR_AUTH,
    "response_model": list[UnverifiedModelRead],
    "responses": {
        200: { "description": "Models waiting for review" },
        401: MODERATOR_401
    }
}

APPROVE = {
    "summary": "Approve a typed-in drone model into the catalog",
    "description": "Fixes the passed values, e.g. the model name to the catalog spelling, "
                    "and adds the model to the catalog. The drones that use it get the fixed values.\n\n"
                    "A new mass can make the class mark of a drone wrong, such drones are listed in `class_conflicts` "
                    "and stay as they are.\n\n" + MODERATOR_AUTH,
    "response_model": ModelReview,
    "responses": {
        200: { "description": "Model added to the catalog" },
        401: MODERATOR_401,
        404: { "description": "Drone model not found" },
        409: { "description": "Another moderator decides on the model right now (`detail.moderator`), "
                              "the model is in the catalog already, or after the fix it matches a catalog model: "
                              "`detail.model_id` is the model to replace it with" },
        422: { "description": "Invalid values" }
    }
}

REPLACE = {
    "summary": "Replace a typed-in drone model with a catalog model",
    "description": "For a model that is in the catalog already under another spelling: "
                    "every drone that uses the typed-in model gets the catalog model, and the typed-in model is removed.\n\n"
                    "The catalog mass can make the class mark of a moved drone wrong, such drones are listed in "
                    "`class_conflicts` and stay as they are.\n\n" + MODERATOR_AUTH,
    "response_model": ModelReview,
    "responses": {
        200: { "description": "Drones moved to the catalog model" },
        401: MODERATOR_401,
        404: { "description": "Typed-in model or catalog model not found" },
        409: { "description": "Another moderator decides on the model right now (`detail.moderator`), or The model to replace is in the catalog already" },
        422: { "description": "Invalid request" }
    }
}

DELETE = {
    "summary": "Delete a drone model",
    "description": "Removes the model, verified or not, together with its photo and its drones that pilots already deleted, "
                    "when no drone in a drone park and no check-in or mission uses it.\n\n" + MODERATOR_AUTH,
    "responses": {
        200: { "description": "Drone model deleted" },
        401: MODERATOR_401,
        404: { "description": "Drone model not found" },
        409: { "description": "The drone model is still in use" }
    }
}
