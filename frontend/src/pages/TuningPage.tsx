import { memo, useCallback, useEffect, useMemo, useState } from "react";
import Accordion from "@mui/material/Accordion";
import AccordionDetails from "@mui/material/AccordionDetails";
import AccordionSummary from "@mui/material/AccordionSummary";
import Alert from "@mui/material/Alert";
import Box from "@mui/material/Box";
import Button from "@mui/material/Button";
import Chip from "@mui/material/Chip";
import FormControl from "@mui/material/FormControl";
import InputBase from "@mui/material/InputBase";
import InputLabel from "@mui/material/InputLabel";
import LinearProgress from "@mui/material/LinearProgress";
import Link from "@mui/material/Link";
import MenuItem from "@mui/material/MenuItem";
import Paper from "@mui/material/Paper";
import Select from "@mui/material/Select";
import Slider from "@mui/material/Slider";
import Stack from "@mui/material/Stack";
import Switch from "@mui/material/Switch";
import Table from "@mui/material/Table";
import TableBody from "@mui/material/TableBody";
import TableCell from "@mui/material/TableCell";
import TableHead from "@mui/material/TableHead";
import TableRow from "@mui/material/TableRow";
import ToggleButton from "@mui/material/ToggleButton";
import ToggleButtonGroup from "@mui/material/ToggleButtonGroup";
import Tooltip from "@mui/material/Tooltip";
import Typography from "@mui/material/Typography";
import ExpandMoreIcon from "@mui/icons-material/ExpandMore";
import { BarChart } from "@mui/x-charts/BarChart";
import { ScatterChart } from "@mui/x-charts/ScatterChart";
import type { ScatterItemIdentifier } from "@mui/x-charts/models";
import { Link as RouterLink, useNavigate } from "react-router";
import { useRescore, useStartRun, useTuning, useTuningSignals } from "../api/client";
import type { ParamValues, Rescore, Setting, TuningMeta, TuningSignals } from "../api/types";
import {
  fmtWeight,
  Loading,
  PageHeader,
  QueryError,
  ReasonChips,
  RULE_LABELS,
  ScoreChip,
  Section,
  StatTile,
} from "../components/common";
import { fmtNum } from "../lib/format";
import { useViz } from "../modeContext";

/** Changes relative to the run being tuned: settings by key, and rule weights by rule. */
type Overrides = { params: Record<string, number>; weights: Record<string, number> };

const EMPTY: Overrides = { params: {}, weights: {} };

const STORAGE_KEY = "cs-tuning";

const AXIS_LABELS: Record<string, string> = {
  msg_count: "Messages",
  stream_chars: "Characters in busiest stream",
  stream_chars_ratio: "Characters × median account",
  long_msgs: "Long messages",
  fast_long_msgs: "Long messages faster than typing",
  burst_max: "Messages in a burst",
  burst_chars: "Characters in a burst",
  iat_cv: "Timing regularity (IAT CV, low = clockwork)",
  cluster_share: "Share of messages in paraphrase clusters",
  repeated_texts: "Different texts reposted",
  rotating_repeats: "Rotating reposts",
  ordered_repeats: "Reposts in a fixed order",
  talking_streams: "Streams with recurring lines",
  talking_lines: "Lines brought back in 3+ streams",
  replies_received: "Replies received",
  replies_sent: "Replies sent",
  reply_partners: "Accounts replied to",
  channels_seen: "Channels",
  account_age_days: "Account age (days)",
  polished_msgs: "Polished long messages",
  em_dash_msgs: "Messages with em-dashes",
  continuations: "Passages split over messages",
  glued_msgs: "Messages with lost line breaks",
  self_corrections: "Typo fixes",
  superchats: "Super chats paid",
  talking_msgs: "Messages on recurring lines",
  ring_shared_texts: "Texts shared within a ring",
};

const ruleLabel = (rule: string) => RULE_LABELS[rule] ?? rule.replace(/_/g, " ");

function useDebounced<T>(value: T, ms: number): T {
  const [v, setV] = useState(value);
  useEffect(() => {
    const id = setTimeout(() => setV(value), ms);
    return () => clearTimeout(id);
  }, [value, ms]);
  return v;
}

function loadOverrides(): Overrides {
  try {
    const saved = JSON.parse(localStorage.getItem(STORAGE_KEY) ?? "{}") as Partial<Overrides>;
    return { params: saved.params ?? {}, weights: saved.weights ?? {} };
  } catch {
    return EMPTY;
  }
}

