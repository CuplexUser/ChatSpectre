import { useMemo, useState } from "react";
import Alert from "@mui/material/Alert";
import Box from "@mui/material/Box";
import Button from "@mui/material/Button";
import Chip from "@mui/material/Chip";
import Dialog from "@mui/material/Dialog";
import DialogActions from "@mui/material/DialogActions";
import DialogContent from "@mui/material/DialogContent";
import DialogTitle from "@mui/material/DialogTitle";
import FormControlLabel from "@mui/material/FormControlLabel";
import Link from "@mui/material/Link";
import Stack from "@mui/material/Stack";
import Switch from "@mui/material/Switch";
import TextField from "@mui/material/TextField";
import ToggleButton from "@mui/material/ToggleButton";
import ToggleButtonGroup from "@mui/material/ToggleButtonGroup";
import Tooltip from "@mui/material/Tooltip";
import Typography from "@mui/material/Typography";
import OpenInNewIcon from "@mui/icons-material/OpenInNew";
import { LineChart } from "@mui/x-charts/LineChart";
import { BarChart } from "@mui/x-charts/BarChart";
import { ChartsReferenceLine } from "@mui/x-charts/ChartsReferenceLine";
import { DataGrid, type GridColDef, type GridPaginationModel } from "@mui/x-data-grid";
import { ColumnsButton, useFitColumns, type Priorities } from "../components/FitColumns";
import { Link as RouterLink, useParams } from "react-router";
import {
  useAddChapter,
  useChaptersFromDescription,
  useDeleteChapter,
  usePeriEvent,
  useRecord,
  useStats,
  useStopRecording,
  useStream,
  useStreamMessages,
  useTimeline,
} from "../api/client";
import type { StreamMessage } from "../api/types";
import { Disclaimer, LiveChip, Loading, PageHeader, QueryError, RecordChip, ScoreChip, Section, StatTile } from "../components/common";
import { fmtDate, fmtNum, fmtOffset, ytWatch } from "../lib/format";
import { useViz } from "../modeContext";
import { ChatText } from "../components/ChatText";

export function StreamDetailPage() {
  const { videoId = "" } = useParams();
  const stream = useStream(videoId);
  const stats = useStats();
  const record = useRecord();
  const stop = useStopRecording();

  if (stream.isPending) return <Loading />;
  if (stream.error) return <QueryError error={stream.error} />;
  const s = stream.data;
  const active = ["queued", "recording", "stopping"].includes(s.record_state);
  const flagScore = stats.data?.flag_score ?? 2.5;

  return (
    <>
      <PageHeader
        title={s.title ?? videoId}
        subtitle={
          <Stack direction="row" component="span" sx={{ gap: 1, alignItems: "center", flexWrap: "wrap" }}>
            <span>{s.channel_title}</span>
            <span>·</span>
            <span>{fmtDate(s.actual_start ?? s.scheduled_start)}</span>
            <LiveChip status={s.live_status} />
            <RecordChip state={s.record_state} error={s.record_error} mode={s.record_mode} />
          </Stack>
        }
        actions={
          <>
            <Button variant="outlined" startIcon={<OpenInNewIcon />} href={ytWatch(videoId)} target="_blank" rel="noreferrer">
              YouTube
            </Button>
            {active ? (
              <Button variant="contained" color="warning" onClick={() => stop.mutate(videoId)}>
                Stop recording
              </Button>
            ) : s.live_status === "unavailable" ? null : (
              <Button variant="contained" onClick={() => record.mutate(videoId)}>
                {s.live_status === "upcoming" || s.live_status === "live" ? "Record" : "Fetch replay"}
              </Button>
            )}
          </>
        }
      />
      {s.live_status === "upcoming" && (
        <Alert severity="info" sx={{ mb: 2 }}>
          {active
            ? "Recording the chat in the waiting room. It carries on into the stream once that starts."
            : "Chat opens before the stream starts. Press Record to capture it from now on."}
          {s.scheduled_start && ` Until then, times count from the scheduled start (${fmtDate(s.scheduled_start)}).`}
        </Alert>
      )}
      {s.record_mode === "replay" && (
        <Alert severity="info" sx={{ mb: 2 }}>
          Fetched as a replay, so messages that moderators deleted are missing and deletions can't be counted.
        </Alert>
      )}

      <Box sx={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(160px, 1fr))", gap: 2, mb: 3 }}>
        <StatTile label="Messages" value={fmtNum(s.msg_count)} />
        <StatTile label="Accounts" value={fmtNum(s.n_authors)} />
        <StatTile
          label="Flagged accounts"
          value={
            <Link component={RouterLink} to={`/accounts?video=${videoId}&flagged=1`} underline="hover" color="inherit">
              {fmtNum(s.n_flagged_authors)}
            </Link>
          }
          hint="from the latest analysis run"
        />
        <StatTile label="Moderator actions" value={fmtNum(s.n_mod_events)} hint="deletions and bans seen live" />
        <StatTile label="Chat span" value={s.duration_ms !== null && s.duration_ms >= 0 ? fmtOffset(s.duration_ms) : "–"} />
      </Box>

      <TimelineSection videoId={videoId} />
      <PeriEventSection videoId={videoId} />
      <MessagesSection
        videoId={videoId}
        flagScore={flagScore}
        live={s.live_status === "live"}
        recording={s.record_state === "recording"}
      />
    </>
  );
}

