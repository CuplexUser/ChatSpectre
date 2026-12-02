import { useMemo } from "react";
import Box from "@mui/material/Box";
import Link from "@mui/material/Link";
import Table from "@mui/material/Table";
import TableBody from "@mui/material/TableBody";
import TableCell from "@mui/material/TableCell";
import TableHead from "@mui/material/TableHead";
import TableRow from "@mui/material/TableRow";
import Typography from "@mui/material/Typography";
import { ScatterChart } from "@mui/x-charts/ScatterChart";
import { Link as RouterLink, useParams } from "react-router";
import { useCluster } from "../api/client";
import { Loading, PageHeader, QueryError, ScoreChip, Section, StatTile } from "../components/common";
import { fmtNum, fmtTimeUs, ytWatch } from "../lib/format";
import { useViz } from "../modeContext";
import { ChatText } from "../components/ChatText";

export function ClusterDetailPage() {
  const { clusterId = "" } = useParams();
  const q = useCluster(clusterId);
  const viz = useViz();

  const scatter = useMemo(() => {
    if (!q.data) return null;
    const { messages, flag_score } = q.data;
    // One row per account, ordered by when the account first posted in this cluster.
    const order: string[] = [];
    for (const m of messages) if (!order.includes(m.author_id)) order.push(m.author_id);
    const rowOf = new Map(order.map((a, i) => [a, i]));
    const names = new Map(messages.map((m) => [m.author_id, m.display_name || m.author_id]));
    const toPoint = (m: (typeof messages)[number]) => ({ id: m.message_id, x: m.ts_us / 1000, y: rowOf.get(m.author_id)! });
    const flagged = messages.filter((m) => m.score !== null && m.score >= flag_score);
    const others = messages.filter((m) => !(m.score !== null && m.score >= flag_score));
    return { order, names, flagged, others, toPoint };
  }, [q.data]);

  if (q.isPending) return <Loading />;
  if (q.error) return <QueryError error={q.error} />;
  const { cluster, variants, messages, flag_score } = q.data;

  return (
    <>
      <PageHeader title={<>“<ChatText text={cluster.exemplar_text} />”</>} subtitle={`Paraphrase cluster #${cluster.cluster_id} from analysis run #${cluster.run_id}`} />
      <Box sx={{ display: "grid", gridTemplateColumns: "repeat(auto-fill, minmax(150px, 1fr))", gap: 2, mb: 3 }}>
        <StatTile label="Accounts" value={fmtNum(cluster.n_authors)} />
        <StatTile label="Messages" value={fmtNum(cluster.n_messages)} />
        <StatTile label="Wordings" value={fmtNum(cluster.size)} />
        <StatTile label="Streams" value={fmtNum(cluster.n_streams)} />
        <StatTile label="Channels" value={fmtNum(cluster.n_channels)} />
      </Box>

      {scatter && (
        <Section title="Who posted it, and when">
          <Typography variant="body2" sx={{ color: "text.secondary", mb: 1 }}>
            One row per account, ordered by when it first posted this message. Several accounts posting in lockstep show up as
            vertical bands.
          </Typography>
          <Box sx={{ height: Math.min(520, 120 + scatter.order.length * 14) }}>
            <ScatterChart
              skipAnimation
              xAxis={[{ scaleType: "time", valueFormatter: (v: Date) => v.toLocaleString(undefined, { month: "short", day: "numeric", hour: "2-digit", minute: "2-digit" }) }]}
              yAxis={[
                {
                  min: -0.5,
                  max: scatter.order.length - 0.5,
                  reverse: true,
                  width: 120,
                  tickInterval: scatter.order.length <= 30 ? scatter.order.map((_, i) => i) : "auto",
                  valueFormatter: (v: number) => {
                    const name = scatter.names.get(scatter.order[Math.round(v)]) ?? "";
                    return name.length > 16 ? `${name.slice(0, 15)}…` : name;
                  },
                },
              ]}
              series={[
                {
                  id: "others",
                  label: "Accounts",
                  data: scatter.others.map(scatter.toPoint),
                  color: viz.series1,
                  markerSize: 4,
                  valueFormatter: (v) => (v ? `${scatter.names.get(scatter.order[v.y as number])} · ${new Date(v.x as number).toLocaleTimeString()}` : ""),
                },
                {
                  id: "flagged",
                  label: "Flagged accounts",
                  data: scatter.flagged.map(scatter.toPoint),
                  color: viz.series2,
                  markerSize: 4,
                  valueFormatter: (v) => (v ? `${scatter.names.get(scatter.order[v.y as number])} · ${new Date(v.x as number).toLocaleTimeString()}` : ""),
                },
              ]}
              grid={{ vertical: true }}
            />
          </Box>
        </Section>
      )}

      <Section title="Wordings">
        <Table size="small">
          <TableHead>
            <TableRow>
              <TableCell>Normalized text</TableCell>
              <TableCell align="right">Messages</TableCell>
              <TableCell align="right">Accounts</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {variants.map((v) => (
              <TableRow key={v.text_id}>
                <TableCell>
                  <ChatText text={v.norm_text} />
                </TableCell>
                <TableCell align="right">{v.n_messages}</TableCell>
                <TableCell align="right">{v.n_authors}</TableCell>
              </TableRow>
            ))}
          </TableBody>
        </Table>
      </Section>

      <Section title={`Messages (${messages.length}${messages.length === 2000 ? ", first 2,000" : ""})`}>
        <Box sx={{ maxHeight: 560, overflow: "auto" }}>
          <Table size="small" stickyHeader>
            <TableHead>
              <TableRow>
                <TableCell>When</TableCell>
                <TableCell>Account</TableCell>
                <TableCell>Score</TableCell>
                <TableCell>Channel / stream</TableCell>
                <TableCell>Message</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {messages.map((m) => (
                <TableRow key={m.message_id} hover>
                  <TableCell sx={{ whiteSpace: "nowrap" }}>
                    <Link href={ytWatch(m.video_id, m.offset_ms)} target="_blank" rel="noreferrer">
                      {fmtTimeUs(m.ts_us)}
                    </Link>
                  </TableCell>
                  <TableCell>
                    <Link component={RouterLink} to={`/accounts/${m.author_id}`}>
                      {m.display_name || m.author_id}
                    </Link>
                  </TableCell>
                  <TableCell>
                    <ScoreChip score={m.score} flagScore={flag_score} />
                  </TableCell>
                  <TableCell sx={{ maxWidth: 240 }}>
                    <Typography variant="body2" noWrap>
                      {m.channel_title}
                    </Typography>
                    <Link component={RouterLink} to={`/streams/${m.video_id}`} variant="caption" noWrap sx={{ display: "block" }}>
                      {m.stream_title}
                    </Link>
                  </TableCell>
                  <TableCell>
                    <ChatText text={m.raw_text} />
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Box>
      </Section>
    </>
  );
}