export function TuningPage() {
  const meta = useTuning();
  if (meta.isPending) return <Loading />;
  if (meta.error) return <QueryError error={meta.error} />;
  return <Tuner meta={meta.data} />;
}

function Tuner({ meta }: { meta: TuningMeta }) {
  const navigate = useNavigate();
  const startRun = useStartRun();
  const [overrides, setOverrides] = useState<Overrides>(loadOverrides);
  useEffect(() => localStorage.setItem(STORAGE_KEY, JSON.stringify(overrides)), [overrides]);

  const base = meta.run_params;
  const baseWeights = useMemo(
    () => ({ ...Object.fromEntries(meta.rules.map((r) => [r.rule, r.weight])), ...(base.rule_weights ?? {}) }),
    [meta.rules, base.rule_weights],
  );
  const value = (key: string) => overrides.params[key] ?? base[key];
  // Stable between unrelated changes, so the results panel only redraws when weights or the re-score change.
  const weight = useCallback((rule: string) => overrides.weights[rule] ?? baseWeights[rule], [overrides.weights, baseWeights]);

  const scoringKeys = useMemo(() => new Set(meta.scoring.map((s) => s.key)), [meta.scoring]);
  // Only scoring settings change a re-score; measurement settings wait for a new run.
  const rescoreParams = useMemo(() => {
    const out: Partial<ParamValues> = {};
    for (const [k, v] of Object.entries(overrides.params)) if (scoringKeys.has(k)) out[k] = v;
    if (Object.keys(overrides.weights).length) out.rule_weights = { ...baseWeights, ...overrides.weights };
    return out;
  }, [overrides, scoringKeys, baseWeights]);
  const debounced = useDebounced(rescoreParams, 200);
  const rescore = useRescore(meta.has_signals ? meta.run_id : undefined, debounced);
  const signals = useTuningSignals(meta.has_signals ? meta.run_id : undefined);

  const setParam = (key: string, v: number) =>
    setOverrides((o) => {
      const params = { ...o.params };
      if (v === base[key]) delete params[key];
      else params[key] = v;
      return { ...o, params };
    });
  const setWeight = (rule: string, w: number) =>
    setOverrides((o) => {
      const weights = { ...o.weights };
      if (w === baseWeights[rule]) delete weights[rule];
      else weights[rule] = w;
      return { ...o, weights };
    });
  const toDefaults = () => {
    const next: Overrides = { params: {}, weights: {} };
    for (const s of [...meta.scoring, ...meta.features]) if (meta.defaults[s.key] !== base[s.key]) next.params[s.key] = meta.defaults[s.key];
    for (const r of meta.rules) if (r.weight !== baseWeights[r.rule]) next.weights[r.rule] = r.weight;
    setOverrides(next);
  };
  const changed = (key: string) => overrides.params[key] !== undefined;

  const changedFeatures = meta.features.filter((s) => changed(s.key));
  const nChanged = Object.keys(overrides.params).length + Object.keys(overrides.weights).length;

  const run = () => {
    const params: Record<string, unknown> = {
      ...base,
      ...overrides.params,
      rule_weights: { ...baseWeights, ...overrides.weights },
    };
    startRun.mutate(params, {
      onSuccess: () => {
        setOverrides(EMPTY);
        navigate("/runs");
      },
    });
  };

  return (
    <>
      <PageHeader
        title="Tuning"
        subtitle={
          <>
            Change rule weights and thresholds and see right away how run #{meta.run_id} would score. Nothing is saved until
            you start a new run with these settings.
          </>
        }
        actions={
          <>
            <Button onClick={() => setOverrides(EMPTY)} disabled={nChanged === 0}>
              Back to run #{meta.run_id}
            </Button>
            <Button onClick={toDefaults}>Defaults</Button>
            <Button variant="contained" onClick={run} disabled={startRun.isPending}>
              Run analysis with these settings
            </Button>
          </>
        }
      />
      {!meta.has_signals && (
        <Alert severity="warning" sx={{ mb: 3 }}>
          Run #{meta.run_id} was made before tuning existed, so its signals aren't stored. Start a new analysis run, then come
          back here.
        </Alert>
      )}
      {startRun.error && <QueryError error={startRun.error} />}

      <Box sx={{ display: "grid", gridTemplateColumns: { xs: "1fr", lg: "360px minmax(0, 1fr)" }, gap: 3, alignItems: "start" }}>
        <Paper
          variant="outlined"
          sx={{ position: { lg: "sticky" }, top: 16, maxHeight: { lg: "calc(100vh - 32px)" }, overflow: "auto" }}
        >
          <Box sx={{ p: 2, pb: 1 }}>
            <SettingSlider setting={meta.scoring.find((s) => s.key === "flag_score")!} value={value("flag_score")} base={base.flag_score} onChange={setParam} />
          </Box>
          <Accordion disableGutters defaultExpanded elevation={0} square>
            <AccordionSummary expandIcon={<ExpandMoreIcon />}>
              <Typography variant="subtitle2">Rule weights</Typography>
            </AccordionSummary>
            <AccordionDetails sx={{ pt: 0 }}>
              {meta.rules.map((r) => (
                <RuleRow
                  key={r.rule}
                  rule={r.rule}
                  help={r.help}
                  weight={weight(r.rule)}
                  base={baseWeights[r.rule]}
                  fallback={r.weight}
                  onChange={setWeight}
                />
              ))}
            </AccordionDetails>
          </Accordion>
          {groupBy(meta.scoring.filter((s) => s.key !== "flag_score")).map(([group, items]) => (
            <Accordion key={group} disableGutters elevation={0} square>
              <AccordionSummary expandIcon={<ExpandMoreIcon />}>
                <Typography variant="subtitle2">{group}</Typography>
                {items.some((s) => changed(s.key)) && <ChangedDot />}
              </AccordionSummary>
              <AccordionDetails sx={{ pt: 0 }}>
                {items.map((s) => (
                  <SettingSlider key={s.key} setting={s} value={value(s.key)} base={base[s.key]} onChange={setParam} />
                ))}
              </AccordionDetails>
            </Accordion>
          ))}
          <Accordion disableGutters elevation={0} square>
            <AccordionSummary expandIcon={<ExpandMoreIcon />}>
              <Typography variant="subtitle2">Measurements (need a new run)</Typography>
              {changedFeatures.length > 0 && <ChangedDot />}
            </AccordionSummary>
            <AccordionDetails sx={{ pt: 0 }}>
              <Typography variant="caption" sx={{ color: "text.secondary", display: "block", mb: 1.5 }}>
                These change what the analysis measures, so the preview can't show them. They take effect when you start a run
                with these settings.
              </Typography>
              {groupBy(meta.features).map(([group, items]) => (
                <Box key={group} sx={{ mb: 1 }}>
                  <Typography variant="overline" sx={{ color: "text.secondary" }}>
                    {group}
                  </Typography>
                  {items.map((s) => (
                    <SettingSlider key={s.key} setting={s} value={value(s.key)} base={base[s.key]} onChange={setParam} />
                  ))}
                </Box>
              ))}
            </AccordionDetails>
          </Accordion>
        </Paper>

        <Box sx={{ minWidth: 0 }}>
          {changedFeatures.length > 0 && (
            <Alert severity="info" sx={{ mb: 2 }}>
              {changedFeatures.length} measurement setting{changedFeatures.length > 1 ? "s" : ""} changed (
              {changedFeatures.map((s) => s.label).join(", ")}). The preview below doesn't include them; start a run to see
              their effect.
            </Alert>
          )}
          {rescore.error && <QueryError error={rescore.error} />}
          <Box sx={{ height: 4, mb: 1 }}>{rescore.isFetching && <LinearProgress />}</Box>
          {rescore.data && (
            <Results data={rescore.data} signals={signals.data} meta={meta} weight={weight} />
          )}
        </Box>
      </Box>
    </>
  );
}

