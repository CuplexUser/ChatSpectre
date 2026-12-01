import Alert from "@mui/material/Alert";
import Box from "@mui/material/Box";
import Button from "@mui/material/Button";
import Link from "@mui/material/Link";
import List from "@mui/material/List";
import ListItem from "@mui/material/ListItem";
import ListItemText from "@mui/material/ListItemText";
import Stack from "@mui/material/Stack";
import Table from "@mui/material/Table";
import TableBody from "@mui/material/TableBody";
import TableCell from "@mui/material/TableCell";
import TableHead from "@mui/material/TableHead";
import TableRow from "@mui/material/TableRow";
import Tooltip from "@mui/material/Tooltip";
import Typography from "@mui/material/Typography";
import OpenInNewIcon from "@mui/icons-material/OpenInNew";
import { BarChart } from "@mui/x-charts/BarChart";
import { Link as RouterLink, useParams } from "react-router";
import { useAuthor } from "../api/client";
import { Disclaimer, Loading, PageHeader, QueryError, ScoreChip, Section, StatTile } from "../components/common";
import { fmtAge, fmtDay, fmtNum, fmtOffset, fmtTimeUs, ytChannel, ytWatch } from "../lib/format";
import { useViz } from "../modeContext";

function iatLabel(upper: number | null, prev: number): string {
  const f = (s: number) => (s >= 60 ? `${s / 60}m` : `${s}s`);
  return upper === null ? `>${f(prev)}` : `≤${f(upper)}`;
}

