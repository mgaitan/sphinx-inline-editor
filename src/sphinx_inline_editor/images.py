"""Store uploaded images alongside a MyST draft when its source is saved."""

import re
from base64 import b64decode
from collections.abc import Generator
from contextlib import contextmanager, suppress
from pathlib import Path

from .sources import EditError

MAX_IMAGE_BYTES = 5_000_000
MAX_UPLOAD_BYTES = 15_000_000
MAX_SOURCE_BYTES = 2_000_000
MAX_BODY_BYTES = MAX_SOURCE_BYTES + 4 * (MAX_UPLOAD_BYTES // 3) + 4096
IMAGE_NAME = re.compile(r"[a-z0-9][a-z0-9-]{0,95}\.(png|jpg|gif|webp)")


def _decode_images(directory: Path, content: str, uploads: dict[str, str]) -> dict[Path, bytes]:
    pending = {}
    total = 0
    for name, encoded in uploads.items():
        match = IMAGE_NAME.fullmatch(name)
        if not match:
            msg = "Invalid image filename."
            raise EditError(msg)
        if f"images/{name}" not in content:
            continue
        data = b64decode(encoded, validate=True)
        total += len(data)
        if len(data) > MAX_IMAGE_BYTES or total > MAX_UPLOAD_BYTES:
            msg = "Use images under 5 MB and up to 15 MB per save."
            raise EditError(msg, 413)
        signatures = {
            "png": data.startswith(b"\x89PNG\r\n\x1a\n"),
            "jpg": data.startswith(b"\xff\xd8\xff"),
            "gif": data.startswith((b"GIF87a", b"GIF89a")),
            "webp": data.startswith(b"RIFF") and data[8:12] == b"WEBP",
        }
        if not signatures[match[1]]:
            msg = "Choose a PNG, JPEG, GIF, or WebP image."
            raise EditError(msg)
        pending[directory / name] = data
    return pending


def _image_exists(path: Path, data: bytes) -> bool:
    if not path.exists() and not path.is_symlink():
        return False
    if not path.is_symlink() and path.is_file() and path.stat().st_size == len(data) and path.read_bytes() == data:
        return True
    msg = "An image with this filename already exists."
    raise EditError(msg, 409)


@contextmanager
def uploaded_images(parent: Path, content: str, uploads: dict[str, str]) -> Generator[None, None, None]:
    """Write referenced images and remove new files if the source save fails."""
    directory = parent / "images"
    pending = _decode_images(directory, content, uploads)
    if not pending:
        yield
        return
    if directory.is_symlink():
        msg = "The images directory must be inside the source tree."
        raise EditError(msg)
    created = []
    made_directory = not directory.exists()
    try:
        directory.mkdir(exist_ok=True)
        for path, data in pending.items():
            if _image_exists(path, data):
                continue
            with path.open("xb") as file:
                created.append(path)
                file.write(data)
        yield
    except Exception:
        for path in created:
            path.unlink(missing_ok=True)
        if made_directory:
            with suppress(OSError):
                directory.rmdir()
        raise