function groupBy(items: Setting[]): [string, Setting[]][] {
  const out = new Map<string, Setting[]>();
  for (const s of items) out.set(s.group, [...(out.get(s.group) ?? []), s]);
  return [...out.entries()];
}

function ChangedDot() {
  return <Box component="span" sx={{ width: 7, height: 7, borderRadius: "50%", bgcolor: "secondary.main", ml: 1, alignSelf: "center" }} />;
}

function fmtValue(v: number, step: number) {
  const digits = step >= 1 ? 0 : step >= 0.1 ? 1 : 2;
  return fmtNum(v, digits);
}

/** Keeps a value within [min, max] and on the step grid, without float noise like 0.30000000000000004. */
function snap(v: number, min: number, max: number, step: number) {
  const decimals = (String(step).split(".")[1] ?? "").length;
  const stepped = min + Math.round((Math.min(max, Math.max(min, v)) - min) / step) * step;
  return Number(stepped.toFixed(decimals));
}

/**
 * A slider that only tells the page when the drag ends. Each change re-scores the run and redraws the results, so
 * passing every tick of a drag up the tree makes the slider lag far behind the pointer.
 */
function useDraft(value: number, commit: (v: number) => void) {
  const [draft, setDraft] = useState<number | null>(null);
  return {
    shown: draft ?? value,
    slide: (v: number) => setDraft(v),
    release: (v: number) => {
      setDraft(null);
      if (v !== value) commit(v);
    },
  };
}