export function AuthorPage() {
  const { authorId = "" } = useParams();
  const q = useAuthor(authorId);
  const viz = useViz();

  if (q.isPending) return <Loading />;
  if (q.error) return <QueryError error={q.error} />;
  const { author, features: f, streams, iat_histogram, clusters, messages, flag_score } = q.data;

  const iatLabels = iat_histogram.map((b, i) => iatLabel(b.upper_s, i > 0 ? (iat_histogram[i - 1].upper_s ?? 0) : 0));

  return (
    <>
      <PageHeader
        title={author.display_name || author.author_id}
        subtitle={
          <>
            {author.author_id} · first seen {fmtDay(author.first_seen)}
          </>
        }
        actions={
          <Button variant="outlined" startIcon={<OpenInNewIcon />} href={ytChannel(author.author_id)} target="_blank" rel="noreferrer">
            Channel
          </Button>
        }
      />
      {author.missing ? (
        <Alert severity="warning" sx={{ mb: 2 }}>
          The Data API no longer returns this channel. It may have been terminated or hidden.
        </Alert>
      ) : null}

      <Box sx={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(160px, 1fr))", gap: 2, mb: 3 }}>
        <StatTile label="Score" value={f ? <ScoreChip score={f.score} flagScore={flag_score} /> : "–"} hint={`flag at ≥ ${flag_score}`} />
        <StatTile label="Messages" value={fmtNum(f?.msg_count ?? messages.length)} hint={f?.rate_per_min ? `${fmtNum(f.rate_per_min, 2)}/min while active` : undefined} />
        <StatTile label="Account created" value={author.created_at ? fmtDay(author.created_at) : "–"} hint={f?.account_age_days != null ? `${fmtAge(f.account_age_days)} old when first seen` : "not looked up yet"} />
        <StatTile
          label="Subscribers"
          value={author.subs_hidden ? "hidden" : fmtNum(author.subscriber_count)}
          hint={author.video_count != null ? `${fmtNum(author.video_count)} uploads` : undefined}
        />
        <StatTile label="Timing CV" value={fmtNum(f?.iat_cv, 2)} hint={f?.iat_median_s ? `median gap ${fmtNum(f.iat_median_s)} s` : undefined} />
        <StatTile label="Seen on" value={`${f?.channels_seen ?? new Set(streams.map((s) => s.channel_id)).size} ch.`} hint={`${streams.length} streams`} />
      </Box>

      <Section title="Why this score">
        {!f || f.reasons.length === 0 ? (
          <Typography variant="body2" sx={{ color: "text.secondary" }}>
            {f ? "No rule fired for this account." : "Not part of the latest analysis run yet."}
          </Typography>
        ) : (
          <List dense disablePadding>
            {f.reasons.map((r) => (
              <ListItem key={r.rule} disableGutters>
                <ListItemText primary={r.detail} secondary={`${r.rule} · +${r.weight}`} />
              </ListItem>
            ))}
          </List>
        )}
        <Disclaimer />
      </Section>

      <Box sx={{ display: "grid", gridTemplateColumns: { xs: "1fr", lg: "1fr 1fr" }, gap: 3 }}>
        <Section title="Gaps between messages">
          <Typography variant="body2" sx={{ color: "text.secondary", mb: 1 }}>
            A scripted account piles into one or two bars. People spread across many.
          </Typography>
          <Box sx={{ height: 240 }}>
            <BarChart
              skipAnimation
              xAxis={[{ data: iatLabels, scaleType: "band", tickLabelStyle: { fontSize: 10 } }]}
              yAxis={[{ label: "Gaps", width: 45 }]}
              series={[{ data: iat_histogram.map((b) => b.count), label: "Gaps", color: viz.series1 }]}
              hideLegend
              borderRadius={4}
              grid={{ horizontal: true }}
            />
          </Box>
        </Section>

        <Section title="Presence per stream">
          <Typography variant="body2" sx={{ color: "text.secondary", mb: 1.5 }}>
            Bar = from first to last message, relative to the stream's chat span.
          </Typography>
          <Stack spacing={1.25}>
            {streams.map((s) => {
              const dur = Math.max(s.duration_ms ?? 1, 1);
              const left = ((s.first_ms ?? 0) / dur) * 100;
              const width = Math.max((((s.last_ms ?? 0) - (s.first_ms ?? 0)) / dur) * 100, 0.8);
              return (
                <Box key={s.video_id}>
                  <Stack direction="row" sx={{ gap: 1, alignItems: "baseline" }}>
                    <Link component={RouterLink} to={`/streams/${s.video_id}`} variant="body2" noWrap sx={{ flex: 1, minWidth: 0 }}>
                      {s.title ?? s.video_id}
                    </Link>
                    <Typography variant="caption" sx={{ color: "text.secondary", whiteSpace: "nowrap" }}>
                      {s.channel_title} · {s.n_msgs} msgs
                    </Typography>
                  </Stack>
                  <Tooltip title={`${fmtOffset(s.first_ms)} – ${fmtOffset(s.last_ms)} of ${fmtOffset(s.duration_ms)}`}>
                    <Box sx={{ position: "relative", height: 8, borderRadius: 4, bgcolor: viz.grid, mt: 0.5 }}>
                      <Box sx={{ position: "absolute", left: `${left}%`, width: `${width}%`, top: 0, bottom: 0, borderRadius: 4, bgcolor: viz.series1 }} />
                    </Box>
                  </Tooltip>
                </Box>
              );
            })}
          </Stack>
        </Section>
      </Box>

      {clusters.length > 0 && (
        <Section title="Paraphrase clusters this account posts in">
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell>Example text</TableCell>
                <TableCell align="right">Their msgs</TableCell>
                <TableCell align="right">Accounts</TableCell>
                <TableCell align="right">Channels</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {clusters.map((c) => (
                <TableRow key={c.cluster_id} hover>
                  <TableCell>
                    <Link component={RouterLink} to={`/clusters/${c.cluster_id}`}>
                      {c.exemplar_text}
                    </Link>
                  </TableCell>
                  <TableCell align="right">{c.author_msgs}</TableCell>
                  <TableCell align="right">{c.n_authors}</TableCell>
                  <TableCell align="right">{c.n_channels}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Section>
      )}

      <Section title={`Recent messages (${messages.length})`}>
        <Box sx={{ maxHeight: 480, overflow: "auto" }}>
          <Table size="small" stickyHeader>
            <TableHead>
              <TableRow>
                <TableCell>When</TableCell>
                <TableCell>Stream</TableCell>
                <TableCell>Message</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {messages.map((m) => (
                <TableRow key={m.message_id}>
                  <TableCell sx={{ whiteSpace: "nowrap" }}>
                    <Link href={ytWatch(m.video_id, m.offset_ms)} target="_blank" rel="noreferrer">
                      {fmtTimeUs(m.ts_us)}
                    </Link>
                  </TableCell>
                  <TableCell sx={{ maxWidth: 220, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                    {m.stream_title}
                  </TableCell>
                  <TableCell sx={{ textDecoration: m.deleted ? "line-through" : undefined }}>{m.raw_text}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Box>
      </Section>
    </>
  );
}
