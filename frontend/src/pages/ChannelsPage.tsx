import { useState } from "react";
import Alert from "@mui/material/Alert";
import Avatar from "@mui/material/Avatar";
import Button from "@mui/material/Button";
import IconButton from "@mui/material/IconButton";
import Link from "@mui/material/Link";
import Stack from "@mui/material/Stack";
import Switch from "@mui/material/Switch";
import TextField from "@mui/material/TextField";
import Tooltip from "@mui/material/Tooltip";
import Typography from "@mui/material/Typography";
import RefreshIcon from "@mui/icons-material/Refresh";
import HistoryIcon from "@mui/icons-material/History";
import DeleteOutlineIcon from "@mui/icons-material/DeleteOutlined";
import OpenInNewIcon from "@mui/icons-material/OpenInNew";
import { DataGrid, type GridColDef } from "@mui/x-data-grid";
import { ColumnsButton, useFitColumns, type Priorities } from "../components/FitColumns";
import { Link as RouterLink } from "react-router";
import {
  useAddChannel,
  olderStreamsLoaded,
  useBackfillChannel,
  useChannels,
  useDeleteChannel,
  useRefreshChannel,
  useSetTracked,
} from "../api/client";
import type { Channel } from "../api/types";
import { PageHeader, QueryError, Section } from "../components/common";
import { fmtAgo, fmtNum, ytChannel } from "../lib/format";

// Which columns stay when the table is narrow: 0 always, then lowest first.
const PRIORITIES: Priorities = { title: 0, tracked: 0, actions: 0, n_messages: 1, n_streams: 2, n_live: 3, last_polled_at: 4, n_recorded: 5, n_upcoming: 6 };

export function ChannelsPage() {
  const channels = useChannels();
  const add = useAddChannel();
  const setTracked = useSetTracked();
  const refresh = useRefreshChannel();
  const backfill = useBackfillChannel();
  const del = useDeleteChannel();
  const [value, setValue] = useState("");

  const submit = (e: React.FormEvent) => {
    e.preventDefault();
    if (!value.trim()) return;
    add.mutate(value.trim(), { onSuccess: () => setValue("") });
  };

  const columns: GridColDef<Channel>[] = [
    {
      field: "title",
      headerName: "Channel",
      flex: 1,
      minWidth: 240,
      renderCell: ({ row }) => (
        <Stack direction="row" sx={{ alignItems: "center", gap: 1.5, height: "100%" }}>
          <Avatar src={row.thumbnail_url ?? undefined} sx={{ width: 28, height: 28 }}>
            {row.title?.[0]}
          </Avatar>
          <Stack sx={{ minWidth: 0 }}>
            <Link component={RouterLink} to={`/streams?channel=${row.channel_id}`} sx={{ fontWeight: 600, lineHeight: 1.3 }}>
              {row.title}
            </Link>
            <Typography variant="caption" sx={{ color: "text.secondary", lineHeight: 1.3 }}>
              {row.handle}
            </Typography>
          </Stack>
        </Stack>
      ),
    },
    { field: "n_live", headerName: "Live", width: 70, type: "number" },
    { field: "n_upcoming", headerName: "Upcoming", width: 95, type: "number" },
    { field: "n_streams", headerName: "Streams", width: 90, type: "number" },
    { field: "n_recorded", headerName: "Recorded", width: 95, type: "number" },
    {
      field: "n_messages",
      headerName: "Messages",
      width: 110,
      type: "number",
      valueFormatter: (v: number) => fmtNum(v),
    },
    {
      field: "last_polled_at",
      headerName: "Last checked",
      width: 130,
      valueFormatter: (v: string | null) => fmtAgo(v),
    },
    {
      field: "tracked",
      headerName: "Watch",
      width: 80,
      renderCell: ({ row }) => (
        <Tooltip title={row.tracked ? "Polled for new streams" : "Not polled"}>
          <Switch
            size="small"
            checked={!!row.tracked}
            onChange={(_, checked) => setTracked.mutate({ channelId: row.channel_id, tracked: checked })}
          />
        </Tooltip>
      ),
    },
    {
      field: "actions",
      headerName: "",
      width: 160,
      sortable: false,
      renderCell: ({ row }) => (
        <Stack direction="row" sx={{ alignItems: "center", height: "100%" }}>
          <Tooltip title="Check for new streams now">
            <IconButton size="small" onClick={() => refresh.mutate(row.channel_id)}>
              <RefreshIcon fontSize="small" />
            </IconButton>
          </Tooltip>
          <Tooltip title={olderStreamsLoaded(row) ? "All older streams loaded" : "Load 50 older streams"}>
            <span>
              <IconButton
                size="small"
                disabled={olderStreamsLoaded(row)}
                onClick={() => backfill.mutate({ channelId: row.channel_id, pages: 1 })}
              >
                <HistoryIcon fontSize="small" />
              </IconButton>
            </span>
          </Tooltip>
          <Tooltip title="Open on YouTube">
            <IconButton size="small" component="a" href={ytChannel(row.channel_id)} target="_blank" rel="noreferrer">
              <OpenInNewIcon fontSize="small" />
            </IconButton>
          </Tooltip>
          <Tooltip title="Remove channel and all its data">
            <IconButton
              size="small"
              onClick={() => {
                if (confirm(`Remove ${row.title} and all of its recorded chat? This cannot be undone.`)) del.mutate(row.channel_id);
              }}
            >
              <DeleteOutlineIcon fontSize="small" />
            </IconButton>
          </Tooltip>
        </Stack>
      ),
    },
  ];
  const fit = useFitColumns(columns, PRIORITIES, "cs-channels-columns");

  return (
    <>
      <PageHeader
        title="Channels"
        subtitle="Watched channels are checked for new streams every few minutes through the RSS feed and the Data API."
      />
      <Section title="Add a channel">
        <Stack component="form" direction={{ xs: "column", sm: "row" }} spacing={1.5} onSubmit={submit}>
          <TextField
            size="small"
            label="@handle, channel URL or channel ID"
            value={value}
            onChange={(e) => setValue(e.target.value)}
            sx={{ flex: 1 }}
          />
          <Button type="submit" variant="contained" disabled={add.isPending || !value.trim()}>
            {add.isPending ? "Adding…" : "Add channel"}
          </Button>
        </Stack>
        {add.error && (
          <Alert severity="error" sx={{ mt: 2 }}>
            {add.error.message}
          </Alert>
        )}
        {(del.error || setTracked.error) && (
          <Alert severity="error" sx={{ mt: 2 }}>
            {(del.error ?? setTracked.error)?.message}
          </Alert>
        )}
      </Section>
      {channels.error ? (
        <QueryError error={channels.error} />
      ) : (
        <Section pad={false} actions={fit.needed ? <ColumnsButton fit={fit} /> : undefined}>
          <div ref={fit.ref}>
            <DataGrid
              rows={channels.data ?? []}
              columns={columns}
              columnVisibilityModel={fit.model}
              onColumnVisibilityModelChange={fit.onModelChange}
              getRowId={(r) => r.channel_id}
              loading={channels.isPending}
              rowHeight={56}
              disableRowSelectionOnClick
              autoHeight
              hideFooter={(channels.data?.length ?? 0) <= 100}
              sx={{ border: 0 }}
            />
          </div>
        </Section>
      )}
    </>
  );
}
