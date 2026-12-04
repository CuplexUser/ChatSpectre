import { useState } from "react";
import Chip from "@mui/material/Chip";
import FormControlLabel from "@mui/material/FormControlLabel";
import Link from "@mui/material/Link";
import Stack from "@mui/material/Stack";
import Switch from "@mui/material/Switch";
import TextField from "@mui/material/TextField";
import { DataGrid, type GridColDef, type GridPaginationModel, type GridSortModel } from "@mui/x-data-grid";
import { Link as RouterLink, useNavigate, useSearchParams } from "react-router";
import { useAuthors } from "../api/client";
import type { AuthorRow } from "../api/types";
import { Disclaimer, PageHeader, QueryError, ReasonChips, ScoreChip, Section } from "../components/common";
import { ColumnsButton, useFitColumns, type Priorities } from "../components/FitColumns";
import { fmtAge, fmtNum } from "../lib/format";

// Which columns stay when the table is narrow: 0 always, then lowest first.
const PRIORITIES: Priorities = {
  display_name: 0,
  score: 0,
  reasons: 0,
  msg_count: 1,
  fast_long_msgs: 2,
  replies_received: 3,
  account_age_days: 4,
  total_chars: 5,
  iat_cv: 6,
  channels_seen: 7,
  cluster_share: 8,
  burst_max: 9,
};

export function AccountsPage() {
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const videoId = params.get("video") ?? undefined;
  const flaggedOnly = params.get("flagged") === "1";
  const [search, setSearch] = useState("");
  const [pagination, setPagination] = useState<GridPaginationModel>({ page: 0, pageSize: 50 });
  const [sort, setSort] = useState<GridSortModel>([{ field: "score", sort: "desc" }]);

  const authors = useAuthors({
    flagged_only: flaggedOnly,
    search: search.trim() || undefined,
    video_id: videoId,
    sort: sort[0]?.field ?? "score",
    order: sort[0]?.sort ?? "desc",
    page: pagination.page,
    page_size: pagination.pageSize,
  });
  const flagScore = authors.data?.flag_score ?? 2.5;

  const setParam = (key: string, value: string | null) => {
    const next = new URLSearchParams(params);
    if (value) next.set(key, value);
    else next.delete(key);
    setParams(next, { replace: true });
    setPagination((p) => ({ ...p, page: 0 }));
  };

  const columns: GridColDef<AuthorRow>[] = [
    {
      field: "display_name",
      headerName: "Account",
      width: 200,
      sortable: false,
      renderCell: ({ row }) => (
        <Link component={RouterLink} to={`/accounts/${row.author_id}`} noWrap onClick={(e) => e.stopPropagation()}>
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
      field: "reasons",
      headerName: "Why",
      flex: 1,
      minWidth: 310,
      sortable: false,
      renderCell: ({ row }) => (
        <Stack sx={{ justifyContent: "center", height: "100%" }}>
          <ReasonChips reasons={row.reasons} max={2} nowrap />
        </Stack>
      ),
    },
    { field: "msg_count", headerName: "Msgs", width: 80, type: "number" },
    {
      field: "total_chars",
      headerName: "Chars",
      description: "Characters posted in total",
      width: 85,
      type: "number",
      valueFormatter: (v: number | null) => fmtNum(v),
    },
    {
      field: "replies_received",
      headerName: "Replies in/out",
      description: "Replies other accounts sent to this one (@mentions), and replies it sent to others",
      width: 120,
      type: "number",
      sortable: false,
      valueFormatter: (_: unknown, row: AuthorRow) =>
        row.replies_sent == null ? "–" : `${row.replies_received} / ${row.replies_sent}`,
    },
    {
      field: "fast_long_msgs",
      headerName: "Pasted",
      description: "Long messages that arrived faster than anyone can type since the account's previous message",
      width: 85,
      type: "number",
    },
    {
      field: "iat_cv",
      headerName: "Timing CV",
      description: "Spread of the gaps between messages divided by their mean. Close to 0 means clockwork-regular; people are usually around 1.",
      width: 100,
      type: "number",
      valueFormatter: (v: number | null) => fmtNum(v, 2),
    },
    {
      field: "account_age_days",
      headerName: "Account age",
      width: 115,
      type: "number",
      renderCell: ({ row }) =>
        row.missing ? <Chip size="small" color="warning" variant="outlined" label="gone" /> : fmtAge(row.account_age_days),
    },
    {
      field: "cluster_share",
      headerName: "In clusters",
      description: "Share of this account's messages that are reworded copies shared with other accounts",
      width: 100,
      type: "number",
      valueFormatter: (v: number) => `${Math.round((v ?? 0) * 100)}%`,
    },
    { field: "channels_seen", headerName: "Channels", width: 90, type: "number" },
    { field: "burst_max", headerName: "Burst", description: "Most messages within 60 s", width: 75, type: "number" },
  ];
  const fit = useFitColumns(columns, PRIORITIES, "cs-accounts-columns");

  return (
    <>
      <PageHeader
        title="Accounts"
        subtitle={
          videoId ? (
            <>
              Accounts in stream <Link component={RouterLink} to={`/streams/${videoId}`}>{videoId}</Link>{" "}
              <Chip size="small" label="clear filter" onDelete={() => setParam("video", null)} />
            </>
          ) : (
            "Every chat account with its features from the latest analysis run"
          )
        }
      />
      <Stack direction={{ xs: "column", sm: "row" }} spacing={2} sx={{ mb: 2, alignItems: { sm: "center" } }}>
        <TextField
          size="small"
          label="Search name or channel ID"
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            setPagination((p) => ({ ...p, page: 0 }));
          }}
          sx={{ width: 320 }}
        />
        <FormControlLabel
          control={<Switch checked={flaggedOnly} onChange={(_, v) => setParam("flagged", v ? "1" : null)} />}
          label={`Flagged only (score ≥ ${flagScore})`}
        />
        <Stack sx={{ flex: 1, alignItems: { sm: "flex-end" } }}>
          <ColumnsButton fit={fit} />
        </Stack>
      </Stack>
      {authors.error ? (
        <QueryError error={authors.error} />
      ) : (
        <Section pad={false}>
          <div ref={fit.ref}>
            <DataGrid
              rows={authors.data?.items ?? []}
              columns={columns}
              columnVisibilityModel={fit.model}
              onColumnVisibilityModelChange={fit.onModelChange}
              getRowId={(r) => r.author_id}
              loading={authors.isFetching && !authors.data}
              rowCount={authors.data?.total ?? 0}
              paginationMode="server"
              sortingMode="server"
              paginationModel={pagination}
              onPaginationModelChange={setPagination}
              sortModel={sort}
              onSortModelChange={(m) => setSort(m.length ? m : [{ field: "score", sort: "desc" }])}
              pageSizeOptions={[25, 50, 100, 200]}
              rowHeight={52}
              onRowClick={({ row }) => navigate(`/accounts/${row.author_id}`)}
              disableRowSelectionOnClick
              autoHeight
              sx={{ border: 0, "& .MuiDataGrid-row": { cursor: "pointer" } }}
            />
          </div>
        </Section>
      )}
      <Disclaimer />
    </>
  );
}