/** Type an exact value: applied on Enter or when the field loses focus, Escape cancels. */
function NumberInput({
  value,
  min,
  max,
  step,
  label,
  color,
  onCommit,
}: {
  value: number;
  min: number;
  max: number;
  step: number;
  label: string;
  color: string;
  onCommit: (v: number) => void;
}) {
  const [text, setText] = useState<string | null>(null);
  const plain = String(snap(value, min, max, step));
  const commit = () => {
    if (text === null) return;
    const n = Number(text.trim().replace(",", "."));
    setText(null);
    if (text.trim() !== "" && Number.isFinite(n)) {
      const v = snap(n, min, max, step);
      if (v !== value) onCommit(v);
    }
  };
  return (
    <InputBase
      value={text ?? plain}
      onChange={(e) => setText(e.target.value)}
      onFocus={(e) => e.target.select()}
      onBlur={commit}
      onKeyDown={(e) => {
        if (e.key === "Enter") (e.target as HTMLInputElement).blur();
        if (e.key === "Escape") setText(null);
      }}
      inputProps={{ inputMode: step >= 1 ? "numeric" : "decimal", "aria-label": label, title: `${min} to ${max}` }}
      sx={{
        width: 64,
        fontSize: "body2.fontSize",
        color,
        "& input": { textAlign: "right", fontVariantNumeric: "tabular-nums", py: 0.25, px: 0.75 },
        border: 1,
        borderColor: "divider",
        borderRadius: 1,
        "&.Mui-focused": { borderColor: "primary.main" },
      }}
    />
  );
}

function SettingSlider({
  setting: s,
  value,
  base,
  onChange,
}: {
  setting: Setting;
  value: number;
  base: number;
  onChange: (key: string, v: number) => void;
}) {
  const changed = value !== base;
  const draft = useDraft(value, (v) => onChange(s.key, v));
  return (
    <Box sx={{ mb: 0.5 }}>
      <Stack direction="row" sx={{ alignItems: "center", gap: 1 }}>
        <Tooltip title={s.help || ""} placement="top-start">
          <Typography variant="body2" sx={{ flex: 1, fontWeight: changed ? 600 : 400 }}>
            {s.label}
          </Typography>
        </Tooltip>
        {changed && (
          <Typography variant="caption" sx={{ color: "text.secondary", whiteSpace: "nowrap" }}>
            was {fmtValue(base, s.step)}
          </Typography>
        )}
        <NumberInput
          value={draft.shown}
          min={s.min}
          max={s.max}
          step={s.step}
          label={s.label}
          color={changed ? "secondary.main" : "text.secondary"}
          onCommit={(v) => onChange(s.key, v)}
        />
      </Stack>
      <Slider
        size="small"
        min={s.min}
        max={s.max}
        step={s.step}
        value={draft.shown}
        onChange={(_, v) => draft.slide(v as number)}
        onChangeCommitted={(_, v) => draft.release(v as number)}
        aria-label={s.label}
        sx={{ py: 1 }}
      />
    </Box>
  );
}

const WEIGHT_RANGE = { min: -4, max: 5, step: 0.25 };

