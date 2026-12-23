"""Video upload intake: stream to disk with a hard size cap, sniff the container,
probe the video with OpenCV.

* The multipart body is parsed as it arrives (``python-multipart``) and the
  ``file`` part is written straight to a randomly named file under
  ``<STORAGE_DIR>/tmp/``. Writing stops (413) as soon as it passes
  ``MAX_UPLOAD_MB``, whatever ``Content-Length`` said.
* The user-supplied file name is kept only as a label (``original_filename``);
  it is never used to build a path.
* Only MP4/MOV (ISO BMFF ``ftyp``) and WebM/Matroska (EBML) are accepted,
  judged by the first bytes, not by the extension or content type.
"""

from __future__ import annotations

import logging
import math
import os
import secrets
import subprocess
import time
import unicodedata
from dataclasses import dataclass, field
from pathlib import Path
from typing import Dict, Optional

from python_multipart import MultipartParser
from python_multipart.multipart import parse_options_header
from starlette.requests import ClientDisconnect, Request

from server.app.deps import ApiError

log = logging.getLogger("allnet.uploads")

MAX_FIELDS = 20
MAX_FIELD_BYTES = 4096
WRITE_CHUNK = 1024 * 1024

# ISO BMFF box types that can open an MP4/MOV file. Modern phones write
# ``ftyp`` first; old QuickTime files can start with these atoms instead.
_BMFF_FIRST_BOXES = {b"ftyp", b"moov", b"mdat", b"wide", b"free", b"skip"}
_EBML = b"\x1a\x45\xdf\xa3"


def unsupported(detail: str = "Upload an MP4, MOV or WebM video.") -> ApiError:
    return ApiError(422, detail, "unsupported_video")


def sniff_container(head: bytes) -> Optional[str]:
    """File extension for the container in ``head`` (first bytes), or None."""
    if len(head) >= 12 and head[4:8] in _BMFF_FIRST_BOXES:
        if head[4:8] == b"ftyp" and head[8:10] == b"qt":
            return ".mov"
        return ".mp4"
    if head[:4] == _EBML:
        return ".webm" if b"webm" in head[:64] else ".mkv"
    return None


def clean_label(text: str, max_len: int) -> str:
    """Printable, single-line text for labels (file names); never a path."""
    text = unicodedata.normalize("NFKC", text or "")
    text = "".join(ch for ch in text if ch.isprintable() and ch not in "/\\")
    return text.strip()[:max_len]


@dataclass
class ReceivedUpload:
    path: Optional[Path] = None
    filename: str = ""
    content_type: str = ""
    size: int = 0
    head: bytes = b""
    fields: Dict[str, str] = field(default_factory=dict)

    def discard(self) -> None:
        if self.path is not None:
            try:
                self.path.unlink(missing_ok=True)
            except OSError:
                pass


class _StreamingForm:
    """``python-multipart`` callbacks that write the file part to ``dest``."""

    def __init__(self, dest: Path, max_bytes: int, too_big: str):
        self.dest = dest
        self.max_bytes = max_bytes
        self.too_big = too_big
        self.result = ReceivedUpload()
        self._fh = None
        self._header_field = b""
        self._header_value = b""
        self._headers: Dict[bytes, bytes] = {}
        self._kind: Optional[str] = None  # "file" | "field" | "skip"
        self._name = ""
        self._buf = bytearray()
        self._error: Optional[Exception] = None

    # header callbacks
    def on_part_begin(self):
        self._headers = {}
        self._kind = None
        self._buf = bytearray()

    def on_header_field(self, data, start, end):
        self._header_field += data[start:end]

    def on_header_value(self, data, start, end):
        self._header_value += data[start:end]

    def on_header_end(self):
        self._headers[self._header_field.strip().lower()] = self._header_value.strip()
        self._header_field = b""
        self._header_value = b""

    def on_headers_finished(self):
        _, opts = parse_options_header(self._headers.get(b"content-disposition", b""))
        name = opts.get(b"name", b"").decode("utf-8", "replace")
        self._name = name
        if b"filename" in opts:
            if name != "file" or self._fh is not None:
                raise ApiError(422, "Attach exactly one video as the 'file' field.", "bad_upload")
            self.result.filename = clean_label(opts[b"filename"].decode("utf-8", "replace"), 255)
            self.result.content_type = self._headers.get(b"content-type", b"").decode("latin-1")[:100]
            self._fh = open(self.dest, "wb")
            self.result.path = self.dest
            self._kind = "file"
        else:
            if len(self.result.fields) >= MAX_FIELDS:
                raise ApiError(422, "Too many form fields.", "bad_upload")
            self._kind = "field"

    def on_part_data(self, data, start, end):
        chunk = data[start:end]
        if self._kind == "file":
            self.result.size += len(chunk)
            if self.result.size > self.max_bytes:
                raise ApiError(413, self.too_big, "upload_too_large")
            if len(self.result.head) < 64:
                self.result.head += chunk[: 64 - len(self.result.head)]
            self._fh.write(chunk)
        elif self._kind == "field":
            self._buf += chunk
            if len(self._buf) > MAX_FIELD_BYTES:
                raise ApiError(422, f"Form field '{self._name[:40]}' is too long.", "field_too_long")

    def on_part_end(self):
        if self._kind == "field":
            self.result.fields[self._name] = self._buf.decode("utf-8", "replace")
        elif self._kind == "file" and self._fh is not None:
            self._fh.close()
        self._kind = None

    def callbacks(self):
        return {
            "on_part_begin": self.on_part_begin,
            "on_part_data": self.on_part_data,
            "on_part_end": self.on_part_end,
            "on_header_field": self.on_header_field,
            "on_header_value": self.on_header_value,
            "on_header_end": self.on_header_end,
            "on_headers_finished": self.on_headers_finished,
        }

    def close(self):
        if self._fh is not None and not self._fh.closed:
            self._fh.close()


