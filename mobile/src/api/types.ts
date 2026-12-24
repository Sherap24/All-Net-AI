// Types mirroring server/API.md (v1).

export type PlanId = 'free' | 'pro';
export type PlanSource = 'beta' | 'trial' | 'override' | 'free';

export type FeatureKey =
  | 'upload_analysis'
  | 'session_history'
  | 'basic_insights'
  | 'shot_review'
  | 'form_metrics'
  | 'trends'
  | 'shot_clips'
  | 'advanced_insights';

export interface User {
  id: string;
  email: string;
  display_name: string;
  created_at: string;
  consent_training: boolean;
  plan: PlanId;
  plan_source: PlanSource;
  trial_ends_at: string | null;
  entitlements: Partial<Record<FeatureKey, boolean>> & Record<string, boolean>;
}

export interface AuthResponse {
  token: string;
  user: User;
}

export interface SignupBody {
  email: string;
  password: string;
  display_name: string;
  birth_year: number;
  consent_analysis: true;
  consent_training: boolean;
}

export interface PlanInfo {
  id: PlanId;
  name: string;
  // The contract says "features: [...]"; accept plain keys or objects.
  features: Array<string | { key?: string; id?: string; name?: string; label?: string; description?: string }>;
}

export interface PlansResponse {
  plans: PlanInfo[];
  beta_all_pro: boolean;
}

export type SessionStatus = 'uploaded' | 'preview_ready' | 'queued' | 'processing' | 'done' | 'failed';
export type CameraPosition = 'side' | 'behind' | 'baseline' | 'front' | 'other';
export type Orientation = 'landscape' | 'portrait';

export interface SessionStats {
  attempts: number;
  made: number;
  missed: number;
  uncertain: number;
  make_pct: number | null;
  judged: number;
  corrected: number;
  /** Uncertain shots the player has not answered yet. Missing from older servers. */
  to_review?: number;
}

export interface SessionSummary {
  id: string;
  title: string | null;
  created_at: string;
  status: SessionStatus;
  progress: number | null;
  error: string | null;
  duration_s: number | null;
  thumbnail_url: string | null;
  stats: SessionStats | null;
}

export interface Insight {
  id: string;
  text: string;
  metric?: string | null;
  value?: number | null;
  evidence_level?: string | null;
}

export type Outcome = 'made' | 'missed' | 'uncertain';
export type CorrectionLabel = 'made' | 'missed' | 'not_a_shot' | 'cant_tell';
export type FinalOutcome = 'made' | 'missed' | 'uncertain' | 'not_a_shot';

/** Per-shot form proxies. Numbers, plus a few text fields (e.g. `shooting_side`,
 *  `knee_bend_category`) and tag lists (`feedback_tags`, `descriptive_tags`). */
export interface ShotForm {
  elbow_angle_deg?: number | null;
  knee_flexion_deg?: number | null;
  release_height_ratio?: number | null;
  feedback_tags?: string[] | null;
  descriptive_tags?: string[] | null;
  [k: string]: number | string | string[] | null | undefined;
}

export interface Shot {
  shot_id: number;
  release_time_s: number | null;
  release_frame: number | null;
  outcome: Outcome;
  outcome_confidence: number | null;
  reason: string | null;
  correction: CorrectionLabel | null;
  final_outcome: FinalOutcome;
  thumbnail_url: string | null;
  clip_url: string | null;
  form: ShotForm | null;
}

export interface SessionDetail extends SessionSummary {
  camera_position: CameraPosition | null;
  orientation: Orientation | null;
  notes: string | null;
  hoop_confirmed: boolean;
  raw_video_retained: boolean;
  insights: Insight[];
  shots: Shot[];
  annotated_video_url: string | null;
  locked_features: string[];
}

export interface HoopBox {
  x1: number;
  y1: number;
  x2: number;
  y2: number;
}

export interface Preview {
  frame_url: string;
  frame_w: number;
  frame_h: number;
  fps: number | null;
  duration_s: number | null;
  proposed_hoop: HoopBox | null;
  proposal_reason: string | null;
}

export interface TrendPoint {
  session_id: string;
  date: string;
  attempts: number;
  made: number;
  missed: number;
  make_pct: number | null;
}

export interface Totals {
  sessions: number;
  attempts: number;
  made: number;
  missed: number;
  make_pct: number | null;
}

export interface TrendsResponse {
  points: TrendPoint[];
  totals: Totals;
}

export interface MeSummary extends Totals {
  /** Days in a row with a 10+ shot session, rest days included. */
  streak_days: number;
  /** Older servers leave these out. */
  best_streak?: number;
  /** Rest days banked by closing the daily goal, 0 to 2. */
  rest_days?: number;
  streak_kept_today?: boolean;
}

export type EventName =
  | 'app_open'
  | 'upload_started'
  | 'upload_finished'
  | 'preview_confirmed'
  | 'preview_skipped'
  | 'session_viewed'
  | 'shot_corrected'
  | 'share_tapped';

export interface UploadMeta {
  title?: string;
  camera_position?: CameraPosition;
  orientation?: Orientation;
  notes?: string;
}

/** A picked video: native gives a file uri, web gives a File/Blob. */
export interface PickedVideo {
  uri: string;
  name: string;
  type: string;
  file?: Blob | null;
  size?: number | null;
  durationMs?: number | null;
}
