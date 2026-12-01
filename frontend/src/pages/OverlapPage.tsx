import { useState } from "react";
import Box from "@mui/material/Box";
import FormControlLabel from "@mui/material/FormControlLabel";
import Link from "@mui/material/Link";
import Stack from "@mui/material/Stack";
import Switch from "@mui/material/Switch";
import TextField from "@mui/material/TextField";
import Tooltip from "@mui/material/Tooltip";
import Typography from "@mui/material/Typography";
import { DataGrid, type GridColDef } from "@mui/x-data-grid";
import { Link as RouterLink } from "react-router";
import { useChannelOverlap, useCrossChannelAuthors } from "../api/client";
import type { CrossChannelAuthor } from "../api/types";
import { Loading, PageHeader, QueryError, ReasonChips, ScoreChip, Section } from "../components/common";
import { useViz } from "../modeContext";

export function OverlapPage() {
  const viz = useViz();
  const [flaggedOnly, setFlaggedOnly] = useState(false);
  const [minChannels, setMinChannels] = useState(2);
  const overlap = useChannelOverlap(flaggedOnly);
  const authors = useCrossChannelAuthors(minChannels);
  const flagScore = authors.data?.flag_score ?? 2.5;

  const offDiagMax = Math.max(
    0.0001,
    ...(overlap.data?.jaccard.flatMap((row, i) => row.filter((_, j) => i !== j)) ?? [0]),
  );
  const stepOf = (j: number) => Math.min(viz.seq.length - 1, Math.round((j / offDiagMax) * (viz.seq.length - 1)));
  const cellColor = (j: number) => viz.seq[stepOf(j)];
  // The pale steps sit at the start of the light-mode ramp and at the end of the dark-mode ramp.
  const isPaleStep = (step: number) => (viz.surface === "#ffffff" ? step < 3 : step >= 4);
  const inkOn = (j: number) => (isPaleStep(stepOf(j)) ? "#191919" : "#ffffff");

  const columns: GridColDef<CrossChannelAuthor>[] = [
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
    { field: "channels_seen", headerName: "Channels", width: 95, type: "number" },
    { field: "streams_seen", headerName: "Streams", width: 90, type: "number" },
    { field: "msg_count", headerName: "Msgs", width: 80, type: "number" },
    { field: "score", headerName: "Score", width: 90, renderCell: ({ row }) => <ScoreChip score={row.score} flagScore={flagScore} /> },
    {
      field: "reasons",
      headerName: "Why",
      width: 310,
      sortable: false,
      renderCell: ({ row }) => (
        <Stack sx={{ justifyContent: "center", height: "100%" }}>
          <ReasonChips reasons={row.reasons} max={2} nowrap />
        </Stack>
      ),
    },
    { field: "channel_titles", headerName: "Seen on", flex: 1, minWidth: 240 },
  ];

  return (
    <>
      <PageHeader
        title="Cross-channel overlap"
        subtitle="The same accounts turning up in chats on different channels. Regular viewers of related shows overlap naturally, so compare against the flagged-only view."
      />
      <Section
        title="Shared accounts between channels"
        actions={
          <FormControlLabel
            control={<Switch size="small" checked={flaggedOnly} onChange={(_, v) => setFlaggedOnly(v)} />}
            label="Flagged accounts only"
          />
        }
      >
        {overlap.isPending ? (
          <Loading />
        ) : overlap.error ? (
          <QueryError error={overlap.error} />
        ) : overlap.data.channels.length < 2 ? (
          <Typography variant="body2" sx={{ color: "text.secondary" }}>
            Record chat on at least two channels to compare them.
          </Typography>
        ) : (
          <>
            <Box sx={{ overflowX: "auto" }}>
              <Box
                component="table"
                sx={{ borderCollapse: "separate", borderSpacing: "2px", fontSize: "0.8rem", fontVariantNumeric: "tabular-nums" }}
              >
                <thead>
                  <tr>
                    <th />
                    {overlap.data.channels.map((c) => (
                      <Box component="th" key={c.channel_id} sx={{ fontWeight: 500, color: "text.secondary", px: 1, maxWidth: 110, verticalAlign: "bottom" }}>
                        <Typography variant="caption" sx={{ display: "block", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", maxWidth: 110 }} title={c.title}>
                          {c.title}
                        </Typography>
                      </Box>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {overlap.data.channels.map((row, i) => (
                    <tr key={row.channel_id}>
                      <Box component="th" sx={{ textAlign: "right", fontWeight: 500, pr: 1.5, whiteSpace: "nowrap", color: "text.secondary" }}>
                        <Typography variant="caption">{row.title}</Typography>{" "}
                        <Typography variant="caption" sx={{ opacity: 0.7 }}>
                          ({row.n_authors})
                        </Typography>
                      </Box>
                      {overlap.data.channels.map((col, j) => {
                        const jac = overlap.data.jaccard[i][j];
                        const shared = overlap.data.shared[i][j];
                        const diag = i === j;
                        return (
                          <Tooltip
                            key={col.channel_id}
                            title={diag ? `${row.title}: ${shared} accounts` : `${row.title} × ${col.title}: ${shared} shared accounts (Jaccard ${jac.toFixed(3)})`}
                          >
                            <Box
                              component="td"
                              sx={{
                                width: 64,
                                height: 40,
                                textAlign: "center",
                                borderRadius: 1,
                                bgcolor: diag ? "transparent" : cellColor(jac),
                                color: diag ? "text.secondary" : inkOn(jac),
                                border: diag ? 1 : 0,
                                borderColor: "divider",
                              }}
                            >
                              {diag ? "–" : shared}
                            </Box>
                          </Tooltip>
                        );
                      })}
                    </tr>
                  ))}
                </tbody>
              </Box>
            </Box>
            <Typography variant="caption" sx={{ color: "text.secondary", display: "block", mt: 1.5 }}>
              Cells show the number of shared accounts. Darker blue means a higher share of the two channels' combined accounts
              (Jaccard), scaled to the largest pair. Totals are in brackets.
            </Typography>
          </>
        )}
      </Section>

      <Section
        title="Accounts seen on several channels"
        actions={
          <TextField
            size="small"
            type="number"
            label="Min. channels"
            value={minChannels}
            onChange={(e) => setMinChannels(Math.max(2, Number(e.target.value) || 2))}
            sx={{ width: 130 }}
          />
        }
        pad={false}
      >
        {authors.error ? (
          <Box sx={{ p: 2 }}>
            <QueryError error={authors.error} />
          </Box>
        ) : (
          <DataGrid
            rows={authors.data?.items ?? []}
            columns={columns}
            getRowId={(r) => r.author_id}
            loading={authors.isPending}
            rowHeight={52}
            initialState={{ pagination: { paginationModel: { pageSize: 25 } } }}
            pageSizeOptions={[25, 50, 100]}
            disableRowSelectionOnClick
            autoHeight
            sx={{ border: 0 }}
          />
        )}
      </Section>
    </>
  );
}
