import { useEffect, useState } from "react";
import Alert from "@mui/material/Alert";
import Box from "@mui/material/Box";
import Button from "@mui/material/Button";
import Chip from "@mui/material/Chip";
import Table from "@mui/material/Table";
import TableBody from "@mui/material/TableBody";
import TableCell from "@mui/material/TableCell";
import TableHead from "@mui/material/TableHead";
import TableRow from "@mui/material/TableRow";
import TextField from "@mui/material/TextField";
import Tooltip from "@mui/material/Tooltip";
import Typography from "@mui/material/Typography";
import { useDefaultParams, useRuns, useStartRun, useStats } from "../api/client";
import { PageHeader, Section } from "../components/common";
import { fmtDate, fmtNum } from "../lib/format";

const FIELDS: { key: string; label: string; help: string; step?: number }[] = [
  { key: "similarity_threshold", label: "Paraphrase similarity", help: "Cosine similarity (0–1) two messages need to count as rewordings of each other", step: 0.01 },
  { key: "min_cluster_authors", label: "Min. accounts per cluster", help: "A cluster needs at least this many different accounts" },
  { key: "min_tokens", label: "Min. words per message", help: "Shorter messages (\"lol\", \"hi\") are not clustered" },
  { key: "regular_iat_cv", label: "Regular-timing CV", help: "Gaps between messages with a CV below this count as scripted-looking", step: 0.01 },
  { key: "min_msgs_for_iat", label: "Min. messages for timing", help: "Accounts need this many messages before the timing rule applies" },
  { key: "burst_threshold", label: "Burst size", help: "This many messages within the burst window counts as a burst" },
  { key: "young_account_days", label: "Young account (days)", help: "Accounts younger than this when first seen" },
  { key: "topic_join_window_s", label: "Topic join window (s)", help: "A first message this soon after a topic mark counts as a topic-triggered join" },
  { key: "topic_join_ratio_threshold", label: "Topic join ratio", help: "Observed / expected topic joins needed to flag", step: 0.5 },
  { key: "min_channels_overlap", label: "Cross-channel minimum", help: "Seen on at least this many channels" },
  { key: "flag_score", label: "Flag score", help: "Accounts at or above this score are flagged. This only affects the run summary; the dashboard uses the server default.", step: 0.5 },
];

export function RunsPage() {
  const runs = useRuns();
  const defaults = useDefaultParams();
  const start = useStartRun();
  const stats = useStats();
  const [params, setParams] = useState<Record<string, number>>({});

  useEffect(() => {
    if (defaults.data && Object.keys(params).length === 0) setParams(defaults.data);
  }, [defaults.data, params]);

  const running = runs.data?.some((r) => r.status === "running");

  return (
    <>
      <PageHeader
        title="Analysis runs"
        subtitle="Each run embeds any new messages, rebuilds the paraphrase clusters and features, and scores every account. The dashboard always shows the latest finished run."
      />
      {stats.data && !stats.data.worker_alive && (
        <Alert severity="warning" sx={{ mb: 2 }}>
          Runs are executed by the worker, which is not running.
        </Alert>
      )}
      <Section
        title="New run"
        actions={
          <>
            <Button onClick={() => defaults.data && setParams(defaults.data)}>Reset</Button>
            <Button variant="contained" disabled={start.isPending || running} onClick={() => start.mutate(params)}>
              {running ? "Run in progress…" : "Start analysis"}
            </Button>
          </>
        }
      >
        <Box sx={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(220px, 1fr))", gap: 2 }}>
          {FIELDS.map((f) => (
            <Tooltip key={f.key} title={f.help} placement="top">
              <TextField
                size="small"
                type="number"
                label={f.label}
                value={params[f.key] ?? ""}
                onChange={(e) => setParams((p) => ({ ...p, [f.key]: Number(e.target.value) }))}
                slotProps={{ htmlInput: { step: f.step ?? 1 } }}
              />
            </Tooltip>
          ))}
        </Box>
        <Typography variant="caption" sx={{ color: "text.secondary", display: "block", mt: 1.5 }}>
          The first run downloads the sentence model (about 90 MB). Embeddings are cached, so later runs only embed new text.
        </Typography>
        {start.error && (
          <Alert severity="error" sx={{ mt: 2 }}>
            {start.error.message}
          </Alert>
        )}
      </Section>

      <Section title="History" pad={false}>
        <Table size="small">
          <TableHead>
            <TableRow>
              <TableCell sx={{ pl: 2.5 }}>#</TableCell>
              <TableCell>Started</TableCell>
              <TableCell>Status</TableCell>
              <TableCell align="right">Messages</TableCell>
              <TableCell align="right">Accounts</TableCell>
              <TableCell align="right">Clusters</TableCell>
              <TableCell align="right">Flagged</TableCell>
              <TableCell>Notes</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {(runs.data ?? []).map((r) => (
              <TableRow key={r.run_id}>
                <TableCell sx={{ pl: 2.5 }}>{r.run_id}</TableCell>
                <TableCell>{fmtDate(r.started_at)}</TableCell>
                <TableCell>
                  <Chip
                    size="small"
                    variant="outlined"
                    color={r.status === "done" ? "success" : r.status === "error" ? "error" : "warning"}
                    label={r.status}
                  />
                </TableCell>
                <TableCell align="right">{fmtNum(r.summary?.messages)}</TableCell>
                <TableCell align="right">{fmtNum(r.summary?.authors)}</TableCell>
                <TableCell align="right">{fmtNum(r.summary?.clusters)}</TableCell>
                <TableCell align="right">{fmtNum(r.summary?.flagged)}</TableCell>
                <TableCell sx={{ color: r.error ? "error.main" : "text.secondary", maxWidth: 360, overflowWrap: "anywhere" }}>
                  {r.error ??
                    (r.summary
                      ? `${fmtNum(r.summary.texts_embedded)} new texts embedded · ${r.summary.streams_with_chapters} streams with topic marks`
                      : "")}
                </TableCell>
              </TableRow>
            ))}
            {runs.data?.length === 0 && (
              <TableRow>
                <TableCell colSpan={8} sx={{ color: "text.secondary", textAlign: "center", py: 4 }}>
                  No runs yet.
                </TableCell>
              </TableRow>
            )}
          </TableBody>
        </Table>
      </Section>
    </>
  );
}