function RuleRow({
  rule,
  help,
  weight,
  base,
  fallback,
  onChange,
}: {
  rule: string;
  help: string;
  weight: number;
  base: number;
  fallback: number;
  onChange: (rule: string, w: number) => void;
}) {
  const on = weight !== 0;
  const changed = weight !== base;
  const draft = useDraft(weight, (w) => onChange(rule, w));
  return (
    <Box sx={{ mb: 0.25 }}>
      <Stack direction="row" sx={{ alignItems: "center", gap: 0.5 }}>
        <Switch
          size="small"
          checked={on}
          onChange={(_, checked) => onChange(rule, checked ? base || fallback : 0)}
          slotProps={{ input: { "aria-label": `Use rule ${ruleLabel(rule)}` } }}
        />
        <Tooltip title={help} placement="top-start">
          <Typography variant="body2" sx={{ flex: 1, fontWeight: changed ? 600 : 400, color: on ? "text.primary" : "text.secondary" }}>
            {ruleLabel(rule)}
          </Typography>
        </Tooltip>
        {on ? (
          <NumberInput
            value={draft.shown}
            {...WEIGHT_RANGE}
            label={`Weight of ${ruleLabel(rule)}`}
            color={changed ? "secondary.main" : "text.secondary"}
            onCommit={(w) => onChange(rule, w)}
          />
        ) : (
          <Typography variant="body2" sx={{ minWidth: 64, textAlign: "right", color: changed ? "secondary.main" : "text.secondary" }}>
            off
          </Typography>
        )}
      </Stack>
      {on && (
        <Slider
          size="small"
          {...WEIGHT_RANGE}
          value={draft.shown}
          onChange={(_, v) => draft.slide(v as number)}
          onChangeCommitted={(_, v) => draft.release(v as number)}
          aria-label={`Weight of ${ruleLabel(rule)}`}
          sx={{ py: 0.75, ml: 5.5, width: "calc(100% - 44px)" }}
        />
      )}
    </Box>
  );
}

const Results = memo(function Results({
  data,
  signals,
  meta,
  weight,
}: {
  data: Rescore;
  signals: TuningSignals | undefined;
  meta: TuningMeta;
  weight: (rule: string) => number;
}) {
  const viz = useViz();
  const diff = data.flagged - data.saved_flagged;

  // Score distribution in half-point steps, split at the flag threshold. Accounts at 0 would dwarf the rest.
  const hist = useMemo(() => {
    const scores = Object.values(data.scores);
    const top = Math.max(data.flag_score + 1, ...scores);
    const n = Math.ceil(top / 0.5);
    const below = new Array(n).fill(0);
    const above = new Array(n).fill(0);
    for (const s of scores) {
      const i = Math.min(n - 1, Math.floor(s / 0.5));
      if (s >= data.flag_score) above[i] += 1;
      else below[i] += 1;
    }
    return { labels: below.map((_, i) => fmtNum(i * 0.5, 1)), below, above, zero: data.total - scores.length };
  }, [data]);

  return (
    <>
      <Box sx={{ display: "grid", gridTemplateColumns: "repeat(auto-fit, minmax(160px, 1fr))", gap: 2, mb: 3 }}>
        <StatTile
          label="Flagged"
          value={fmtNum(data.flagged)}
          hint={diff === 0 ? `same as run #${data.run_id}` : `${diff > 0 ? "+" : "−"}${Math.abs(diff)} vs run #${data.run_id} (${data.saved_flagged})`}
        />
        <StatTile label="Newly flagged" value={fmtNum(data.newly_flagged)} />
        <StatTile label="No longer flagged" value={fmtNum(data.no_longer_flagged)} />
        <StatTile label="Accounts scored" value={fmtNum(data.total)} hint={`${fmtNum(data.total - Object.keys(data.scores).length)} score 0`} />
      </Box>

      <Section title="Score distribution">
        <Typography variant="caption" sx={{ color: "text.secondary" }}>
          Accounts per half point of score. {fmtNum(hist.zero)} accounts with score 0 are left out.
        </Typography>
        <Box sx={{ height: 240 }}>
          <BarChart
            skipAnimation
            xAxis={[{ scaleType: "band", data: hist.labels, label: "Score" }]}
            yAxis={[{ width: 45 }]}
            series={[
              { data: hist.below, label: "Not flagged", stack: "s", color: viz.series1 },
              { data: hist.above, label: `Flagged (≥ ${fmtNum(data.flag_score, 2)})`, stack: "s", color: viz.series2 },
            ]}
            grid={{ horizontal: true }}
          />
        </Box>
      </Section>

      {signals && <SignalScatter signals={signals} scores={data.scores} flagScore={data.flag_score} />}

      <AccountsTable data={data} />
      <Box sx={{ maxWidth: 720 }}>
        <Section title="Rules" pad={false}>
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell>Rule</TableCell>
                <TableCell align="right">Weight</TableCell>
                <TableCell align="right">Fires for</TableCell>
                <TableCell align="right">Flagged</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {data.rules.map((r) => (
                <TableRow key={r.rule}>
                  <TableCell>{ruleLabel(r.rule)}</TableCell>
                  <TableCell align="right" sx={{ fontVariantNumeric: "tabular-nums" }}>
                    {fmtWeight(weight(r.rule))}
                  </TableCell>
                  <TableCell align="right" sx={{ fontVariantNumeric: "tabular-nums" }}>
                    {fmtNum(r.fired)}
                  </TableCell>
                  <TableCell align="right" sx={{ fontVariantNumeric: "tabular-nums" }}>
                    {fmtNum(r.flagged)}
                  </TableCell>
                </TableRow>
              ))}
              {meta.rules
                .filter((r) => !data.rules.some((x) => x.rule === r.rule) && r.rule !== "ignores_replies_heavy")
                .map((r) => (
                  <TableRow key={r.rule}>
                    <TableCell sx={{ color: "text.secondary" }}>{ruleLabel(r.rule)}</TableCell>
                    <TableCell align="right" sx={{ color: "text.secondary" }}>
                      {weight(r.rule) ? fmtWeight(weight(r.rule)) : "off"}
                    </TableCell>
                    <TableCell align="right" sx={{ color: "text.secondary" }}>
                      0
                    </TableCell>
                    <TableCell align="right" sx={{ color: "text.secondary" }}>
                      0
                    </TableCell>
                  </TableRow>
                ))}
            </TableBody>
          </Table>
        </Section>
      </Box>
    </>
  );
});

