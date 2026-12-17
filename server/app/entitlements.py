"""Plans and feature entitlements (freemium-ready; no billing in the beta).

Plan resolution (API.md): ``pro`` if ``user.plan_override == "pro"`` or
``BETA_ALL_PRO`` or ``trial_ends_at > now``; otherwise ``free``. A future billing
webhook only sets ``plan_override`` / ``trial_ends_at``.
"""

from __future__ import annotations

from datetime import datetime
from typing import Dict, List, Optional, Tuple

from server.app.db import as_utc, utcnow

PLAN_FREE = "free"
PLAN_PRO = "pro"

# feature key -> (free, pro)
FEATURES: Dict[str, Tuple[bool, bool]] = {
    "upload_analysis": (True, True),
    "session_history": (True, True),
    "basic_insights": (True, True),
    "shot_review": (True, True),
    "form_metrics": (False, True),
    "trends": (False, True),
    "shot_clips": (False, True),
    "advanced_insights": (False, True),
}

FEATURE_NAMES: Dict[str, str] = {
    "upload_analysis": "Upload and analyze sessions",
    "session_history": "Unlimited session history",
    "basic_insights": "Attempts, makes, misses, uncertain and make %",
    "shot_review": "Review and correct each shot",
    "form_metrics": "Per-shot form metrics (elbow, knee, release)",
    "trends": "Multi-session trends",
    "shot_clips": "Per-shot clips and annotated video",
    "advanced_insights": "Advanced insights",
}

# Set at app start from settings; tests may change it.
_beta_all_pro = True


def configure(beta_all_pro: bool) -> None:
    global _beta_all_pro
    _beta_all_pro = bool(beta_all_pro)


def resolve_plan(user, now: Optional[datetime] = None) -> Tuple[str, str]:
    """Return ``(plan, plan_source)``; source is ``override|beta|trial|free``."""
    now = as_utc(now) or utcnow()
    if getattr(user, "plan_override", None) == PLAN_PRO:
        return PLAN_PRO, "override"
    if _beta_all_pro:
        return PLAN_PRO, "beta"
    trial_end = as_utc(getattr(user, "trial_ends_at", None))
    if trial_end is not None and trial_end > now:
        return PLAN_PRO, "trial"
    return PLAN_FREE, "free"


def plan_features(plan: str) -> Dict[str, bool]:
    idx = 1 if plan == PLAN_PRO else 0
    return {key: flags[idx] for key, flags in FEATURES.items()}


def entitlements(user, now: Optional[datetime] = None) -> Dict[str, bool]:
    return plan_features(resolve_plan(user, now)[0])


def has_feature(user, key: str, now: Optional[datetime] = None) -> bool:
    if key not in FEATURES:
        raise KeyError(f"unknown feature {key!r}")
    return entitlements(user, now)[key]


def locked_features(user, now: Optional[datetime] = None) -> List[str]:
    return [k for k, ok in entitlements(user, now).items() if not ok]


def plans_catalog() -> Dict[str, object]:
    def features(plan: str):
        return [k for k, ok in plan_features(plan).items() if ok]

    return {
        "plans": [
            {"id": PLAN_FREE, "name": "Free", "features": features(PLAN_FREE)},
            {"id": PLAN_PRO, "name": "Pro", "features": features(PLAN_PRO)},
        ],
        "beta_all_pro": _beta_all_pro,
        "feature_names": dict(FEATURE_NAMES),
    }
