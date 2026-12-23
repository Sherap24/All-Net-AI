"""Job queue persisted in the ``sessions`` table, and the worker that drains it.

Jobs are implied by status: ``uploaded`` -> build the setup preview,
``queued`` -> run the analysis. A worker claims a session with a conditional
UPDATE (works on SQLite and Postgres), heartbeats while it runs, and a claim
whose heartbeat is older than ``JOB_STALE_S`` is released for another worker.

With ``WORKER_INLINE=true`` the API process runs one background thread;
``python -m server.worker`` runs the same loop as a separate process.
"""

from __future__ import annotations

import logging
import os
import shutil
import socket
import tempfile
import threading
import time
import traceback
import uuid
from datetime import timedelta
from pathlib import Path
from typing import Callable, Optional, Tuple

from sqlalchemy import and_, func, or_, select, update
from sqlalchemy.orm import sessionmaker
from sqlalchemy.orm.exc import StaleDataError

from server.app import pipeline_adapter
from server.app.config import Settings
from server.app.entitlements import quotas_for
from server.app.quotas import frame_cap
from server.app.db import utcnow
from server.app.media import to_browser_mp4, write_thumbnail
from server.app.models import (
    STATUS_DONE,
    STATUS_FAILED,
    STATUS_PREVIEW_READY,
    STATUS_PROCESSING,
    STATUS_QUEUED,
    STATUS_UPLOADED,
    AnalysisSession,
    User,
)
from server.app.results import parse_artifacts
from server.app.storage import LocalStorage, media_key, session_prefix, training_prefix

log = logging.getLogger("allnet.worker")

JOB_PREVIEW = "preview"
JOB_ANALYSIS = "analysis"

# Progress bands for the analysis job (pipeline reports 0..0.85, then 1.0).
_PIPE_START, _PIPE_END = 0.03, 0.85


class SessionGone(Exception):
    """The session was deleted while its job was running."""


class JobTimeout(Exception):
    """The job ran past ``JOB_TIMEOUT_MIN``."""


SWEEP_EVERY_S = 600
TMP_MAX_AGE_S = 3600
ORPHAN_MIN_AGE_S = 3600  # an upload stores its file just before its row is committed
EXPIRED_UPLOAD_ERROR = (
    "This upload expired because it was not analyzed within {hours:g} hours. Upload it again."
)
TOO_MANY_ATTEMPTS_ERROR = (
    "The server restarted while working on this video {n} times, so it was stopped. "
    "Try a shorter clip or a lower resolution."
)


