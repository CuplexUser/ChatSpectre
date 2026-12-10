import { useState } from "react";
import Alert from "@mui/material/Alert";
import Button from "@mui/material/Button";
import Chip from "@mui/material/Chip";
import Link from "@mui/material/Link";
import Stack from "@mui/material/Stack";
import Table from "@mui/material/Table";
import TableBody from "@mui/material/TableBody";
import TableCell from "@mui/material/TableCell";
import TableHead from "@mui/material/TableHead";
import TableRow from "@mui/material/TableRow";
import Tooltip from "@mui/material/Tooltip";
import Typography from "@mui/material/Typography";
import { Link as RouterLink } from "react-router";
import { useRuns, useRunSettings, useStartRun, useStats } from "../api/client";
import type { ChangedSetting } from "../api/types";
import { PageHeader, RULE_LABELS, Section } from "../components/common";
import { fmtDate, fmtNum } from "../lib/format";
import { countOverrides, loadOverrides } from "../lib/tuning";

const settingName = (s: ChangedSetting) => (s.rule ? `Weight of ${RULE_LABELS[s.rule] ?? s.rule}` : s.label);

const settingText = (s: ChangedSetting) =>
  s.rule && s.value === 0 ? `${settingName(s)}: off (default ${s.default})` : `${settingName(s)}: ${s.value} (default ${s.default})`;

export function RunsPage() {
  const runs = useRuns();
  const start = useStartRun();
  const stats = useStats();
  const settings = useRunSettings(runs.data?.find((r) => r.status === "done")?.run_id);
  const [unsaved] = useState(() => countOverrides(loadOverrides()));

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
          <Button variant="contained" disabled={start.isPending || running} onClick={() => start.mutate(undefined)}>
            {running ? "Run in progress…" : "Start analysis"}
          </Button>
        }
      >
        {settings.data && (
          <>
            <Typography variant="body2">
              {settings.data.run_id ? `Keeps the settings of run #${settings.data.run_id}` : "Uses the default settings"}
              {settings.data.run_id && !settings.data.changed.length ? ", which are all at their defaults" : ""}. To change
              them, start the run from the{" "}
              <Link component={RouterLink} to="/tuning">
                Tuning
              </Link>{" "}
              page.
            </Typography>
            {settings.data.changed.length > 0 && (
              <Stack direction="row" sx={{ flexWrap: "wrap", gap: 0.75, mt: 1.5, alignItems: "center" }}>
                <Typography variant="body2" sx={{ color: "text.secondary" }}>
                  Changed from the defaults:
                </Typography>
                {settings.data.changed.map((c) => (
                  <Chip key={c.key} size="small" variant="outlined" label={settingText(c)} />
                ))}
              </Stack>
            )}
          </>
        )}
        {unsaved > 0 && (
          <Alert severity="info" sx={{ mt: 2 }}>
            {unsaved === 1 ? "A change" : `${unsaved} changes`} you made on the{" "}
            <Link component={RouterLink} to="/tuning">
              Tuning
            </Link>{" "}
            page will not be used here. To use {unsaved === 1 ? "it" : "them"}, start the run from that page.
          </Alert>
        )}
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
              <TableCell>Settings</TableCell>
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
                <TableCell sx={{ whiteSpace: "nowrap" }}>
                  {r.changed.length ? (
                    <Tooltip title={<span style={{ whiteSpace: "pre-line" }}>{r.changed.map(settingText).join("\n")}</span>}>
                      <Chip size="small" variant="outlined" label={`${r.changed.length} changed`} />
                    </Tooltip>
                  ) : (
                    "defaults"
                  )}
                </TableCell>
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
                <TableCell colSpan={9} sx={{ color: "text.secondary", textAlign: "center", py: 4 }}>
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