function TimelineSection({ videoId }: { videoId: string }) {
  const viz = useViz();
  const [bucketS, setBucketS] = useState(60);
  const timeline = useTimeline(videoId, bucketS);
  const stream = useStream(videoId);
  const addChapter = useAddChapter(videoId);
  const deleteChapter = useDeleteChapter(videoId);
  const fromDescription = useChaptersFromDescription(videoId);
  const [pending, setPending] = useState<number | null>(null);
  const [label, setLabel] = useState("");

  const buckets = timeline.data?.buckets ?? [];
  const chapters = stream.data?.chapters ?? [];
  const x = buckets.map((b) => b.t_ms / 60000);

  return (
    <Section
      title="Messages over time"
      actions={
        <ToggleButtonGroup size="small" exclusive value={bucketS} onChange={(_, v) => v && setBucketS(v)}>
          <ToggleButton value={30}>30 s</ToggleButton>
          <ToggleButton value={60}>1 min</ToggleButton>
          <ToggleButton value={300}>5 min</ToggleButton>
        </ToggleButtonGroup>
      }
    >
      <Typography variant="body2" sx={{ color: "text.secondary", mb: 1 }}>
        Click the chart to mark a topic change at that point. Topic marks feed the join-timing analysis.
      </Typography>
      {buckets.length === 0 ? (
        <Typography variant="body2" sx={{ color: "text.secondary", py: 4, textAlign: "center" }}>
          No messages recorded yet.
        </Typography>
      ) : (
        <Box sx={{ height: 300, cursor: "crosshair" }}>
          <LineChart
            skipAnimation
            xAxis={[
              {
                data: x,
                scaleType: "linear",
                valueFormatter: (v: number) => fmtOffset(v * 60000),
                label: "Stream time",
              },
            ]}
            yAxis={[{ label: `Messages per ${bucketS < 60 ? `${bucketS} s` : `${bucketS / 60} min`}`, width: 60 }]}
            series={[
              { id: "total", label: "All messages", data: buckets.map((b) => b.total), color: viz.series1, showMark: false },
              { id: "flagged", label: "From flagged accounts", data: buckets.map((b) => b.flagged), color: viz.series2, showMark: false },
            ]}
            grid={{ horizontal: true }}
            onAxisClick={(_, d) => {
              if (d && typeof d.axisValue === "number") {
                setPending(Math.round(d.axisValue * 60000));
                setLabel("");
              }
            }}
            margin={{ right: 24 }}
          >
            {chapters.map((c) => (
              <ChartsReferenceLine
                key={c.id}
                x={c.start_ms / 60000}
                label={c.label.length > 18 ? `${c.label.slice(0, 17)}…` : c.label}
                labelAlign="start"
                lineStyle={{ stroke: viz.ink2, strokeDasharray: "4 3" }}
                labelStyle={{ fontSize: 11, fill: viz.ink2 }}
              />
            ))}
          </LineChart>
        </Box>
      )}

      <Stack direction="row" sx={{ alignItems: "center", gap: 1, flexWrap: "wrap", mt: 2 }}>
        <Typography variant="subtitle2" sx={{ mr: 1 }}>
          Topic marks
        </Typography>
        {chapters.length === 0 && (
          <Typography variant="body2" sx={{ color: "text.secondary" }}>
            none yet
          </Typography>
        )}
        {chapters.map((c) => (
          <Chip
            key={c.id}
            size="small"
            variant="outlined"
            label={`${fmtOffset(c.start_ms)} ${c.label}`}
            onDelete={() => deleteChapter.mutate(c.id)}
          />
        ))}
        <Box sx={{ flex: 1 }} />
        <Button
          size="small"
          disabled={!stream.data?.description_chapters || fromDescription.isPending}
          onClick={() => fromDescription.mutate()}
        >
          Import from description ({stream.data?.description_chapters ?? 0} found)
        </Button>
      </Stack>

      <Dialog open={pending !== null} onClose={() => setPending(null)} maxWidth="xs" fullWidth>
        <DialogTitle>Mark topic at {fmtOffset(pending)}</DialogTitle>
        <DialogContent>
          <TextField
            autoFocus
            fullWidth
            margin="dense"
            label="What starts here?"
            value={label}
            onChange={(e) => setLabel(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === "Enter" && pending !== null) {
                addChapter.mutate({ start_ms: pending, label: label || "Mark" });
                setPending(null);
              }
            }}
          />
        </DialogContent>
        <DialogActions>
          <Button onClick={() => setPending(null)}>Cancel</Button>
          <Button
            variant="contained"
            onClick={() => {
              if (pending !== null) addChapter.mutate({ start_ms: pending, label: label || "Mark" });
              setPending(null);
            }}
          >
            Add mark
          </Button>
        </DialogActions>
      </Dialog>
    </Section>
  );
}

