"""Build the JSON objects described in API.md (user, session_summary, session, shot)."""

from __future__ import annotations

from datetime import datetime
from typing import Any, Dict, List, Optional, Tuple
from urllib.parse import quote

from server.app import entitlements as ent
from server.app.db import iso, utcnow
from server.app.models import (
    LABEL_KIND_CORRECTION,
    LABEL_KIND_MISSED_SHOT,
    STATUS_DONE,
    AnalysisSession,
    User,
)
from server.app.results import compute_insights, compute_stats, final_outcome
from server.app.security import TokenSigner


def user_out(user: User, now: Optional[datetime] = None) -> Dict[str, Any]:
    now = now or utcnow()
    plan, source = ent.resolve_plan(user, now)
    return {
        "id": user.id,
        "email": user.email,
        "display_name": user.display_name,
        "created_at": iso(user.created_at),
        "consent_training": bool(user.consent_training),
        "plan": plan,
        "plan_source": source,
        "trial_ends_at": iso(user.trial_ends_at),
        "entitlements": ent.plan_features(plan),
    }


class MediaUrls:
    """Media URLs for one session, sharing one short-lived scoped token."""

    def __init__(self, base_url: str, signer: TokenSigner, sess: AnalysisSession):
        self.base = base_url.rstrip("/")
        self.sid = sess.id
        user = getattr(sess, "user", None)
        tv = getattr(user, "token_version", 0) if user is not None else 0
        self._token = signer.media_token(sess.user_id, sess.id, tv or 0)

    def url(self, rel: Optional[str]) -> Optional[str]:
        if not rel:
            return None
        return f"{self.base}/api/v1/media/{self.sid}/{quote(rel)}?t={self._token}"


def labels_for(sess: AnalysisSession) -> Tuple[Dict[int, Any], List[Any]]:
    corrections = {}
    reported = []
    for lab in sess.labels:
        if lab.kind == LABEL_KIND_CORRECTION and lab.shot_id is not None:
            corrections[int(lab.shot_id)] = lab
        elif lab.kind == LABEL_KIND_MISSED_SHOT:
            reported.append(lab)
    reported.sort(key=lambda lab: (lab.time_s or 0.0, lab.id or 0))
    return corrections, reported


def session_stats(sess: AnalysisSession) -> Optional[Dict[str, Any]]:
    if sess.status != STATUS_DONE or not sess.results:
        return None
    corrections, reported = labels_for(sess)
    return compute_stats(
        sess.results.get("shots") or [],
        {k: v.label for k, v in corrections.items()},
        [r.label for r in reported],
    )


def shot_out(
    shot: Dict[str, Any],
    correction,
    urls: MediaUrls,
    feats: Dict[str, bool],
) -> Dict[str, Any]:
    corr_label = correction.label if correction is not None else None
    return {
        "shot_id": shot["shot_id"],
        "release_time_s": shot.get("release_time_s"),
        "release_frame": shot.get("release_frame"),
        "outcome": shot.get("outcome") or "uncertain",
        "outcome_confidence": shot.get("outcome_confidence"),
        "reason": shot.get("reason"),
        "correction": corr_label,
        "correction_note": correction.note if correction is not None else None,
        "final_outcome": final_outcome(shot, corr_label),
        "thumbnail_url": urls.url(shot.get("thumb")),
        "clip_url": urls.url(shot.get("clip")) if feats["shot_clips"] else None,
        "form": shot.get("form") if feats["form_metrics"] else None,
    }


def summary_out(sess: AnalysisSession, urls: MediaUrls) -> Dict[str, Any]:
    return {
        "id": sess.id,
        "title": sess.title,
        "created_at": iso(sess.created_at),
        "status": sess.status,
        "progress": round(float(sess.progress or 0.0), 3),
        "error": sess.error,
        "duration_s": sess.duration_s,
        "thumbnail_url": urls.url(sess.thumbnail_key),
        "stats": session_stats(sess),
    }


def session_out(sess: AnalysisSession, user: User, urls: MediaUrls) -> Dict[str, Any]:
    feats = ent.entitlements(user)
    out = summary_out(sess, urls)
    results = sess.results or {}
    corrections, reported = labels_for(sess)
    shots_raw = (results.get("shots") or []) if sess.status == STATUS_DONE else []
    shots = [shot_out(s, corrections.get(int(s["shot_id"])), urls, feats) for s in shots_raw]
    insights: List[Dict[str, Any]] = []
    if sess.status == STATUS_DONE and out["stats"] is not None:
        insights = compute_insights(
            shots_raw,
            {k: v.label for k, v in corrections.items()},
            out["stats"],
            hoop_confirmed=bool(sess.hoop_confirmed),
            results=results,
            include_advanced=feats["advanced_insights"],
        )
    summary = results.get("summary") or {}
    out.update(
        {
            "camera_position": sess.camera_position,
            "orientation": sess.orientation,
            "notes": sess.notes or "",
            "hoop_confirmed": bool(sess.hoop_confirmed),
            "raw_video_retained": bool(sess.raw_retained),
            "insights": insights,
            "shots": shots,
            "annotated_video_url": (
                urls.url(results.get("annotated")) if feats["shot_clips"] else None
            ),
            "locked_features": [k for k, ok in feats.items() if not ok],
            # Additive fields (not in API.md v1, safe to ignore):
            "reported_shots": [
                {
                    "id": r.id,
                    "time_s": r.time_s,
                    "label": r.label,
                    "created_at": iso(r.created_at),
                }
                for r in reported
            ],
            "analysis": (
                {
                    "frames_analyzed": results.get("frames_analyzed"),
                    "frames_total": results.get("frames_total"),
                    "truncated": bool(results.get("truncated")),
                    "processing_s": sess.processing_s,
                    "hoop_calibration_status": results.get("hoop_calibration_status"),
                    "hoop_note": summary.get("hoop_note"),
                    "pose_detection_rate": summary.get("pose_detection_rate"),
                    "videos_h264": results.get("videos_h264"),
                    "evidence_level": "beta_estimate",
                }
                if sess.status == STATUS_DONE
                else None
            ),
        }
    )
    return out
