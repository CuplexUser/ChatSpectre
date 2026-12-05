import Alert from "@mui/material/Alert";
import Box from "@mui/material/Box";
import Chip from "@mui/material/Chip";
import CircularProgress from "@mui/material/CircularProgress";
import Paper from "@mui/material/Paper";
import Stack from "@mui/material/Stack";
import Tooltip from "@mui/material/Tooltip";
import Typography from "@mui/material/Typography";
import FlagIcon from "@mui/icons-material/Flag";
import FiberManualRecordIcon from "@mui/icons-material/FiberManualRecord";
import type { ReactNode } from "react";
import { Link as RouterLink } from "react-router";
import Link from "@mui/material/Link";
import { ApiError } from "../api/client";
import type { LiveStatus, Reason, RecordState } from "../api/types";

export function PageHeader({ title, subtitle, actions }: { title: ReactNode; subtitle?: ReactNode; actions?: ReactNode }) {
  return (
    <Stack direction={{ xs: "column", sm: "row" }} spacing={2} sx={{ mb: 3, alignItems: { sm: "flex-end" } }}>
      <Box sx={{ flex: 1, minWidth: 0 }}>
        <Typography variant="h4" component="h1" sx={{ overflowWrap: "anywhere" }}>
          {title}
        </Typography>
        {subtitle && (
          <Typography variant="body2" sx={{ color: "text.secondary", mt: 0.5 }}>
            {subtitle}
          </Typography>
        )}
      </Box>
      {actions && <Stack direction="row" spacing={1} sx={{ flexWrap: "wrap", gap: 1 }}>{actions}</Stack>}
    </Stack>
  );
}

export function Section({ title, actions, children, pad = true }: { title?: ReactNode; actions?: ReactNode; children: ReactNode; pad?: boolean }) {
  return (
    <Paper variant="outlined" sx={{ p: pad ? 2.5 : 0, mb: 3, overflow: "hidden" }}>
      {(title || actions) && (
        <Stack direction="row" sx={{ alignItems: "center", mb: 2, gap: 1, px: pad ? 0 : 2.5, pt: pad ? 0 : 2 }}>
          <Typography variant="h6" sx={{ flex: 1 }}>
            {title}
          </Typography>
          {actions}
        </Stack>
      )}
      {children}
    </Paper>
  );
}

export function StatTile({ label, value, hint }: { label: string; value: ReactNode; hint?: ReactNode }) {
  return (
    <Paper variant="outlined" sx={{ p: 2, minWidth: 0 }}>
      <Typography variant="overline" sx={{ color: "text.secondary", display: "block", lineHeight: 1.6 }}>
        {label}
      </Typography>
      <Typography sx={{ fontSize: "1.75rem", fontWeight: 650, lineHeight: 1.2 }}>{value}</Typography>
      {hint && (
        <Typography variant="caption" sx={{ color: "text.secondary" }}>
          {hint}
        </Typography>
      )}
    </Paper>
  );
}

export function Loading() {
  return (
    <Box sx={{ display: "flex", justifyContent: "center", py: 6 }}>
      <CircularProgress size={28} />
    </Box>
  );
}

export function QueryError({ error }: { error: unknown }) {
  if (error instanceof ApiError && error.status === 404 && /analysis run/i.test(error.message)) {
    return (
      <Alert severity="info">
        No finished analysis run yet. Record some chat, then start one on the <Link component={RouterLink} to="/runs">Runs</Link> page.
      </Alert>
    );
  }
  return <Alert severity="error">{error instanceof Error ? error.message : String(error)}</Alert>;
}

const LIVE_COLORS: Record<LiveStatus, "error" | "info" | "default"> = {
  live: "error",
  upcoming: "info",
  completed: "default",
  unavailable: "default",
  none: "default",
};

export function LiveChip({ status }: { status: LiveStatus }) {
  return (
    <Chip
      size="small"
      variant={status === "live" ? "filled" : "outlined"}
      color={LIVE_COLORS[status]}
      icon={status === "live" ? <FiberManualRecordIcon /> : undefined}
      label={status === "none" ? "video" : status}
    />
  );
}

const RECORD_LABEL: Record<RecordState, string> = {
  none: "not recorded",
  queued: "queued",
  recording: "recording",
  stopping: "stopping",
  done: "recorded",
  error: "error",
  stopped: "stopped",
};