function PeriEventSection({ videoId }: { videoId: string }) {
  const viz = useViz();
  const peri = usePeriEvent(videoId);
  const d = peri.data;
  const labels = useMemo(() => (d ? d.bin_ms.map((b) => (b >= 0 ? `+${fmtOffset(b)}` : fmtOffset(b))) : []), [d]);

  return (
    <Section title="Joins and leaves around topic marks">
      <Typography variant="body2" sx={{ color: "text.secondary", mb: 1 }}>
        Accounts whose first message (join) or last message (leave) falls near each topic mark, summed over{" "}
        {d?.chapters_used ?? 0} marks. Marks in the first two minutes are skipped, because everyone arrives then. A spike just
        after 0:00 means accounts show up when the topic changes.
      </Typography>
      {!d || d.chapters_used === 0 ? (
        <Typography variant="body2" sx={{ color: "text.secondary", py: 3, textAlign: "center" }}>
          Add topic marks to see this chart.
        </Typography>
      ) : (
        <Box sx={{ height: 260 }}>
          <BarChart
            skipAnimation
            xAxis={[{ data: labels, scaleType: "band", label: "Time from topic mark", tickLabelStyle: { fontSize: 10 } }]}
            yAxis={[{ label: "Accounts", width: 50 }]}
            series={[
              { id: "joins", label: "Joins (first message)", data: d.joins, color: viz.series1 },
              { id: "leaves", label: "Leaves (last message)", data: d.leaves, color: viz.series2 },
            ]}
            grid={{ horizontal: true }}
            borderRadius={4}
          />
        </Box>
      )}
    </Section>
  );
}

// Which chat log columns stay when the table is narrow: 0 always, then lowest first.
const LOG_PRIORITIES: Priorities = { offset_ms: 0, display_name: 0, raw_text: 0, score: 1 };