async def receive_video_upload(request: Request, tmp_dir: Path, max_bytes: int, max_mb: int) -> ReceivedUpload:
    """Stream the multipart body; return the saved file + form fields.

    Raises ``ApiError`` (413/422) and removes the partial file on any failure.
    """
    ctype, opts = parse_options_header(request.headers.get("content-type", ""))
    boundary = opts.get(b"boundary")
    if ctype != b"multipart/form-data" or not boundary or len(boundary) > 200:
        raise ApiError(422, "Send the video as multipart/form-data with a 'file' field.", "bad_upload")
    tmp_dir.mkdir(parents=True, exist_ok=True)
    dest = tmp_dir / f"up-{secrets.token_hex(16)}.part"
    too_big = f"Video is larger than the {max_mb} MB upload limit."
    form = _StreamingForm(dest, max_bytes, too_big)
    parser = MultipartParser(boundary, form.callbacks())
    try:
        async for chunk in request.stream():
            if chunk:
                parser.write(chunk)
        parser.finalize()
    except ApiError:
        form.close()
        form.result.discard()
        dest.unlink(missing_ok=True)
        raise
    except ClientDisconnect:
        form.close()
        dest.unlink(missing_ok=True)
        raise ApiError(400, "The upload was interrupted.", "upload_interrupted")
    except Exception as exc:  # malformed multipart, disk errors, body guard
        form.close()
        dest.unlink(missing_ok=True)
        if getattr(exc, "status_code", None) == 413:
            raise ApiError(413, too_big, "upload_too_large")
        log.info("rejected malformed upload: %s", exc.__class__.__name__)
        raise ApiError(422, "Could not read the upload. Try again.", "bad_upload")
    form.close()
    result = form.result
    if result.path is None:
        raise ApiError(422, "Attach the video as the 'file' field.", "bad_upload")
    if result.size == 0:
        result.discard()
        raise ApiError(422, "The uploaded file is empty.", "bad_upload")
    return result


# ---------------------------------------------------------------------------
# Probe
# ---------------------------------------------------------------------------


@dataclass
class VideoProbe:
    width: int
    height: int
    fps: Optional[float]
    frame_count: Optional[int]
    duration_s: Optional[float]


def _ffprobe_duration(path: Path, timeout_s: float = 20.0) -> Optional[float]:
    from server.app.media import find_ffprobe

    exe = find_ffprobe()
    if not exe:
        return None
    cmd = [exe, "-v", "error", "-show_entries", "format=duration",
           "-of", "default=noprint_wrappers=1:nokey=1", str(path)]
    try:
        out = subprocess.run(cmd, capture_output=True, timeout=timeout_s, check=True, stdin=subprocess.DEVNULL)
        value = float(out.stdout.decode().strip().splitlines()[0])
        return value if math.isfinite(value) and value > 0 else None
    except (subprocess.SubprocessError, OSError, ValueError, IndexError):
        return None


def probe_video(path: Path) -> VideoProbe:
    """Open the file with OpenCV and read its size, fps, frame count and one frame.

    Raises ``ValueError`` with a readable message when the video cannot be decoded.
    """
    import cv2

    t0 = time.monotonic()
    cap = cv2.VideoCapture(str(path))
    try:
        if not cap.isOpened():
            raise ValueError("this file could not be opened as a video")
        # Same orientation as the preview and the analysis (OpenCV's default varies by version).
        cap.set(cv2.CAP_PROP_ORIENTATION_AUTO, 1)
        ok, frame = cap.read()
        if not ok or frame is None:
            raise ValueError("no video frames could be decoded")
        h, w = frame.shape[:2]
        fps = float(cap.get(cv2.CAP_PROP_FPS) or 0.0)
        count = int(cap.get(cv2.CAP_PROP_FRAME_COUNT) or 0)
    finally:
        cap.release()
    fps_ok = math.isfinite(fps) and 1.0 <= fps <= 1000.0
    duration = (count / fps) if fps_ok and count > 0 else None
    if duration is None:
        duration = _ffprobe_duration(path)
    log.debug("probed upload in %.2fs: %dx%d fps=%s frames=%s", time.monotonic() - t0, w, h, fps, count)
    return VideoProbe(
        width=int(w),
        height=int(h),
        fps=fps if fps_ok else None,
        frame_count=count if count > 0 else None,
        duration_s=round(duration, 2) if duration else None,
    )


def fmt_minutes(seconds: float) -> str:
    minutes = seconds / 60.0
    return f"{minutes:g} minute{'s' if minutes != 1 else ''}"


def remove_quietly(path: Optional[os.PathLike]) -> None:
    if path:
        try:
            Path(path).unlink(missing_ok=True)
        except OSError:
            pass