function SignalScatter({ signals, scores, flagScore }: { signals: TuningSignals; scores: Record<string, number>; flagScore: number }) {
  const viz = useViz();
  const navigate = useNavigate();
  const [x, setX] = useState("stream_chars");
  const [y, setY] = useState("fast_long_msgs");
  const [xLog, setXLog] = useState(true);
  const [yLog, setYLog] = useState(false);

  const { flagged, others, hidden } = useMemo(() => {
    const flagged: { id: string; x: number; y: number; name: string; score: number }[] = [];
    const others: typeof flagged = [];
    let hidden = 0;
    for (const a of signals.items) {
      const xv = a[x] as number | null;
      const yv = a[y] as number | null;
      if (xv === null || yv === null || (xLog && xv <= 0) || (yLog && yv <= 0)) {
        hidden += 1;
        continue;
      }
      const score = scores[a.author_id] ?? 0;
      (score >= flagScore ? flagged : others).push({ id: a.author_id, x: xv, y: yv, name: a.display_name, score });
    }
    return { flagged, others, hidden };
  }, [signals, scores, flagScore, x, y, xLog, yLog]);

  const label = (points: typeof flagged) => (_: unknown, { dataIndex }: { dataIndex: number }) => {
    const p = points[dataIndex];
    return p ? `${p.name}: score ${fmtNum(p.score, 2)}` : "";
  };

  const axisPicker = (id: string, label: string, val: string, set: (v: string) => void, log: boolean, setLog: (v: boolean) => void) => (
    <Stack direction="row" sx={{ gap: 1, alignItems: "center" }}>
      <FormControl size="small" sx={{ minWidth: 240 }}>
        <InputLabel id={id}>{label}</InputLabel>
        <Select labelId={id} label={label} value={val} onChange={(e) => set(e.target.value)}>
          {signals.axes.map((a) => (
            <MenuItem key={a} value={a}>
              {AXIS_LABELS[a] ?? a}
            </MenuItem>
          ))}
        </Select>
      </FormControl>
      <ToggleButtonGroup size="small" exclusive value={log ? "log" : "linear"} onChange={(_, v) => v && setLog(v === "log")}>
        <ToggleButton value="linear">Linear</ToggleButton>
        <ToggleButton value="log">Log</ToggleButton>
      </ToggleButtonGroup>
    </Stack>
  );

  return (
    <Section title="Accounts by signal">
      <Stack direction={{ xs: "column", md: "row" }} sx={{ gap: 2, mb: 1, flexWrap: "wrap" }}>
        {axisPicker("x-axis", "Horizontal", x, setX, xLog, setXLog)}
        {axisPicker("y-axis", "Vertical", y, setY, yLog, setYLog)}
      </Stack>
      <Typography variant="caption" sx={{ color: "text.secondary" }}>
        Each dot is an account, colored by the score above. Click a dot to open the account.
        {hidden > 0 && ` ${fmtNum(hidden)} accounts without a value${xLog || yLog ? " or at 0 on a log axis" : ""} aren't shown.`}
      </Typography>
      <Box sx={{ height: 420 }}>
        <ScatterChart
          skipAnimation
          xAxis={[{ scaleType: xLog ? "log" : "linear", label: AXIS_LABELS[x] ?? x, ...(xLog ? {} : { min: 0 }) }]}
          yAxis={[{ scaleType: yLog ? "log" : "linear", label: AXIS_LABELS[y] ?? y, width: 55, ...(yLog ? {} : { min: 0 }) }]}
          series={[
            {
              id: "others",
              label: "Not flagged",
              color: viz.series1,
              markerSize: 3,
              data: others.map((p) => ({ id: p.id, x: p.x, y: p.y })),
              valueFormatter: label(others),
            },
            {
              id: "flagged",
              label: "Flagged",
              color: viz.series2,
              markerSize: 5,
              data: flagged.map((p) => ({ id: p.id, x: p.x, y: p.y })),
              valueFormatter: label(flagged),
            },
          ]}
          onItemClick={(_: unknown, item: ScatterItemIdentifier) => {
            const p = (item.seriesId === "flagged" ? flagged : others)[item.dataIndex];
            if (p) navigate(`/accounts/${p.id}`);
          }}
          grid={{ horizontal: true, vertical: true }}
        />
      </Box>
    </Section>
  );
}

