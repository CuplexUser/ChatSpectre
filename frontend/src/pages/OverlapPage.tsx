import { useEffect, useState } from "react";
import Box from "@mui/material/Box";
import Checkbox from "@mui/material/Checkbox";
import Divider from "@mui/material/Divider";
import FormControl from "@mui/material/FormControl";
import FormControlLabel from "@mui/material/FormControlLabel";
import InputLabel from "@mui/material/InputLabel";
import Link from "@mui/material/Link";
import ListItemText from "@mui/material/ListItemText";
import MenuItem from "@mui/material/MenuItem";
import Select from "@mui/material/Select";
import Stack from "@mui/material/Stack";
import Switch from "@mui/material/Switch";
import TextField from "@mui/material/TextField";
import Tooltip from "@mui/material/Tooltip";
import Typography from "@mui/material/Typography";
import { DataGrid, type GridColDef } from "@mui/x-data-grid";
import { ColumnsButton, useFitColumns, type Priorities } from "../components/FitColumns";
import { Link as RouterLink } from "react-router";
import { useChannelOverlap, useCrossChannelAuthors } from "../api/client";
import type { ChannelOverlap, CrossChannelAuthor } from "../api/types";
import { Loading, PageHeader, QueryError, ReasonChips, ScoreChip, Section } from "../components/common";
import { useViz } from "../modeContext";

const HIDDEN_KEY = "cs-overlap-hidden";

/** The channels left out of the overlap matrix. Hidden ones are stored, so a newly added channel shows up. */
function useHiddenChannels() {
  const [hidden, setHidden] = useState<Set<string>>(
    () => new Set(JSON.parse(localStorage.getItem(HIDDEN_KEY) ?? "[]") as string[]),
  );
  useEffect(() => localStorage.setItem(HIDDEN_KEY, JSON.stringify([...hidden])), [hidden]);
  return [hidden, setHidden] as const;
}

function ChannelPicker({
  channels,
  hidden,
  onChange,
}: {
  channels: ChannelOverlap["channels"];
  hidden: Set<string>;
  onChange: (hidden: Set<string>) => void;
}) {
  const shown = channels.filter((c) => !hidden.has(c.channel_id)).map((c) => c.channel_id);
  return (
    <FormControl size="small" sx={{ width: 200 }}>
      <InputLabel id="overlap-channels">Channels</InputLabel>
      <Select
        labelId="overlap-channels"
        label="Channels"
        multiple
        value={shown}
        renderValue={() => (shown.length === channels.length ? "All channels" : `${shown.length} of ${channels.length}`)}
        onChange={(e) => {
          const picked = e.target.value as string[];
          if (picked.includes("__all")) {
            onChange(shown.length === channels.length ? new Set(channels.map((c) => c.channel_id)) : new Set());
            return;
          }
          onChange(new Set(channels.map((c) => c.channel_id).filter((id) => !picked.includes(id))));
        }}
        MenuProps={{ slotProps: { paper: { sx: { maxHeight: 420 } } } }}
      >
        <MenuItem value="__all" dense>
          <ListItemText primary={shown.length === channels.length ? "Clear all" : "Select all"} />
        </MenuItem>
        <Divider />
        {channels.map((c) => (
          <MenuItem key={c.channel_id} value={c.channel_id} dense>
            <Checkbox size="small" checked={!hidden.has(c.channel_id)} sx={{ p: 0.5, mr: 1 }} />
            <ListItemText primary={c.title} secondary={`${c.n_authors} accounts`} />
          </MenuItem>
        ))}
      </Select>
    </FormControl>
  );
}

/** The overlap matrix cut down to the chosen channels. */
function pickChannels(data: ChannelOverlap, hidden: Set<string>): ChannelOverlap {
  const keep = data.channels.flatMap((c, i) => (hidden.has(c.channel_id) ? [] : [i]));
  return {
    ...data,
    channels: keep.map((i) => data.channels[i]),
    shared: keep.map((i) => keep.map((j) => data.shared[i][j])),
    jaccard: keep.map((i) => keep.map((j) => data.jaccard[i][j])),
  };
}

// Which columns stay when the table is narrow: 0 always, then lowest first.
const PRIORITIES: Priorities = { display_name: 0, channels_seen: 0, score: 0, channel_titles: 1, reasons: 2, streams_seen: 3, msg_count: 4 };

