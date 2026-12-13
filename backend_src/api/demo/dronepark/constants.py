from pathlib import Path


DEMO_MODELS = [
    { "manufacturer": "DJI",    "model_name": "Mini 2 SE",          "category": "open","speed": 16, "mtom": 246,  "max_height": 4000, "max_range": 6000 },
    { "manufacturer": "DJI",    "model_name": "Mini 3",             "category": "open","speed": 16, "mtom": 248,  "max_height": 4000, "max_range": 6000 },
    { "manufacturer": "DJI",    "model_name": "Mini 4 Pro",         "category": "open","speed": 16, "mtom": 249,  "max_height": 4000, "max_range": 10000, "photo": "dji-mini-4-pro.webp" },
    { "manufacturer": "DJI",    "model_name": "Avata 2",            "category": "open","speed": 27, "mtom": 377,  "max_height": 5000, "max_range": 10000 },
    { "manufacturer": "DJI",    "model_name": "Air 3",              "category": "open","speed": 21, "mtom": 720,  "max_height": 6000, "max_range": 10000 },
    { "manufacturer": "DJI",    "model_name": "Mavic 3 Enterprise", "category": "specific","speed": 21, "mtom": 915,  "max_height": 6000, "max_range": 8000 },
    { "manufacturer": "DJI",    "model_name": "Mavic 3 Pro",        "category": "specific","speed": 21, "mtom": 958,  "max_height": 6000, "max_range": 8000 },
    { "manufacturer": "DJI",    "model_name": "Matrice 30T",        "category": "specific","speed": 23, "mtom": 3770, "max_height": 7000, "max_range": 8000 },
    { "manufacturer": "Autel",  "model_name": "EVO Lite+",          "category": "open","speed": 18, "mtom": 835,  "max_height": 7000, "max_range": 8000, "photo": "autel-evo-lite-plus.webp" },
    { "manufacturer": "Autel",  "model_name": "EVO II Pro V3",      "category": "specific","speed": 20, "mtom": 1191, "max_height": 7000, "max_range": 8000 },
]

# Files in photos/ next to this module, any size; the seed converts them like an upload does
PHOTOS_DIR = Path(__file__).parent / "photos"


SERIAL_PREFIX = "DEMO-"
SERIAL_LENGTH = 10