function MessagesSection({
  videoId,
  flagScore,
  live,
  recording,
}: {
  videoId: string;
  flagScore: number;
  live: boolean;
  recording: boolean;
}) {
  const [flaggedOnly, setFlaggedOnly] = useState(false);
  // A live chat reads like a feed, newest on top; a finished one reads from the start.
  const [order, setOrder] = useState<"asc" | "desc">(live || recording ? "desc" : "asc");
  const [pagination, setPagination] = useState<GridPaginationModel>({ page: 0, pageSize: 100 });
  // Newest first, each refresh pushes the rows down, so it waits while the reader is past page 1.
  const paused = recording && order === "desc" && pagination.page > 0;
  const messages = useStreamMessages(videoId, flaggedOnly, order, recording && !paused);
  const toFirstPage = () => setPagination((p) => ({ ...p, page: 0 }));
  const onPaginationChange = (model: GridPaginationModel) => {
    if (paused && model.page === 0) void messages.refetch(); // catch up at once rather than at the next tick
    setPagination(model);
  };

  const columns: GridColDef<StreamMessage>[] = [
    {
      field: "offset_ms",
      headerName: "Time",
      width: 90,
      renderCell: ({ row }) => (
        <Link href={ytWatch(videoId, row.offset_ms)} target="_blank" rel="noreferrer" sx={{ fontVariantNumeric: "tabular-nums" }}>
          {fmtOffset(row.offset_ms)}
        </Link>
      ),
    },
    {
      field: "display_name",
      headerName: "Account",
      width: 200,
      renderCell: ({ row }) => (
        <Link component={RouterLink} to={`/accounts/${row.author_id}`} noWrap>
          {row.display_name || row.author_id}
        </Link>
      ),
    },
    {
      field: "score",
      headerName: "Score",
      width: 90,
      renderCell: ({ row }) => <ScoreChip score={row.score} flagScore={flagScore} />,
    },
    {
      field: "raw_text",
      headerName: "Message",
      flex: 1,
      minWidth: 300,
      renderCell: ({ row }) => (
        <Box component="span" sx={{ textDecoration: row.deleted ? "line-through" : undefined }} title={row.deleted ? "Deleted by a moderator" : undefined}>
          {row.msg_type !== "text" && <Chip size="small" label={row.msg_type} sx={{ mr: 1 }} />}
          <ChatText text={row.raw_text} />
        </Box>
      ),
    },
  ];
  // The log scrolls inside a fixed height, so leave room for its vertical scrollbar.
  const fit = useFitColumns(columns, LOG_PRIORITIES, "cs-chat-log-columns", 16);

  return (
    <Section
      title="Chat log"
      actions={
        <Stack direction="row" sx={{ alignItems: "center", gap: 1 }}>
          {fit.needed && <ColumnsButton fit={fit} />}
          {paused && (
            <Tooltip title="New messages would push these rows down, so the log stops refreshing while you read past page 1">
              <Chip
                size="small"
                color="warning"
                variant="outlined"
                label="Refresh paused · back to newest"
                onClick={() => onPaginationChange({ ...pagination, page: 0 })}
              />
            </Tooltip>
          )}
          <ToggleButtonGroup size="small" exclusive value={order} onChange={(_, v) => {
              if (v) {
                setOrder(v);
                toFirstPage();
              }
            }}>
            <ToggleButton value="desc">Newest first</ToggleButton>
            <ToggleButton value="asc">Oldest first</ToggleButton>
          </ToggleButtonGroup>
          <FormControlLabel
            control={<Switch size="small" checked={flaggedOnly} onChange={(_, v) => {
                  setFlaggedOnly(v);
                  toFirstPage();
                }} />}
            label="Flagged accounts only"
          />
        </Stack>
      }
    >
      <Box ref={fit.ref} sx={{ height: 560 }}>
        <DataGrid
          rows={messages.data ?? []}
          columns={columns}
          columnVisibilityModel={fit.model}
          onColumnVisibilityModelChange={fit.onModelChange}
          getRowId={(r) => r.message_id}
          loading={messages.isPending}
          paginationModel={pagination}
          onPaginationModelChange={onPaginationChange}
          density="compact"
          disableRowSelectionOnClick
          hideFooterSelectedRowCount
          getRowClassName={({ row }) => (row.score !== null && row.score >= flagScore ? "flagged" : "")}
          sx={(theme) => ({
            "& .flagged": { bgcolor: `color-mix(in srgb, ${theme.palette.secondary.main} 10%, transparent)` },
          })}
        />
      </Box>
      <Typography variant="caption" sx={{ color: "text.secondary", display: "block", mt: 1 }}>
        Shows the {order === "desc" ? "newest" : "first"} 5,000 messages
        {recording ? ", refreshed every 5 seconds while recording (paused past page 1 when newest is first)" : ""}. Struck-through messages were deleted by a
        moderator.
      </Typography>
      <Disclaimer />
    </Section>
  );
}
