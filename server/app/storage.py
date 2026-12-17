"""File storage behind a small interface so an S3/R2 adapter can replace local disk.

Keys are ``/``-separated relative paths such as ``sessions/<id>/media/preview.jpg``.
Layout used by the server:

* ``sessions/<sid>/raw/<file>``       raw upload, never served
* ``sessions/<sid>/media/...``        derived media served by ``/media`` (token checked)
* ``sessions/<sid>/artifacts/...``    pipeline CSVs / metrics.json (not served)
* ``training/<sid>/<file>``           raw video kept for retraining (consent_training only)

TODO(storage): add an ``S3Storage`` (S3 / Cloudflare R2 via boto3) implementing
the same methods; ``local_path`` would download to a temp file and ``url`` would
return a presigned GET URL so media can skip the API server.
"""

from __future__ import annotations

import shutil
from pathlib import Path, PurePosixPath
from typing import Optional, Protocol


class StorageError(ValueError):
    pass


def safe_key(key: str) -> str:
    """Reject absolute paths, backslashes, empty and ``..`` segments."""
    if not key or "\\" in key or "\x00" in key or key.startswith("/"):
        raise StorageError(f"invalid storage key: {key!r}")
    parts = PurePosixPath(key).parts
    if any(p in ("..", ".", "") for p in parts) or ":" in parts[0]:
        raise StorageError(f"invalid storage key: {key!r}")
    return "/".join(parts)


class Storage(Protocol):
    def put_file(self, key: str, src: Path) -> None: ...

    def put_bytes(self, key: str, data: bytes) -> None: ...

    def local_path(self, key: str) -> Path: ...

    def exists(self, key: str) -> bool: ...

    def delete(self, key: str) -> None: ...

    def delete_prefix(self, prefix: str) -> None: ...

    def url(self, key: str) -> Optional[str]: ...


class LocalStorage:
    """Files on local disk under ``root`` (mount a volume here in production)."""

    def __init__(self, root: Path):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    def _path(self, key: str) -> Path:
        path = (self.root / safe_key(key)).resolve()
        if path != self.root and self.root not in path.parents:
            raise StorageError(f"storage key escapes root: {key!r}")
        return path

    def put_file(self, key: str, src: Path) -> None:
        dest = self._path(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".part")
        shutil.copyfile(src, tmp)
        tmp.replace(dest)

    def move_file(self, key: str, src: Path) -> None:
        """Like ``put_file`` but moves ``src`` (cheap on the same disk)."""
        dest = self._path(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dest))

    def put_bytes(self, key: str, data: bytes) -> None:
        dest = self._path(key)
        dest.parent.mkdir(parents=True, exist_ok=True)
        tmp = dest.with_name(dest.name + ".part")
        tmp.write_bytes(data)
        tmp.replace(dest)

    def local_path(self, key: str) -> Path:
        return self._path(key)

    def exists(self, key: str) -> bool:
        try:
            return self._path(key).is_file()
        except StorageError:
            return False

    def delete(self, key: str) -> None:
        try:
            self._path(key).unlink(missing_ok=True)
        except StorageError:
            pass

    def delete_prefix(self, prefix: str) -> None:
        path = self._path(prefix.rstrip("/"))
        if path.is_dir():
            shutil.rmtree(path, ignore_errors=True)
        elif path.is_file():
            path.unlink(missing_ok=True)

    def url(self, key: str) -> Optional[str]:
        # Local files are served by the API's /media route.
        return None


def session_prefix(session_id: str) -> str:
    return f"sessions/{session_id}"


def media_key(session_id: str, rel: str) -> str:
    return f"sessions/{session_id}/media/{rel}"


def training_prefix(session_id: str) -> str:
    return f"training/{session_id}"