class Worker:
    def __init__(self, settings: Settings, session_factory: sessionmaker, storage: LocalStorage):
        self.settings = settings
        self.Session = session_factory
        self.storage = storage
        self.worker_id = f"{socket.gethostname()}-{os.getpid()}-{uuid.uuid4().hex[:6]}"
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: Optional[threading.Thread] = None

    # -- queue ------------------------------------------------------------

    def notify(self) -> None:
        self._wake.set()

    def is_alive(self) -> bool:
        return bool(self._thread and self._thread.is_alive())

    def release_stale_claims(self, all_claims: bool = False) -> int:
        """Re-queue jobs whose worker stopped heartbeating.

        ``all_claims=True`` (inline worker at start-up: this process is the only
        worker, so every claim left in the DB belongs to a process that died)
        releases them all at once instead of waiting ``JOB_STALE_S``.
        """
        cutoff = utcnow() - timedelta(seconds=self.settings.job_stale_s)
        stale = AnalysisSession.job_claimed_at.is_not(None)
        if not all_claims:
            stale = and_(
                stale,
                or_(
                    AnalysisSession.job_heartbeat_at.is_(None),
                    AnalysisSession.job_heartbeat_at < cutoff,
                ),
            )
        with self.Session() as db:
            n1 = db.execute(
                update(AnalysisSession)
                .where(stale, AnalysisSession.status == STATUS_PROCESSING)
                .values(status=STATUS_QUEUED, job_claimed_at=None, job_worker=None, progress=0.0)
            ).rowcount
            n2 = db.execute(
                update(AnalysisSession)
                .where(stale, AnalysisSession.status.in_([STATUS_UPLOADED, STATUS_QUEUED]))
                .values(job_claimed_at=None, job_worker=None)
            ).rowcount
            db.commit()
        if n1 or n2:
            log.warning("released %d stale job claim(s)", n1 + n2)
        return n1 + n2

    def claim_next(self) -> Optional[Tuple[str, str]]:
        with self.Session() as db:
            candidates = db.execute(
                select(AnalysisSession.id, AnalysisSession.status)
                .where(
                    AnalysisSession.status.in_([STATUS_UPLOADED, STATUS_QUEUED]),
                    AnalysisSession.job_claimed_at.is_(None),
                )
                .order_by(AnalysisSession.created_at)
                .limit(10)
            ).all()
            for sid, status in candidates:
                now = utcnow()
                values = dict(
                    job_claimed_at=now,
                    job_heartbeat_at=now,
                    job_started_at=now,
                    job_worker=self.worker_id,
                    job_attempts=func.coalesce(AnalysisSession.job_attempts, 0) + 1,
                )
                if status == STATUS_QUEUED:
                    values.update(status=STATUS_PROCESSING, progress=0.01)
                won = db.execute(
                    update(AnalysisSession)
                    .where(
                        AnalysisSession.id == sid,
                        AnalysisSession.status == status,
                        AnalysisSession.job_claimed_at.is_(None),
                    )
                    .values(**values)
                ).rowcount
                db.commit()
                if won == 1:
                    kind = JOB_PREVIEW if status == STATUS_UPLOADED else JOB_ANALYSIS
                    attempts = db.scalar(
                        select(AnalysisSession.job_attempts).where(AnalysisSession.id == sid)
                    ) or 0
                    if attempts > max(1, self.settings.max_job_attempts):
                        # It already crashed or stalled the worker this many times.
                        log.warning("giving up on %s job for %s after %d attempts", kind, sid, attempts - 1)
                        self._fail(sid, kind, RuntimeError(
                            TOO_MANY_ATTEMPTS_ERROR.format(n=attempts - 1)), raw=True)
                        continue
                    return sid, kind
        return None

    def run_once(self) -> bool:
        """Claim and run at most one job. Returns True if a job ran."""
        claimed = self.claim_next()
        if not claimed:
            return False
        sid, kind = claimed
        started = time.monotonic()
        beat_stop = threading.Event()
        beat = threading.Thread(target=self._heartbeat, args=(sid, beat_stop), daemon=True,
                                name="allnet-heartbeat")
        beat.start()
        try:
            if kind == JOB_PREVIEW:
                self._run_preview(sid)
            else:
                self._run_analysis(sid)
            log.info("%s job for %s finished in %.1fs", kind, sid, time.monotonic() - started)
        except (SessionGone, StaleDataError):
            self._session_gone(sid, kind)
        except JobTimeout as exc:
            log.warning("%s job for %s timed out after %.0fs", kind, sid, time.monotonic() - started)
            self._fail(sid, kind, exc, raw=True)
        except Exception as exc:  # noqa: BLE001 - every failure becomes a readable status
            log.error("%s job for %s failed:\n%s", kind, sid, traceback.format_exc())
            self._fail(sid, kind, exc)
        finally:
            beat_stop.set()
        return True

    def _heartbeat(self, sid: str, stop: threading.Event, every_s: float = 60.0) -> None:
        """Keep the claim fresh during long steps that report no progress
        (annotated-video render, ffmpeg), so it is not released as stale."""
        while not stop.wait(every_s):
            try:
                with self.Session() as db:
                    db.execute(
                        update(AnalysisSession)
                        .where(AnalysisSession.id == sid, AnalysisSession.job_worker == self.worker_id)
                        .values(job_heartbeat_at=utcnow())
                    )
                    db.commit()
            except Exception:  # noqa: BLE001
                log.debug("heartbeat for %s failed", sid, exc_info=True)

    def run_pending(self, max_jobs: int = 100) -> int:
        """Drain the queue synchronously (tests, CLI)."""
        n = 0
        while n < max_jobs and self.run_once():
            n += 1
        return n

    # -- loop / thread -----------------------------------------------------

    def loop(self) -> None:
        log.info("worker %s started", self.worker_id)
        last_stale_check = 0.0
        last_sweep = 0.0
        while not self._stop.is_set():
            try:
                if time.monotonic() - last_stale_check > 60:
                    self.release_stale_claims()
                    self.fail_overdue_jobs()
                    last_stale_check = time.monotonic()
                if time.monotonic() - last_sweep > SWEEP_EVERY_S:
                    last_sweep = time.monotonic()
                    self.sweep()
                ran = self.run_once()
            except Exception:  # noqa: BLE001 - keep the loop alive (DB hiccups)
                log.exception("worker loop error")
                ran = False
            if not ran:
                self._wake.wait(self.settings.worker_poll_s)
                self._wake.clear()
        log.info("worker %s stopped", self.worker_id)

    def start_thread(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self.loop, name="allnet-worker", daemon=True)
        self._thread.start()

    def stop(self, timeout: float = 5.0) -> None:
        self._stop.set()
        self._wake.set()
        if self._thread:
            self._thread.join(timeout)

    # -- helpers -----------------------------------------------------------

    def _load(self, db, sid: str) -> AnalysisSession:
        sess = db.get(AnalysisSession, sid)
        if sess is None:
            raise SessionGone(sid)
        return sess

    def _progress_writer(self, sid: str) -> Callable[[float], None]:
        state = {"last_p": -1.0, "last_t": 0.0}

        def write(p: float) -> None:
            p = max(0.0, min(0.99, float(p)))
            now = time.monotonic()
            if p - state["last_p"] < 0.02 and now - state["last_t"] < 2.0:
                return
            state["last_p"], state["last_t"] = p, now
            with self.Session() as db:
                db.execute(
                    update(AnalysisSession)
                    .where(AnalysisSession.id == sid)
                    .values(progress=round(p, 3), job_heartbeat_at=utcnow())
                )
                db.commit()

        return write

    def _session_gone(self, sid: str, kind: str) -> None:
        """Remove what the job wrote after the session or account was deleted."""
        log.info("session %s was deleted during its %s job", sid, kind)
        self.storage.delete_prefix(session_prefix(sid))
        self.storage.delete_prefix(training_prefix(sid))

    def _drop_failed_raw(self, db, sess: AnalysisSession) -> None:
        """Delete a failed session's raw video now, unless the user opted in to training.

        A failed preview can never be analyzed, and the app offers no re-run of
        a failed analysis (it asks for a new video), so nothing would use the
        file. With the opt-in it stays for a re-run until ``sweep`` removes it.
        """
        user = db.get(User, sess.user_id)
        if sess.raw_key and not (user and user.consent_training):
            self.storage.delete_prefix(f"{session_prefix(sess.id)}/raw")
            sess.raw_key = None

    def _fail(self, sid: str, kind: str, exc: Exception, raw: bool = False) -> None:
        """Mark the session failed. ``raw=True`` uses the message as is (no prefix)."""
        msg = str(exc).strip() or exc.__class__.__name__
        prefix = (
            "Could not build the setup preview: " if kind == JOB_PREVIEW else "Analysis failed: "
        )
        with self.Session() as db:
            sess = db.get(AnalysisSession, sid)
            if sess is None:
                self._session_gone(sid, kind)
                return
            sess.status = STATUS_FAILED
            sess.error = (msg if raw else prefix + msg)[:1000]
            sess.job_claimed_at = None
            sess.job_worker = None
            self._drop_failed_raw(db, sess)
            try:
                db.commit()
            except StaleDataError:  # deleted between the read and the write
                self._session_gone(sid, kind)

    # -- housekeeping --------------------------------------------------------

    def fail_overdue_jobs(self) -> int:
        """Fail jobs (from any worker) running far past the timeout.

        The worker's own jobs stop themselves at ``JOB_TIMEOUT_MIN``; this
        catches a worker that hung inside native code but still heartbeats.
        """
        grace = 300
        cutoff = utcnow() - timedelta(seconds=self.settings.job_timeout_s + grace)
        with self.Session() as db:
            rows = db.scalars(
                select(AnalysisSession).where(
                    AnalysisSession.status == STATUS_PROCESSING,
                    AnalysisSession.job_started_at.is_not(None),
                    AnalysisSession.job_started_at < cutoff,
                )
            ).all()
            for sess in rows:
                sess.status = STATUS_FAILED
                sess.error = self._timeout_message()
                sess.job_claimed_at = None
                sess.job_worker = None
                self._drop_failed_raw(db, sess)
            db.commit()
        if rows:
            log.warning("failed %d overdue job(s)", len(rows))
        return len(rows)

    def _timeout_message(self) -> str:
        minutes = self.settings.job_timeout_s / 60.0
        return (
            f"Analysis took longer than the {minutes:g}-minute limit and was stopped. "
            "Try a shorter clip or a lower resolution."
        )

    def sweep(self) -> dict:
        """Delete raw videos nobody will analyze, and stale temp files.

        * ``uploaded`` / ``preview_ready`` sessions older than
          ``ABANDONED_UPLOAD_HOURS`` (and not claimed): raw video deleted,
          session marked failed with an "expired" message.
        * ``failed`` sessions older than that: raw video deleted (a re-run then
          asks for a new upload). Training copies (consent) are kept.
        * ``<STORAGE_DIR>/tmp`` files older than an hour (interrupted uploads) and folders of killed jobs.
        * Originals kept for training whose owner has since withdrawn consent.
        * ``sessions/<id>`` and ``training/<id>`` folders whose session no longer exists.
        """
        hours = self.settings.abandoned_upload_h
        cutoff = utcnow() - timedelta(hours=hours)
        expired = cleaned = 0
        with self.Session() as db:
            rows = db.scalars(
                select(AnalysisSession).where(
                    AnalysisSession.created_at < cutoff,
                    or_(
                        and_(
                            AnalysisSession.status.in_([STATUS_UPLOADED, STATUS_PREVIEW_READY]),
                            AnalysisSession.job_claimed_at.is_(None),
                        ),
                        and_(
                            AnalysisSession.status == STATUS_FAILED,
                            AnalysisSession.raw_key.is_not(None),
                            AnalysisSession.raw_key.like("sessions/%"),
                        ),
                    ),
                )
            ).all()
            for sess in rows:
                self.storage.delete_prefix(f"{session_prefix(sess.id)}/raw")
                if sess.raw_key and sess.raw_key.startswith("sessions/"):
                    sess.raw_key = None
                if sess.status != STATUS_FAILED:
                    sess.status = STATUS_FAILED
                    sess.error = EXPIRED_UPLOAD_ERROR.format(hours=hours)
                    expired += 1
                else:
                    cleaned += 1
            db.commit()
        tmp_removed = 0
        tmp_dir = self.storage.root / "tmp"
        if tmp_dir.is_dir():
            now = time.time()
            for entry in tmp_dir.iterdir():
                try:
                    if entry.is_file() and now - entry.stat().st_mtime > TMP_MAX_AGE_S:
                        entry.unlink()
                        tmp_removed += 1
                except OSError:
                    continue
        tmp_removed += self.remove_dead_jobs()
        self._drop_unconsented()
        orphans = self._remove_orphans()
        if expired or cleaned or tmp_removed or orphans:
            log.info("sweep: %d expired upload(s), %d failed raw video(s), %d temp file(s), "
                     "%d orphaned folder(s) removed", expired, cleaned, tmp_removed, orphans)
        return {"expired": expired, "failed_raw_deleted": cleaned, "tmp_removed": tmp_removed,
                "orphans_removed": orphans}

    def remove_dead_jobs(self, all_jobs: bool = False) -> int:
        """Delete scratch folders of jobs that were killed before they could clean up."""
        max_age = max(TMP_MAX_AGE_S, 2 * self.settings.job_timeout_s)
        removed = 0
        for entry in list(self._jobs_dir().iterdir()):
            try:
                if all_jobs or time.time() - entry.stat().st_mtime > max_age:
                    shutil.rmtree(entry)
                    removed += 1
            except OSError:
                continue
        return removed

    def _drop_unconsented(self) -> None:
        """Delete kept originals whose owner withdrew consent just as their job finished."""
        with self.Session() as db:
            rows = db.scalars(
                select(AnalysisSession)
                .join(User, User.id == AnalysisSession.user_id)
                .where(AnalysisSession.raw_retained.is_(True), User.consent_training.is_(False))
            ).all()
            for sess in rows:
                self.storage.delete_prefix(training_prefix(sess.id))
                sess.raw_key = None
                sess.raw_retained = False
            db.commit()

    def _remove_orphans(self) -> int:
        """Delete session folders that have no row in the database."""
        found = []
        now = time.time()
        for top in ("sessions", "training"):
            root = self.storage.root / top
            for entry in root.iterdir() if root.is_dir() else ():
                try:
                    uuid.UUID(entry.name)  # only folders this server made
                    if entry.is_dir() and now - entry.stat().st_mtime > ORPHAN_MIN_AGE_S:
                        found.append((f"{top}/{entry.name}", entry.name))
                except (ValueError, OSError):
                    continue
        if not found:
            return 0
        # Read the rows after listing the folders: anything created since is not in ``found``.
        with self.Session() as db:
            if db.scalar(select(User.id).limit(1)) is None:
                # More likely a wrong DATABASE_URL than an empty server: do not wipe the storage.
                log.warning("sweep: %d session folder(s) but no users in the database; left alone", len(found))
                return 0
            live = set(db.scalars(select(AnalysisSession.id)))
        orphans = [key for key, sid in found if sid not in live]
        for key in orphans:
            self.storage.delete_prefix(key)
        return len(orphans)

    # -- jobs --------------------------------------------------------------

    def _jobs_dir(self) -> Path:
        """Scratch space of running jobs. It holds copies of footage, so it lives where ``sweep`` can see it."""
        path = self.storage.root / "tmp" / "jobs"
        path.mkdir(parents=True, exist_ok=True)
        return path

    def _run_preview(self, sid: str) -> None:
        with self.Session() as db:
            sess = self._load(db, sid)
            raw_key = sess.raw_key
        if not raw_key or not self.storage.exists(raw_key):
            raise ValueError("the uploaded video is missing")
        with tempfile.TemporaryDirectory(prefix="preview-", dir=self._jobs_dir()) as tmp:
            frame_path = Path(tmp) / pipeline_adapter.PREVIEW_FRAME_NAME
            info = pipeline_adapter.run_preview(self.storage.local_path(raw_key), frame_path)
            self.storage.put_file(media_key(sid, "preview.jpg"), frame_path)
            thumb = Path(tmp) / "thumb.jpg"
            import cv2

            img = cv2.imread(str(frame_path))
            if img is not None:
                write_thumbnail(img, thumb)
                self.storage.put_file(media_key(sid, "thumb.jpg"), thumb)
        with self.Session() as db:
            sess = self._load(db, sid)
            sess.video_sha256 = info.get("video_sha256")
            sess.frame_w = info["frame_w"]
            sess.frame_h = info["frame_h"]
            sess.fps = info.get("fps")
            sess.frame_count = info.get("frame_count")
            sess.duration_s = info.get("duration_s")
            sess.proposed_hoop = info.get("proposed_hoop")
            sess.starting_box = info.get("starting_box")
            sess.proposal_reason = info.get("proposal_reason")
            sess.preview_key = "preview.jpg"
            sess.thumbnail_key = "thumb.jpg" if self.storage.exists(media_key(sid, "thumb.jpg")) else None
            if not sess.orientation and sess.frame_w and sess.frame_h:
                sess.orientation = "portrait" if sess.frame_h > sess.frame_w else "landscape"
            sess.status = STATUS_PREVIEW_READY
            sess.progress = 0.0
            sess.error = None
            sess.job_claimed_at = None
            sess.job_worker = None
            db.commit()

    def _run_analysis(self, sid: str) -> None:
        started = time.monotonic()
        deadline = started + self.settings.job_timeout_s
        with self.Session() as db:
            sess = self._load(db, sid)
            raw_key = sess.raw_key
            hoop = sess.hoop if sess.hoop_confirmed else None
            proposed, pw, ph = sess.proposed_hoop, sess.frame_w, sess.frame_h
            fps_hint, frame_count_hint = sess.fps, sess.frame_count
            user = db.get(User, sess.user_id)
            max_video_s = quotas_for(user, self.settings).max_video_s if user else 0
        if not raw_key or not self.storage.exists(raw_key):
            raise ValueError("the uploaded video is no longer stored; upload it again")
        max_frames = frame_cap(self.settings, max_video_s, fps_hint)

        def check_deadline() -> None:
            if time.monotonic() > deadline:
                raise JobTimeout(self._timeout_message())

        progress = self._progress_writer(sid)
        progress(_PIPE_START)

        def pipe_progress(p: float) -> None:
            # Raising here stops process_video (it calls back every few frames).
            check_deadline()
            # process_video reports 0..0.85 while reading frames, then 1.0.
            frac = min(1.0, max(0.0, p / 0.85))
            progress(_PIPE_START + frac * (_PIPE_END - _PIPE_START))

        work = Path(tempfile.mkdtemp(prefix="analysis-", dir=self._jobs_dir()))
        try:
            out = pipeline_adapter.run_analysis(
                self.storage.local_path(raw_key),
                work,
                hoop=hoop,
                proposed_hoop=proposed,
                preview_frame_w=pw,
                preview_frame_h=ph,
                max_frames=max_frames,
                yolo_model_path=self.settings.yolo_model_path,
                progress_cb=pipe_progress,
            )
            progress(0.87)
            check_deadline()
            self._load_check(sid)
            artifact_dir = Path(out["artifact_dir"])
            fps = out.get("fps") or fps_hint
            results = self._publish(sid, artifact_dir, out, progress, deadline)
            check_deadline()
            frames_done = out.get("frames_done") or 0
            total = out.get("frame_count") or frame_count_hint
            truncated = bool(total and frames_done and frames_done < total)
            results.update(
                {
                    "fps": fps,
                    "frames_analyzed": frames_done,
                    "frames_total": total,
                    "truncated": truncated,
                    "analyzed_s": round(frames_done / fps, 1) if fps and frames_done else None,
                    "hoop_calibration_status": out.get("hoop_calibration_status"),
                    "outcomes_enabled": out.get("outcomes_enabled"),
                }
            )
        finally:
            shutil.rmtree(work, ignore_errors=True)

        with self.Session() as db:
            sess = self._load(db, sid)
            if sess.status != STATUS_PROCESSING or (sess.job_worker and sess.job_worker != self.worker_id):
                # Failed by the overdue-job watchdog (or re-queued) meanwhile: keep that state.
                log.warning("analysis of %s finished but the session moved on (%s)", sid, sess.status)
                return
            user = db.get(User, sess.user_id)
            retained = self._apply_retention(sess, keep=bool(user and user.consent_training))
            sess.results = results
            sess.raw_retained = retained
            sess.status = STATUS_DONE
            sess.progress = 1.0
            sess.error = None
            sess.processing_s = round(time.monotonic() - started, 1)
            if results.get("session_thumb"):
                sess.thumbnail_key = results["session_thumb"]
            sess.job_claimed_at = None
            sess.job_worker = None
            db.commit()

    def _load_check(self, sid: str) -> None:
        with self.Session() as db:
            self._load(db, sid)

    def _publish(self, sid: str, artifact_dir: Path, out: dict, progress,
                 deadline: Optional[float] = None) -> dict:
        """Copy served media + artifacts into storage; return the results JSON."""
        for name in (
            "metrics.json",
            "shot_attempts.csv",
            "shot_outcomes.csv",
            "shot_form_metrics.csv",
            "shot_review.csv",
            "summary_report.txt",
            "movement_path.png",
        ):
            src = artifact_dir / name
            if src.exists():
                self.storage.put_file(f"{session_prefix(sid)}/artifacts/{name}", src)

        thumbs = {}
        for shot_id, path in (out.get("thumbs") or {}).items():
            if Path(path).exists():
                rel = f"thumbs/shot_{int(shot_id):03d}.jpg"
                self.storage.put_file(media_key(sid, rel), Path(path))
                thumbs[int(shot_id)] = rel

        clips = {}
        all_h264 = True
        clip_files = sorted((artifact_dir / "shots").glob("shot_*.mp4"))
        steps = len(clip_files) + 1
        for i, src in enumerate(clip_files):
            try:
                shot_id = int(src.stem.split("_")[1])
            except (IndexError, ValueError):
                continue
            dest = artifact_dir / "h264" / src.name
            all_h264 &= to_browser_mp4(src, dest, timeout_s=self._remaining(deadline))
            rel = f"clips/shot_{shot_id:03d}.mp4"
            self.storage.put_file(media_key(sid, rel), dest)
            clips[shot_id] = rel
            progress(0.87 + 0.1 * (i + 1) / steps)

        annotated = None
        src = artifact_dir / "annotated_video.mp4"
        if src.exists() and src.stat().st_size > 0:
            dest = artifact_dir / "h264" / "annotated.mp4"
            all_h264 &= to_browser_mp4(src, dest, timeout_s=self._remaining(deadline))
            self.storage.put_file(media_key(sid, "annotated.mp4"), dest)
            annotated = "annotated.mp4"
        progress(0.98)

        parsed = parse_artifacts(artifact_dir, out.get("fps"), thumbs=thumbs.keys(), clips=clips.keys())
        session_thumb = None
        if parsed["shots"] and parsed["shots"][0].get("thumb"):
            session_thumb = parsed["shots"][0]["thumb"]
        return {
            "shots": parsed["shots"],
            "summary": parsed["summary"],
            "annotated": annotated,
            "videos_h264": all_h264,
            "session_thumb": session_thumb,
        }

    @staticmethod
    def _remaining(deadline: Optional[float], cap: float = 900.0) -> float:
        if deadline is None:
            return cap
        left = deadline - time.monotonic()
        if left <= 0:
            raise JobTimeout("Analysis took too long and was stopped. Try a shorter clip.")
        return min(cap, left)

    def _apply_retention(self, sess: AnalysisSession, keep: bool) -> bool:
        """Delete the raw upload, or move it to ``training/`` when the user consented."""
        raw_key = sess.raw_key
        if not raw_key:
            return False
        if keep and self.storage.exists(raw_key):
            name = raw_key.rsplit("/", 1)[-1]
            dest = f"{training_prefix(sess.id)}/{name}"
            self.storage.move_file(dest, self.storage.local_path(raw_key))
            sess.raw_key = dest
            return True
        self.storage.delete(raw_key)
        self.storage.delete_prefix(f"{session_prefix(sess.id)}/raw")
        sess.raw_key = None
        return False
