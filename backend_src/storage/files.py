from dataclasses import dataclass

from fastapi import UploadFile

from .constants import MAX_DOCUMENT_SIZE, MAX_PHOTO_SIZE


# Type is detected by content, the file name and Content-Type are client-controlled
_SIGNATURES = (
    (b"%PDF-", "application/pdf", "pdf"),
    (b"\x89PNG\r\n\x1a\n", "image/png", "png"),
    (b"\xff\xd8\xff", "image/jpeg", "jpg"),
)
_SIGNATURE_LENGTH = max(len(signature) for signature, _, _ in _SIGNATURES)


class DocumentTooLarge(ValueError):
    pass


class UnsupportedDocument(ValueError):
    pass


@dataclass(frozen=True)
class DocumentFormat:
    content_type: str
    ext: str


@dataclass(frozen=True)
class Document:
    body: bytes
    content_type: str
    ext: str


def check_document_size(upload: UploadFile) -> None:
    if upload.size is None or upload.size > MAX_DOCUMENT_SIZE:
        raise DocumentTooLarge(f"File is larger than {MAX_DOCUMENT_SIZE // (1024 * 1024)} MB")


async def detect_document_format(upload: UploadFile) -> DocumentFormat:
    head = await upload.read(_SIGNATURE_LENGTH)
    await upload.seek(0)

    for signature, content_type, ext in _SIGNATURES:
        if head.startswith(signature):
            return DocumentFormat(content_type=content_type, ext=ext)

    raise UnsupportedDocument("Only PDF, JPEG and PNG files are accepted")


# WebP is a RIFF container: "RIFF", 4 bytes of size, then "WEBP"
_PHOTO_SIGNATURES = (
    (b"\x89PNG\r\n\x1a\n", "image/png", "png"),
    (b"\xff\xd8\xff", "image/jpeg", "jpg"),
)
_WEBP_HEAD_LENGTH = 12


def check_photo_size(upload: UploadFile) -> None:
    if upload.size is None or upload.size > MAX_PHOTO_SIZE:
        raise DocumentTooLarge(f"Photo is larger than {MAX_PHOTO_SIZE // (1024 * 1024)} MB")


async def detect_photo_format(upload: UploadFile) -> DocumentFormat:
    head = await upload.read(_WEBP_HEAD_LENGTH)
    await upload.seek(0)

    if head[:4] == b"RIFF" and head[8:12] == b"WEBP":
        return DocumentFormat(content_type="image/webp", ext="webp")
    for signature, content_type, ext in _PHOTO_SIGNATURES:
        if head.startswith(signature):
            return DocumentFormat(content_type=content_type, ext=ext)

    raise UnsupportedDocument("Only JPEG, PNG and WebP photos are accepted")
