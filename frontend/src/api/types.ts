// Response shapes of the FastAPI backend (backend/chatspectre/api).

export type LiveStatus = "upcoming" | "live" | "completed" | "unavailable" | "none";
export type RecordState = "none" | "queued" | "recording" | "stopping" | "done" | "error" | "stopped";

export interface Channel {
  channel_id: string;
  handle: string | null;
  title: string | null;
  thumbnail_url: string | null;
  uploads_playlist: string | null;
  tracked: number;
  backfill_token: string | null;
  live_backfill_token: string | null;
  added_at: string;
  last_polled_at: string | null;
  n_streams: number;
  n_live: number;
  n_upcoming: number;
  n_recorded: number;
  n_messages: number;
}

export interface Stream {
  video_id: string;
  channel_id: string;
  channel_title: string;
  title: string | null;
  published_at: string | null;
  live_status: LiveStatus;
  scheduled_start: string | null;
  actual_start: string | null;
  actual_end: string | null;
  record_state: RecordState;
  record_error: string | null;
  record_mode: "live" | "replay" | null;
  msg_count: number;
  updated_at: string | null;
}

export interface Chapter {
  id: number;
  video_id: string;
  start_ms: number;
  end_ms: number | null;
  label: string;
  source: "manual" | "description";
}

export interface StreamDetail extends Stream {
  description: string | null;
  n_authors: number;
  n_flagged_authors: number;
  duration_ms: number | null;
  n_mod_events: number;
  chapters: Chapter[];
  description_chapters: number;
}

export interface TimelineBucket {
  t_ms: number;
  total: number;
  flagged: number;
  authors: number;
}

export interface Timeline {
  bucket_s: number;
  run_id: number | null;
  buckets: TimelineBucket[];
}

export interface StreamMessage {
  message_id: string;
  author_id: string;
  display_name: string;
  raw_text: string;
  ts_us: number;
  offset_ms: number | null;
  msg_type: string;
  score: number | null;
  deleted: number;
}

export interface PeriEvent {
  chapters_used: number;
  bin_ms: number[];
  joins: number[];
  leaves: number[];
}

export interface Reason {
  rule: string;
  weight: number;
  detail: string;
}

export interface AuthorFeatures {
  run_id: number;
  author_id: string;
  msg_count: number;
  rate_per_min: number | null;
  iat_median_s: number | null;
  iat_cv: number | null;
  burst_max: number | null;
  account_age_days: number | null;
  streams_seen: number;
  channels_seen: number;
  cluster_share: number;
  cluster_count: number;
  topic_join_ratio: number | null;
  topic_joins: number;
  mod_actions: number;
  // Null in runs made before these features existed.
  total_chars: number | null;
  stream_chars_ratio: number | null;
  long_msgs: number | null;
  fast_long_msgs: number | null;
  self_repeats: number | null;
  polished_share: number | null;
  em_dash_msgs: number | null;
  repeated_texts: number | null;
  rotating_repeats: number | null;
  ordered_repeats: number | null;
  max_repeats: number | null;
  replies_sent: number | null;
  reply_partners: number | null;
  replies_received: number | null;
  repliers: number | null;
  continuations: number | null;
  glued_msgs: number | null;
  score: number;
  reasons: Reason[];
}

export interface TypingPoint {
  gap_s: number;
  chars: number;
  fast: boolean;
  text: string;
}

export interface AuthorRow extends AuthorFeatures {
  high_score: number;
  mean_score: number;
  display_name: string;
  created_at: string | null;
  subscriber_count: number | null;
  subs_hidden: number | null;
  missing: number;
}

export interface Page<T> {
  run_id: number;
  total: number;
  items: T[];
  flag_score?: number;
}

export interface AuthorPage extends Page<AuthorRow> {
  flag_score: number;
  /** in_scope: accounts in the run (or stream); shown: those left after search, toggle and filters. */
  stats: { in_scope: number; flagged: number; shown: number; flagged_shown: number };
}

export interface Author {
  author_id: string;
  display_name: string;
  first_seen: string | null;
  created_at: string | null;
  subscriber_count: number | null;
  subs_hidden: number | null;
  video_count: number | null;
  view_count: number | null;
  missing: number;
  enriched_at: string | null;
}

export interface AuthorStream {
  video_id: string;
  title: string | null;
  channel_id: string;
  channel_title: string;
  actual_start: string | null;
  n_msgs: number;
  first_ms: number | null;
  last_ms: number | null;
  duration_ms: number | null;
}

/** Something moderators did about an account: one message deleted, or a ban or time-out that removed several. */
export interface ModerationEvent {
  kind: "deleted" | "banned";
  video_id: string;
  stream_title: string | null;
  channel_id: string;
  channel_title: string | null;
  ts_us: number | null;
  messages: { message_id: string; raw_text: string; ts_us: number; offset_ms: number | null }[];
}