export function RecordChip({ state, error, mode }: { state: RecordState; error?: string | null; mode?: string | null }) {
  const color =
    state === "recording" ? "success" : state === "error" ? "error" : state === "queued" || state === "stopping" ? "warning" : "default";
  const chip = (
    <Chip
      size="small"
      color={color}
      variant={state === "none" ? "outlined" : "filled"}
      label={`${RECORD_LABEL[state]}${mode && state !== "none" ? ` · ${mode}` : ""}`}
    />
  );
  return error ? <Tooltip title={error}>{chip}</Tooltip> : chip;
}

export function ScoreChip({ score, flagScore }: { score: number | null | undefined; flagScore: number }) {
  if (score === null || score === undefined) return <Typography variant="body2" sx={{ color: "text.secondary" }}>–</Typography>;
  const flagged = score >= flagScore;
  return (
    <Chip
      size="small"
      color={flagged ? "secondary" : "default"}
      variant={flagged ? "filled" : "outlined"}
      icon={flagged ? <FlagIcon /> : undefined}
      label={score.toFixed(1)}
      sx={{ fontVariantNumeric: "tabular-nums" }}
    />
  );
}

export const RULE_LABELS: Record<string, string> = {
  copy_ring: "copy ring",
  channel_owner: "channel owner",
  look_alike_names: "look-alike names",
  self_corrects: "fixes typos",
  ignores_replies_heavy: "ignores many replies",
  regular_timing: "regular timing",
  burst: "burst",
  missing_account: "account gone",
  very_young_account: "brand-new account",
  young_account: "young account",
  paraphrase_heavy: "paraphrase-heavy",
  paraphrase: "paraphrases",
  topic_triggered: "topic-triggered",
  cross_channel: "cross-channel",
  moderated: "moderated",
  heavy_volume: "heavy volume",
  high_volume: "high volume",
  pasted_heavy: "pasted a lot",
  pasted: "pasted",
  self_repeat: "self-repeats",
  script_cycle: "repeating script",
  script_rotation: "rotates canned msgs",
  talking_points_heavy: "many talking points",
  talking_points: "talking points",
  ignores_replies: "ignores replies",
  converses: "converses",
  pays_superchats: "pays super chats",
  manual_copy: "copies by hand",
  polished_prose: "polished prose",
  em_dashes: "em-dashes",
};

/** "+2" or "−1.5": weights can be negative for rules that make a real person more likely. */
export const fmtWeight = (w: number) => (w < 0 ? `−${Math.abs(w)}` : `+${w}`);

/** Rule chips. In table cells pass `max` and `nowrap` so the row height stays fixed; the full list is in tooltips. */
export function ReasonChips({ reasons, max, nowrap }: { reasons: Reason[]; max?: number; nowrap?: boolean }) {
  const shown = max ? reasons.slice(0, max) : reasons;
  return (
    <Stack direction="row" sx={{ flexWrap: nowrap ? "nowrap" : "wrap", gap: 0.5, overflow: "hidden", minWidth: 0 }}>
      {shown.map((r) => (
        <Tooltip key={r.rule} title={r.weight ? `${r.detail} (${fmtWeight(r.weight)})` : r.detail}>
          <Chip
            size="small"
            variant="outlined"
            color={r.weight < 0 ? "success" : "default"}
            label={r.weight < 0 ? `${RULE_LABELS[r.rule] ?? r.rule} ${fmtWeight(r.weight)}` : (RULE_LABELS[r.rule] ?? r.rule)}
          />
        </Tooltip>
      ))}
      {max && reasons.length > max && (
        <Tooltip title={reasons.slice(max).map((r) => r.detail).join(" · ")}>
          <Chip size="small" variant="outlined" label={`+${reasons.length - max}`} />
        </Tooltip>
      )}
    </Stack>
  );
}

export function Mono({ children }: { children: ReactNode }) {
  return (
    <Box component="span" sx={{ fontFamily: "ui-monospace, SFMono-Regular, Consolas, monospace", fontSize: "0.85em" }}>
      {children}
    </Box>
  );
}

export function Disclaimer() {
  return (
    <Typography variant="caption" sx={{ color: "text.secondary", display: "block" }}>
      A flag means "worth a closer look", not "proven bot". Every score lists the rules that produced it.
    </Typography>
  );
}
