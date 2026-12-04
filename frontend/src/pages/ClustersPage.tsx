import { useState } from "react";
import MenuItem from "@mui/material/MenuItem";
import Stack from "@mui/material/Stack";
import TextField from "@mui/material/TextField";
import Typography from "@mui/material/Typography";
import { DataGrid, type GridColDef, type GridPaginationModel } from "@mui/x-data-grid";
import { ColumnsButton, useFitColumns, type Priorities } from "../components/FitColumns";
import { useNavigate } from "react-router";
import { useClusters } from "../api/client";
import type { Cluster } from "../api/types";
import { PageHeader, QueryError, Section } from "../components/common";
import { ChatText, useChatTextPlain } from "../components/ChatText";

// Which columns stay when the table is narrow: 0 always, then lowest first.
const PRIORITIES: Priorities = { exemplar_text: 0, n_authors: 1, n_messages: 2, n_channels: 3, n_streams: 4, size: 5 };

export function ClustersPage() {
  const plain = useChatTextPlain();
  const navigate = useNavigate();
  const [search, setSearch] = useState("");
  const [minAuthors, setMinAuthors] = useState(3);
  const [sort, setSort] = useState("n_authors");
  const [pagination, setPagination] = useState<GridPaginationModel>({ page: 0, pageSize: 50 });
  const clusters = useClusters({
    search: search.trim() || undefined,
    min_authors: minAuthors,
    sort,
    page: pagination.page,
    page_size: pagination.pageSize,
  });

  const columns: GridColDef<Cluster>[] = [
    {
      field: "exemplar_text",
      headerName: "Most common wording",
      flex: 1,
      minWidth: 320,
      sortable: false,
      renderCell: ({ value }) => (
        <Typography variant="body2" noWrap title={plain(value)}>
          “<ChatText text={value} />”
        </Typography>
      ),
    },
    { field: "n_authors", headerName: "Accounts", width: 100, type: "number", sortable: false },
    { field: "n_messages", headerName: "Messages", width: 100, type: "number", sortable: false },
    { field: "size", headerName: "Variants", width: 95, type: "number", sortable: false },
    { field: "n_streams", headerName: "Streams", width: 90, type: "number", sortable: false },
    { field: "n_channels", headerName: "Channels", width: 95, type: "number", sortable: false },
  ];
  const fit = useFitColumns(columns, PRIORITIES, "cs-clusters-columns");

  const resetPage = () => setPagination((p) => ({ ...p, page: 0 }));

  return (
    <>
      <PageHeader
        title="Paraphrase clusters"
        subtitle="Messages that say the same thing in different words, posted by several different accounts. They are grouped by sentence-embedding similarity, so reworded copies land together."
      />
      <Stack direction={{ xs: "column", sm: "row" }} spacing={2} sx={{ mb: 2 }}>
        <TextField
          size="small"
          label="Contains text"
          value={search}
          onChange={(e) => {
            setSearch(e.target.value);
            resetPage();
          }}
          sx={{ width: 300 }}
        />
        <TextField
          size="small"
          type="number"
          label="Min. accounts"
          value={minAuthors}
          onChange={(e) => {
            setMinAuthors(Math.max(1, Number(e.target.value) || 1));
            resetPage();
          }}
          sx={{ width: 140 }}
        />
        <TextField
          select
          size="small"
          label="Sort by"
          value={sort}
          onChange={(e) => {
            setSort(e.target.value);
            resetPage();
          }}
          sx={{ width: 180 }}
        >
          <MenuItem value="n_authors">Accounts</MenuItem>
          <MenuItem value="n_messages">Messages</MenuItem>
          <MenuItem value="n_channels">Channels</MenuItem>
          <MenuItem value="n_streams">Streams</MenuItem>
          <MenuItem value="size">Variants</MenuItem>
        </TextField>
        <Stack sx={{ flex: 1, alignItems: { sm: "flex-end" }, justifyContent: "center" }}>
          <ColumnsButton fit={fit} />
        </Stack>
      </Stack>
      {clusters.error ? (
        <QueryError error={clusters.error} />
      ) : (
        <Section pad={false}>
          <div ref={fit.ref}>
            <DataGrid
              rows={clusters.data?.items ?? []}
              columns={columns}
              columnVisibilityModel={fit.model}
              onColumnVisibilityModelChange={fit.onModelChange}
              getRowId={(r) => r.cluster_id}
              loading={clusters.isFetching && !clusters.data}
              rowCount={clusters.data?.total ?? 0}
              paginationMode="server"
              paginationModel={pagination}
              onPaginationModelChange={setPagination}
              pageSizeOptions={[25, 50, 100]}
              onRowClick={({ row }) => navigate(`/clusters/${row.cluster_id}`)}
              disableRowSelectionOnClick
              autoHeight
              sx={{ border: 0, "& .MuiDataGrid-row": { cursor: "pointer" } }}
            />
          </div>
        </Section>
      )}
    </>
  );
}
