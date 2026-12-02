import gettext
from functools import cache
from pathlib import Path


DEFAULT_LOCALE = "en"
# a new language needs its compiled catalog in locales/<lang>/LC_MESSAGES/messages.mo
SUPPORTED_LOCALES = ("en",)

LOCALES_DIR = Path(__file__).parent / "locales"
DOMAIN = "messages"


def resolve_locale(accept_language: str | None) -> str:
    """Best supported locale for an Accept-Language header, English when none fits."""
    if not accept_language:
        return DEFAULT_LOCALE

    ranked: list[tuple[float, int, str]] = []
    for index, part in enumerate(accept_language.split(",")):
        tag, _, params = part.partition(";")
        tag = tag.strip().replace("_", "-").lower()
        if not tag or tag == "*":
            continue

        quality = 1.0
        params = params.strip()
        if params.startswith("q="):
            try:
                quality = float(params[2:])
            except ValueError:
                continue
        if quality <= 0:
            continue

        # higher quality first, equal quality keeps the header order
        ranked.append((-quality, index, tag))

    supported = {locale.lower(): locale for locale in SUPPORTED_LOCALES}
    for _, _, tag in sorted(ranked):
        if tag in supported:
            return supported[tag]

        base = tag.split("-")[0]
        if base in supported:
            return supported[base]

    return DEFAULT_LOCALE


@cache
def translations(locale: str) -> gettext.NullTranslations:
    # English is the source language, without a catalog the strings stay as written
    return gettext.translation(DOMAIN, LOCALES_DIR, languages=[locale.replace("-", "_")], fallback=True)