type View = "flagged" | "changed" | "all";

function AccountsTable({ data }: { data: Rescore }) {
  const [view, setView] = useState<View>("flagged");
  const status = (a: Rescore["accounts"][number]) => {
    const now = a.score >= data.flag_score;
    const before = a.saved_score >= data.saved_flag_score;
    return now && !before ? "new" : !now && before ? "dropped" : null;
  };
  const rows = data.accounts.filter((a) =>
    view === "all" ? true : view === "changed" ? status(a) !== null || a.score !== a.saved_score : a.score >= data.flag_score,
  );

  return (
    <Section
      title="Accounts"
      pad={false}
      actions={
        <ToggleButtonGroup size="small" exclusive value={view} onChange={(_, v) => v && setView(v)}>
          <ToggleButton value="flagged">Flagged</ToggleButton>
          <ToggleButton value="changed">Changed</ToggleButton>
          <ToggleButton value="all">All scored</ToggleButton>
        </ToggleButtonGroup>
      }
    >
      <Box sx={{ maxHeight: 640, overflow: "auto" }}>
        <Table size="small" stickyHeader>
          <TableHead>
            <TableRow>
              <TableCell>Account</TableCell>
              <TableCell>Score</TableCell>
              <TableCell align="right">Run</TableCell>
              <TableCell>Reasons</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {rows.map((a) => {
              const st = status(a);
              return (
                <TableRow key={a.author_id} hover>
                  <TableCell sx={{ maxWidth: 200, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                    <Link component={RouterLink} to={`/accounts/${a.author_id}`}>
                      {a.display_name}
                    </Link>
                  </TableCell>
                  <TableCell sx={{ whiteSpace: "nowrap" }}>
                    <ScoreChip score={a.score} flagScore={data.flag_score} />
                    {st && <Chip size="small" variant="outlined" label={st} sx={{ ml: 0.75 }} />}
                  </TableCell>
                  <TableCell align="right" sx={{ fontVariantNumeric: "tabular-nums", color: "text.secondary" }}>
                    {fmtNum(a.saved_score, 2)}
                  </TableCell>
                  <TableCell>
                    <ReasonChips reasons={a.reasons} max={6} nowrap />
                  </TableCell>
                </TableRow>
              );
            })}
            {rows.length === 0 && (
              <TableRow>
                <TableCell colSpan={4} sx={{ color: "text.secondary" }}>
                  No accounts in this view.
                </TableCell>
              </TableRow>
            )}
          </TableBody>
        </Table>
      </Box>
    </Section>
  );
}
