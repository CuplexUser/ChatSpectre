import { useState } from "react";
import Button from "@mui/material/Button";
import FormControl from "@mui/material/FormControl";
import InputLabel from "@mui/material/InputLabel";
import Link from "@mui/material/Link";
import MenuItem from "@mui/material/MenuItem";
import Select from "@mui/material/Select";
import Stack from "@mui/material/Stack";
import ToggleButton from "@mui/material/ToggleButton";
import ToggleButtonGroup from "@mui/material/ToggleButtonGroup";
import Tooltip from "@mui/material/Tooltip";
import Typography from "@mui/material/Typography";
import HistoryIcon from "@mui/icons-material/History";
import { DataGrid, type GridColDef } from "@mui/x-data-grid";
import { ColumnsButton, useFitColumns, type Priorities } from "../components/FitColumns";
import { Link as RouterLink, useSearchParams } from "react-router";
import { olderStreamsLoaded, useBackfillChannel, useChannels, useRecord, useStopRecording, useStreams } from "../api/client";
import type { Stream } from "../api/types";
import { LiveChip, PageHeader, QueryError, RecordChip, Section } from "../components/common";
import { fmtDate, fmtNum } from "../lib/format";

// Which columns stay when the table is narrow: 0 always, then lowest first.
const PRIORITIES: Priorities = { title: 0, action: 0, live_status: 1, record_state: 2, msg_count: 3, start: 4 };

export function StreamsPage() {
  const [params, setParams] = useSearchParams();
  const channelId = params.get("channel") ?? "";
  const status = params.get("status") ?? "";
  const channels = useChannels();
  const streams = useStreams({ channel_id: channelId || undefined, status: status || undefined });
  const record = useRecord();
  const stop = useStopRecording();
  const backfill = useBackfillChannel();
  const [loadingOlder, setLoadingOlder] = useState(false);
  // The selected channel, or every tracked channel that still has older streams to load.
  const olderTargets = (channels.data ?? []).filter(
    (c) => (channelId ? c.channel_id === channelId : c.tracked) && !olderStreamsLoaded(c),
  );
  const loadOlder = () => {
    for (const c of olderTargets) backfill.mutate({ channelId: c.channel_id, pages: 1 });
    setLoadingOlder(true);
    window.setTimeout(() => setLoadingOlder(false), 15000);
  };

  const update = (key: string, value: string) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    setParams(next, { replace: true });
  };

  const columns: GridColDef<Stream>[] = [
    {
      field: "title",
      headerName: "Stream",
      flex: 1,
      minWidth: 260,
      renderCell: ({ row }) => (
        <Stack sx={{ justifyContent: "center", height: "100%", minWidth: 0 }}>
          <Link component={RouterLink} to={`/streams/${row.video_id}`} noWrap sx={{ fontWeight: 600 }}>
            {row.title ?? row.video_id}
          </Link>
          <Typography variant="caption" noWrap sx={{ color: "text.secondary" }}>
            {row.channel_title}
          </Typography>
        </Stack>
      ),
    },
    {
      field: "live_status",
      headerName: "Status",
      width: 115,
      renderCell: ({ row }) => <LiveChip status={row.live_status} />,
    },
    {
      field: "start",
      headerName: "Start",
      width: 175,
      valueGetter: (_v, row) => row.actual_start ?? row.scheduled_start ?? row.published_at,
      valueFormatter: (v: string | null) => fmtDate(v),
    },
    {
      field: "record_state",
      headerName: "Recording",
      width: 165,
      renderCell: ({ row }) => <RecordChip state={row.record_state} error={row.record_error} mode={row.record_mode} />,
    },
    {
      field: "msg_count",
      headerName: "Messages",
      width: 105,
      type: "number",
      valueFormatter: (v: number) => fmtNum(v),
    },
    {
      field: "action",
      headerName: "",
      width: 120,
      sortable: false,
      renderCell: ({ row }) => {
        const active = ["queued", "recording", "stopping"].includes(row.record_state);
        if (active)
          return (
            <Button size="small" color="warning" onClick={() => stop.mutate(row.video_id)} disabled={row.record_state === "stopping"}>
              Stop
            </Button>
          );
        if (row.live_status === "unavailable") return null;
        const label =
          row.live_status === "upcoming" || row.live_status === "live" ? "Record" : row.msg_count ? "Re-fetch" : "Fetch replay";
        return (
          <Button size="small" onClick={() => record.mutate(row.video_id)}>
            {label}
          </Button>
        );
      },
    },
  ];
  const fit = useFitColumns(columns, PRIORITIES, "cs-streams-columns");

  return (
    <>
      <PageHeader
        title="Streams"
        subtitle="Pick the streams to record. Upcoming streams are captured from the moment their chat opens, and live ones as they run, so you also see messages that moderators delete later. Finished streams are fetched as replays, which no longer contain deleted messages. Channels you no longer watch only list what you recorded."
        actions={
          <Tooltip
            title={
              olderTargets.length
                ? `Fetch the next 50 past streams for ${channelId ? "this channel" : `${olderTargets.length} channel${olderTargets.length > 1 ? "s" : ""}`} (2 API quota units each). The worker must be running.`
                : "All older streams are loaded"
            }
          >
            <span>
              <Button variant="outlined" startIcon={<HistoryIcon />} disabled={!olderTargets.length || loadingOlder} onClick={loadOlder}>
                {loadingOlder ? "Loading older streams…" : "Load older streams"}
              </Button>
            </span>
          </Tooltip>
        }
      />
      <Stack direction={{ xs: "column", md: "row" }} spacing={2} sx={{ mb: 2 }}>
        <FormControl size="small" sx={{ minWidth: 260 }}>
          <InputLabel id="channel-filter">Channel</InputLabel>
          <Select labelId="channel-filter" label="Channel" value={channelId} onChange={(e) => update("channel", e.target.value)}>
            <MenuItem value="">All channels</MenuItem>
            {(channels.data ?? []).map((c) => (
              <MenuItem key={c.channel_id} value={c.channel_id}>
                {c.title}
                {c.tracked ? "" : " (not watched)"}
              </MenuItem>
            ))}
          </Select>
        </FormControl>
        <ToggleButtonGroup size="small" exclusive value={status} onChange={(_, v) => update("status", v ?? "")}>
          <ToggleButton value="">All</ToggleButton>
          <ToggleButton value="live">Live</ToggleButton>
          <ToggleButton value="upcoming">Upcoming</ToggleButton>
          <ToggleButton value="completed">Past</ToggleButton>
        </ToggleButtonGroup>
        <Stack sx={{ flex: 1, alignItems: { md: "flex-end" }, justifyContent: "center" }}>
          <ColumnsButton fit={fit} />
        </Stack>
      </Stack>
      {streams.error ? (
        <QueryError error={streams.error} />
      ) : (
        <Section pad={false}>
          <div ref={fit.ref}>
            <DataGrid
              rows={streams.data ?? []}
              columns={columns}
              columnVisibilityModel={fit.model}
              onColumnVisibilityModelChange={fit.onModelChange}
              getRowId={(r) => r.video_id}
              loading={streams.isPending}
              rowHeight={56}
              disableRowSelectionOnClick
              initialState={{ pagination: { paginationModel: { pageSize: 25 } } }}
              pageSizeOptions={[25, 50, 100]}
              autoHeight
              localeText={{ noRowsLabel: "No streams yet. Add a channel, or load older uploads from the Channels page." }}
              sx={{ border: 0 }}
            />
          </div>
        </Section>
      )}
    </>
  );
}