export interface AuthorDetail {
  author: Author;
  run_id: number | null;
  flag_score: number;
  features: AuthorFeatures | null;
  streams: AuthorStream[];
  iat_histogram: { upper_s: number | null; count: number }[];
  typing: { max_typing_cps: number; long_msg_chars: number; points: TypingPoint[] };
  clusters: {
    cluster_id: number;
    exemplar_text: string;
    n_authors: number;
    n_streams: number;
    n_channels: number;
    author_msgs: number;
  }[];
  messages: {
    message_id: string;
    video_id: string;
    stream_title: string | null;
    raw_text: string;
    ts_us: number;
    offset_ms: number | null;
    deleted: number;
  }[];
  moderation: ModerationEvent[];
  /** Over every analysis run since the account was first seen. */
  score_history: { high: number; high_at: string | null; mean: number; runs: number };
}

export interface Cluster {
  cluster_id: number;
  run_id: number;
  size: number;
  n_messages: number;
  n_authors: number;
  n_streams: number;
  n_channels: number;
  exemplar_text: string;
}

export interface ClusterDetail {
  cluster: Cluster;
  flag_score: number;
  variants: { text_id: number; norm_text: string; n_messages: number; n_authors: number }[];
  messages: {
    message_id: string;
    author_id: string;
    display_name: string;
    video_id: string;
    stream_title: string | null;
    channel_id: string;
    channel_title: string;
    raw_text: string;
    ts_us: number;
    offset_ms: number | null;
    score: number | null;
  }[];
}

export interface ChannelOverlap {
  run_id: number;
  channels: { channel_id: string; title: string; n_authors: number }[];
  shared: number[][];
  jaccard: number[][];
}

export interface CrossChannelAuthor {
  author_id: string;
  display_name: string;
  channels_seen: number;
  streams_seen: number;
  msg_count: number;
  score: number;
  reasons: Reason[];
  channel_titles: string | null;
}

/** A setting or rule weight that differs from its default. */
export interface ChangedSetting {
  key: string;
  label: string;
  /** Set for rule weights. */
  rule?: string;
  value: number;
  default: number;
}

export interface RunSettings {
  run_id: number | null;
  changed: ChangedSetting[];
}

export interface AnalysisRun {
  run_id: number;
  started_at: string;
  finished_at: string | null;
  params: Record<string, number>;
  changed: ChangedSetting[];
  status: "running" | "done" | "error";
  error: string | null;
  summary: Record<string, number> | null;
}

export interface Stats {
  channels: number;
  streams: number;
  live: number;
  messages: number;
  authors: number;
  authors_unenriched: number;
  worker_alive: boolean;
  worker_beat_at: string | null;
  recorders: { video_id: string; mode: string; inserted: number }[];
  quota_used_today: number;
  api_key_configured: boolean;
  latest_run_id: number | null;
  flagged: number;
  flag_score: number;
}

export interface Job {
  id: number;
  kind: string;
  payload: string;
  state: "pending" | "running" | "done" | "error";
  created_at: string;
  started_at: string | null;
  finished_at: string | null;
  error: string | null;
}

// --- Copy rings ---------------------------------------------------------------------------------------------

export interface RingMember {
  author_id: string;
  display_name: string | null;
  created_at: string | null;
  subscriber_count: number | null;
  missing: number;
  score: number | null;
  msg_count: number | null;
  shared_texts: number;
  partners: number;
}

export interface Ring {
  ring_id: number;
  run_id: number;
  n_members: number;
  n_texts: number;
  n_messages: number;
  n_streams: number;
  n_channels: number;
  first_ts_us: number | null;
  last_ts_us: number | null;
  members: RingMember[];
  texts?: { text: string; n_authors: number; n_msgs: number }[];
  channels?: { channel_id: string; title: string }[];
  /** Only from /authors/{id}/ring: the members posting the same texts as that account. */
  partners?: RingPartner[];
  /** Texts two accounts must share to count as copies of each other in this run. */
  min_shared?: number;
}

export interface RingPartner extends RingMember {
  /** Texts this member shares with the account the ring was looked up for. */
  shared_with: number;
  texts: string[];
}

export interface Rings {
  run_id: number;
  flag_score: number;
  items: Ring[];
}

// --- Tuning -------------------------------------------------------------------------------------------------

export interface Setting {
  key: string;
  group: string;
  label: string;
  min: number;
  max: number;
  step: number;
  help: string;
}

export type ParamValues = Record<string, number> & { rule_weights?: Record<string, number> };

export interface TuningMeta {
  run_id: number;
  has_signals: boolean;
  run_params: ParamValues;
  defaults: ParamValues;
  scoring: Setting[];
  features: Setting[];
  rules: { rule: string; weight: number; help: string }[];
}

export interface TuningSignals {
  run_id: number;
  axes: string[];
  items: ({ author_id: string; display_name: string } & Record<string, number | null>)[];
}

export interface Rescore {
  run_id: number;
  flag_score: number;
  saved_flag_score: number;
  total: number;
  flagged: number;
  saved_flagged: number;
  newly_flagged: number;
  no_longer_flagged: number;
  scores: Record<string, number>;
  rules: { rule: string; fired: number; flagged: number }[];
  histogram: { from: number; count: number }[];
  accounts: { author_id: string; display_name: string; score: number; saved_score: number; reasons: Reason[] }[];
}