export function OverlapPage() {
  const viz = useViz();
  const [flaggedOnly, setFlaggedOnly] = useState(false);
  const [minChannels, setMinChannels] = useState(2);
  const [hidden, setHidden] = useHiddenChannels();
  const overlap = useChannelOverlap(flaggedOnly);
  const matrix = overlap.data && pickChannels(overlap.data, hidden);
  const authors = useCrossChannelAuthors(minChannels);
  const flagScore = authors.data?.flag_score ?? 2.5;

  const offDiagMax = Math.max(
    0.0001,
    ...(matrix?.jaccard.flatMap((row, i) => row.filter((_, j) => i !== j)) ?? [0]),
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
  const fit = useFitColumns(columns, PRIORITIES, "cs-overlap-columns");

  return (
    <>
      <PageHeader
        title="Cross-channel overlap"
        subtitle="The same accounts turning up in chats on different channels. Regular viewers of related shows overlap naturally, so compare against the flagged-only view."
      />
      <Section
        title="Shared accounts between channels"
        actions={
          <Stack direction="row" sx={{ alignItems: "center", gap: 2 }}>
            {overlap.data && overlap.data.channels.length > 2 && (
              <ChannelPicker channels={overlap.data.channels} hidden={hidden} onChange={setHidden} />
            )}
            <FormControlLabel
              control={<Switch size="small" checked={flaggedOnly} onChange={(_, v) => setFlaggedOnly(v)} />}
              label="Flagged accounts only"
            />
          </Stack>
        }
      >
        {overlap.isPending ? (
          <Loading />
        ) : overlap.error ? (
          <QueryError error={overlap.error} />
        ) : !matrix || matrix.channels.length < 2 ? (
          <Typography variant="body2" sx={{ color: "text.secondary" }}>
            {overlap.data.channels.length < 2
              ? "Record chat on at least two channels to compare them."
              : "Pick at least two channels to compare."}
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
                    {matrix.channels.map((c) => (
                      <Box component="th" key={c.channel_id} sx={{ fontWeight: 500, color: "text.secondary", px: 1, maxWidth: 110, verticalAlign: "bottom" }}>
                        <Typography variant="caption" sx={{ display: "block", overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap", maxWidth: 110 }} title={c.title}>
                          {c.title}
                        </Typography>
                      </Box>
                    ))}
                  </tr>
                </thead>
                <tbody>
                  {matrix.channels.map((row, i) => (
                    <tr key={row.channel_id}>
                      <Box component="th" sx={{ textAlign: "right", fontWeight: 500, pr: 1.5, whiteSpace: "nowrap", color: "text.secondary" }}>
                        <Typography variant="caption">{row.title}</Typography>{" "}
                        <Typography variant="caption" sx={{ opacity: 0.7 }}>
                          ({row.n_authors})
                        </Typography>
                      </Box>
                      {matrix.channels.map((col, j) => {
                        const jac = matrix.jaccard[i][j];
                        const shared = matrix.shared[i][j];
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
          <Stack direction="row" sx={{ alignItems: "center", gap: 1 }}>
            {fit.needed && <ColumnsButton fit={fit} />}
            <TextField
              size="small"
              type="number"
              label="Min. channels"
              value={minChannels}
              onChange={(e) => setMinChannels(Math.max(2, Number(e.target.value) || 2))}
              sx={{ width: 130 }}
            />
          </Stack>
        }
        pad={false}
      >
        {authors.error ? (
          <Box sx={{ p: 2 }}>
            <QueryError error={authors.error} />
          </Box>
        ) : (
          <div ref={fit.ref}>
            <DataGrid
              rows={authors.data?.items ?? []}
              columns={columns}
              columnVisibilityModel={fit.model}
              onColumnVisibilityModelChange={fit.onModelChange}
              getRowId={(r) => r.author_id}
              loading={authors.isPending}
              rowHeight={52}
              initialState={{ pagination: { paginationModel: { pageSize: 25 } } }}
              pageSizeOptions={[25, 50, 100]}
              disableRowSelectionOnClick
              autoHeight
              sx={{ border: 0 }}
            />
          </div>
        )}
      </Section>
    </>
  );
}
