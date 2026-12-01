import Alert from "@mui/material/Alert";
import Box from "@mui/material/Box";
import Button from "@mui/material/Button";
import Chip from "@mui/material/Chip";
import Link from "@mui/material/Link";
import Table from "@mui/material/Table";
import TableBody from "@mui/material/TableBody";
import TableCell from "@mui/material/TableCell";
import TableHead from "@mui/material/TableHead";
import TableRow from "@mui/material/TableRow";
import Typography from "@mui/material/Typography";
import { Link as RouterLink } from "react-router";
import { useEnrich, useJobs, useStats, useStreams } from "../api/client";
import { Loading, PageHeader, QueryError, Section, StatTile } from "../components/common";
import { fmtAgo, fmtNum } from "../lib/format";

export function OverviewPage() {
  const stats = useStats();
  const jobs = useJobs();
  const live = useStreams({ status: "live" });
  const enrich = useEnrich();

  if (stats.isPending) return <Loading />;
  if (stats.error) return <QueryError error={stats.error} />;
  const s = stats.data;

  return (
    <>
      <PageHeader
        title="Overview"
        subtitle="Live chat collection and bot-activity analysis"
        actions={
          <>
            <Button variant="outlined" onClick={() => enrich.mutate()} disabled={!s.api_key_configured || enrich.isPending}>
              Look up accounts ({fmtNum(s.authors_unenriched)})
            </Button>
            <Button variant="contained" component={RouterLink} to="/runs">
              Run analysis
            </Button>
          </>
        }
      />

      {!s.worker_alive && (
        <Alert severity="warning" sx={{ mb: 2 }}>
          The worker is not running, so nothing is polled or recorded. Start it with{" "}
          <code>uv run chatspectre-worker</code> in <code>backend/</code>.
        </Alert>
      )}
      {!s.api_key_configured && (
        <Alert severity="info" sx={{ mb: 2 }}>
          No <code>YOUTUBE_API_KEY</code> in <code>.env</code>. You need it to add channels, find streams and look up account ages.
        </Alert>
      )}

      <Box sx={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(170px, 1fr))", gap: 2, mb: 3 }}>
        <StatTile label="Channels" value={fmtNum(s.channels)} />
        <StatTile label="Streams" value={fmtNum(s.streams)} hint={`${s.live} live now`} />
        <StatTile label="Messages" value={fmtNum(s.messages)} />
        <StatTile label="Accounts" value={fmtNum(s.authors)} hint={`${fmtNum(s.authors_unenriched)} not looked up`} />
        <StatTile
          label="Flagged"
          value={s.latest_run_id ? fmtNum(s.flagged) : "–"}
          hint={s.latest_run_id ? `run #${s.latest_run_id}, score ≥ ${s.flag_score}` : "no analysis yet"}
        />
      </Box>

      <Section title="Live now">
        {live.data && live.data.length === 0 && (
          <Typography variant="body2" sx={{ color: "text.secondary" }}>
            No tracked channel is live right now.
          </Typography>
        )}
        {live.data && live.data.length > 0 && (
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell>Stream</TableCell>
                <TableCell>Channel</TableCell>
                <TableCell>Recording</TableCell>
                <TableCell align="right">Messages</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {live.data.map((st) => (
                <TableRow key={st.video_id} hover>
                  <TableCell>
                    <Link component={RouterLink} to={`/streams/${st.video_id}`}>
                      {st.title}
                    </Link>
                  </TableCell>
                  <TableCell>{st.channel_title}</TableCell>
                  <TableCell>{st.record_state}</TableCell>
                  <TableCell align="right" sx={{ fontVariantNumeric: "tabular-nums" }}>
                    {fmtNum(st.msg_count)}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        )}
      </Section>

      <Section title="Recent jobs">
        <Table size="small">
          <TableHead>
            <TableRow>
              <TableCell>#</TableCell>
              <TableCell>Kind</TableCell>
              <TableCell>State</TableCell>
              <TableCell>Created</TableCell>
              <TableCell>Error</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {(jobs.data ?? []).slice(0, 12).map((j) => (
              <TableRow key={j.id}>
                <TableCell>{j.id}</TableCell>
                <TableCell>{j.kind}</TableCell>
                <TableCell>
                  <Chip
                    size="small"
                    variant="outlined"
                    color={j.state === "error" ? "error" : j.state === "running" ? "warning" : j.state === "done" ? "success" : "default"}
                    label={j.state}
                  />
                </TableCell>
                <TableCell>{fmtAgo(j.created_at)}</TableCell>
                <TableCell sx={{ color: "error.main", maxWidth: 420, overflowWrap: "anywhere" }}>{j.error}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Section>
    </>
  );
}
