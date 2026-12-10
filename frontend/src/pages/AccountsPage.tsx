import { useMemo, useState } from "react";
import Box from "@mui/material/Box";
import Button from "@mui/material/Button";
import Chip from "@mui/material/Chip";
import FormControlLabel from "@mui/material/FormControlLabel";
import Link from "@mui/material/Link";
import Stack from "@mui/material/Stack";
import Switch from "@mui/material/Switch";
import TextField from "@mui/material/TextField";
import {
  DataGrid,
  type GridColDef,
  type GridFilterModel,
  type GridPaginationModel,
  type GridSortModel,
} from "@mui/x-data-grid";
import { Link as RouterLink, useNavigate, useSearchParams } from "react-router";
import { useAuthors } from "../api/client";
import type { AuthorRow } from "../api/types";
import { Disclaimer, PageHeader, QueryError, ReasonChips, ScoreChip, Section, StatTile } from "../components/common";
import { ColumnsButton, useFitColumns, type Priorities } from "../components/FitColumns";
import { fmtAge, fmtNum } from "../lib/format";

// Which columns stay when the table is narrow: 0 always, then lowest first.
const PRIORITIES: Priorities = {
  display_name: 0,
  score: 0,
  reasons: 0,
  msg_count: 1,
  high_score: 2,
  mean_score: 3,
  fast_long_msgs: 4,
  replies_received: 5,
  account_age_days: 6,
  total_chars: 7,
  iat_cv: 8,
  channels_seen: 9,
  cluster_share: 10,
  burst_max: 11,
};

// Columns shown in a different unit than stored: what a typed filter value is multiplied by.
const FILTER_SCALE: Record<string, number> = { cluster_share: 0.01 };
const NO_FILTERS: GridFilterModel = { items: [] };

/** The table's column filters as the API expects them, or undefined when none has a value yet. */
function filtersParam(model: GridFilterModel): string | undefined {
  const items = model.items
    .filter((i) => i.operator === "isEmpty" || i.operator === "isNotEmpty" || (i.value !== undefined && i.value !== ""))
    .map((i) => {
      const scale = FILTER_SCALE[i.field] ?? 1;
      const value = Array.isArray(i.value) ? i.value.map((v) => Number(v) * scale) : i.value == null ? i.value : Number(i.value) * scale;
      return { field: i.field, operator: i.operator, value };
    });
  return items.length ? JSON.stringify(items) : undefined;
}

const pct = (part: number, whole: number) => (whole ? `${Math.round((100 * part) / whole)}%` : "–");

export function AccountsPage() {
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const videoId = params.get("video") ?? undefined;
  const flaggedOnly = params.get("flagged") === "1";
  const [search, setSearch] = useState("");
  const [pagination, setPagination] = useState<GridPaginationModel>({ page: 0, pageSize: 50 });
  const [sort, setSort] = useState<GridSortModel>([{ field: "score", sort: "desc" }]);
  const [filterModel, setFilterModel] = useState<GridFilterModel>(NO_FILTERS);
  const filters = useMemo(() => filtersParam(filterModel), [filterModel]);

  const authors = useAuthors({
    flagged_only: flaggedOnly,
    search: search.trim() || undefined,
    video_id: videoId,
    filters,
    sort: sort[0]?.field ?? "score",
    order: sort[0]?.sort ?? "desc",
    page: pagination.page,
    page_size: pagination.pageSize,
  });
  const flagScore = authors.data?.flag_score ?? 2.5;
  const stats = authors.data?.stats;
  const narrowed = Boolean(flaggedOnly || search.trim() || filters);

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
      filterable: false,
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
      type: "number",
      renderCell: ({ row }) => <ScoreChip score={row.score} flagScore={flagScore} />,
    },
    {
      field: "high_score",
      headerName: "High",
      description: "The highest score this account has had in any analysis run",
      width: 75,
      type: "number",
      valueFormatter: (v: number) => fmtNum(v, 1),
    },
    {
      field: "mean_score",
      headerName: "Mean",
      description: "Its average score over every analysis run since it was first seen",
      width: 75,
      type: "number",
      valueFormatter: (v: number) => fmtNum(v, 1),
    },
    {
      field: "reasons",
      headerName: "Why",
      flex: 1,
      minWidth: 310,
      sortable: false,
      filterable: false,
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
      description: "Replies other accounts sent to this one (@mentions), and replies it sent to others. Filters on replies received.",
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
      description: "Age of the account when it was first seen in chat. Filter in days.",
      width: 115,
      type: "number",
      renderCell: ({ row }) =>
        row.missing ? <Chip size="small" color="warning" variant="outlined" label="gone" /> : fmtAge(row.account_age_days),
    },
    {
      field: "cluster_share",
      headerName: "In clusters",
      description: "Share of this account's messages that are reworded copies shared with other accounts. Filter in percent.",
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
      {stats && (
        <Box sx={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(180px, 1fr))", gap: 2, mb: 3 }}>
          <StatTile
            label="Accounts"
            value={fmtNum(stats.in_scope)}
            hint={videoId ? "in this stream" : `in analysis run #${authors.data?.run_id}`}
          />
          <StatTile label="Flagged" value={fmtNum(stats.flagged)} hint={`${pct(stats.flagged, stats.in_scope)} · score ≥ ${flagScore}`} />
          <StatTile
            label="Showing"
            value={fmtNum(stats.shown)}
            hint={narrowed ? `${pct(stats.shown, stats.in_scope)} of accounts after filters` : "no filters applied"}
          />
          <StatTile
            label="Flagged shown"
            value={fmtNum(stats.flagged_shown)}
            hint={`${pct(stats.flagged_shown, stats.shown)} of those shown`}
          />
        </Box>
      )}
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
        {narrowed && (
          <Button
            size="small"
            onClick={() => {
              setSearch("");
              setFilterModel(NO_FILTERS);
              setParam("flagged", null);
            }}
          >
            Clear filters
          </Button>
        )}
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
              filterMode="server"
              filterModel={filterModel}
              onFilterModelChange={(m) => {
                setFilterModel(m);
                setPagination((p) => ({ ...p, page: 0 }));
              }}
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
