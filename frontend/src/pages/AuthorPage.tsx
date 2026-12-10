import Alert from "@mui/material/Alert";
import Box from "@mui/material/Box";
import Button from "@mui/material/Button";
import Chip from "@mui/material/Chip";
import Collapse from "@mui/material/Collapse";
import IconButton from "@mui/material/IconButton";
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
import KeyboardArrowDownIcon from "@mui/icons-material/KeyboardArrowDown";
import KeyboardArrowUpIcon from "@mui/icons-material/KeyboardArrowUp";
import OpenInNewIcon from "@mui/icons-material/OpenInNew";
import { useState } from "react";
import { BarChart } from "@mui/x-charts/BarChart";
import { ScatterChart } from "@mui/x-charts/ScatterChart";
import { Link as RouterLink, useParams } from "react-router";
import { useAuthor, useAuthorRing } from "../api/client";
import type { ModerationEvent, Ring, RingPartner } from "../api/types";
import { Disclaimer, fmtWeight, Loading, PageHeader, QueryError, ScoreChip, Section, StatTile } from "../components/common";
import { fmtAge, fmtDay, fmtNum, fmtOffset, fmtTimeUs, ytChannel, ytWatch } from "../lib/format";
import { useViz } from "../modeContext";
import { ChatText } from "../components/ChatText";

function iatLabel(upper: number | null, prev: number): string {
  const f = (s: number) => (s >= 60 ? `${s / 60}m` : `${s}s`);
  return upper === null ? `>${f(prev)}` : `≤${f(upper)}`;
}

export function AuthorPage() {
  const { authorId = "" } = useParams();
  const q = useAuthor(authorId);
  const ring = useAuthorRing(authorId);
  const viz = useViz();

  if (q.isPending) return <Loading />;
  if (q.error) return <QueryError error={q.error} />;
  const { author, features: f, streams, iat_histogram, typing, clusters, messages, moderation, score_history: history, flag_score } = q.data;
  const typed = typing.points.filter((p) => !p.fast);
  const pasted = typing.points.filter((p) => p.fast);
  const pointLabel = (points: typeof typing.points) => (_: unknown, { dataIndex }: { dataIndex: number }) => {
    const p = points[dataIndex];
    if (!p) return "";
    const excerpt = p.text.length > 70 ? `${p.text.slice(0, 69)}…` : p.text;
    return `${p.chars} chars ${fmtNum(p.gap_s, 1)} s after the previous message (${fmtNum(p.chars / p.gap_s, 1)} chars/s): “${excerpt}”`;
  };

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
        <StatTile
          label="High score"
          value={history.runs ? <ScoreChip score={history.high} flagScore={flag_score} /> : "–"}
          hint={history.high_at ? `first on ${fmtDay(history.high_at)}` : undefined}
        />
        <StatTile
          label="Mean score"
          value={history.runs ? <ScoreChip score={history.mean} flagScore={flag_score} /> : "–"}
          hint={history.runs ? `over ${history.runs} analysis run${history.runs > 1 ? "s" : ""}` : undefined}
        />
        <StatTile label="Messages" value={fmtNum(f?.msg_count ?? messages.length)} hint={f?.rate_per_min ? `${fmtNum(f.rate_per_min, 2)}/min while active` : undefined} />
        <StatTile label="Account created" value={author.created_at ? fmtDay(author.created_at) : "–"} hint={f?.account_age_days != null ? `${fmtAge(f.account_age_days)} old when first seen` : "not looked up yet"} />
        <StatTile
          label="Subscribers"
          value={author.subs_hidden ? "hidden" : fmtNum(author.subscriber_count)}
          hint={author.video_count != null ? `${fmtNum(author.video_count)} uploads` : undefined}
        />
        <StatTile label="Timing CV" value={fmtNum(f?.iat_cv, 2)} hint={f?.iat_median_s ? `median gap ${fmtNum(f.iat_median_s)} s` : undefined} />
        <StatTile label="Seen on" value={`${f?.channels_seen ?? new Set(streams.map((s) => s.channel_id)).size} ch.`} hint={`${streams.length} streams`} />
        <StatTile
          label="Characters"
          value={fmtNum(f?.total_chars ?? null)}
          hint={f?.stream_chars_ratio != null ? `${fmtNum(f.stream_chars_ratio, 1)}× the median account in its busiest stream` : undefined}
        />
        <StatTile
          label="Pasted"
          value={f?.fast_long_msgs != null ? `${f.fast_long_msgs} / ${f.long_msgs ?? 0}` : "–"}
          hint="long messages faster than typing"
        />
        <StatTile
          label="Reposts"
          value={f?.repeated_texts != null ? `${f.repeated_texts} texts` : "–"}
          hint={
            f?.repeated_texts
              ? `${f.rotating_repeats ?? 0} rotated, ${f.ordered_repeats ?? 0} in order, max ${f.max_repeats}× one text`
              : "reposts nothing"
          }
        />
        <StatTile
          label="Replies"
          value={f?.replies_sent != null ? `${f.replies_received} in / ${f.replies_sent} out` : "–"}
          hint={f?.replies_sent != null ? `from ${f.repliers} accounts, to ${f.reply_partners}` : undefined}
        />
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
                <ListItemText primary={r.detail} secondary={r.weight ? `${r.rule} · ${fmtWeight(r.weight)}` : r.rule} />
              </ListItem>
            ))}
          </List>
        )}
        <Disclaimer />
      </Section>

      {moderation.length > 0 && <Moderation events={moderation} />}

      {ring.data && <CopyAccounts ring={ring.data} authorId={author.author_id} flagScore={flag_score} />}

      {typing.points.length > 0 && (
        <Section title="Message length vs time since the previous message">
          <Typography variant="body2" sx={{ color: "text.secondary", mb: 1 }}>
            Nobody types a long message in a few seconds. Orange points are messages of {typing.long_msg_chars}+ characters
            that arrived faster than {typing.max_typing_cps} characters per second after the account's previous message:
            pasted from somewhere or generated.
          </Typography>
          <Box sx={{ height: 300 }}>
            <ScatterChart
              skipAnimation
              xAxis={[{ scaleType: "log", label: "Seconds since previous message (log scale)", valueFormatter: (v: number) => fmtNum(v, v < 10 ? 1 : 0) }]}
              yAxis={[{ label: "Message length (characters)", width: 55, min: 0 }]}
              series={[
                {
                  label: "Typed in time",
                  color: viz.series1,
                  markerSize: 4,
                  data: typed.map((p, i) => ({ id: `t${i}`, x: p.gap_s, y: p.chars })),
                  valueFormatter: pointLabel(typed),
                },
                {
                  label: "Faster than typing",
                  color: viz.series2,
                  markerSize: 4,
                  data: pasted.map((p, i) => ({ id: `p${i}`, x: p.gap_s, y: p.chars })),
                  valueFormatter: pointLabel(pasted),
                },
              ]}
              grid={{ horizontal: true, vertical: true }}
            />
          </Box>
        </Section>
      )}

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
              // Times before 0 are from the waiting room, which can open a day ahead: the bar starts with the stream.
              const first = Math.max(s.first_ms ?? 0, 0);
              const left = (first / dur) * 100;
              const width = Math.max(((Math.max(s.last_ms ?? 0, 0) - first) / dur) * 100, 0.8);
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
                      <ChatText text={c.exemplar_text} />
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
                  <TableCell sx={{ textDecoration: m.deleted ? "line-through" : undefined }}>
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

/** Which of its messages moderators removed, and where. */
function Moderation({ events }: { events: ModerationEvent[] }) {
  const bans = events.filter((e) => e.kind === "banned").length;
  const deleted = events.length - bans;
  const summary = [
    deleted && `${deleted} message${deleted > 1 ? "s" : ""} deleted`,
    bans && `banned or timed out ${bans === 1 ? "once" : `${bans} times`}`,
  ].filter(Boolean);
  return (
    <Section title={`Moderated: ${summary.join(", ")}`}>
      <Box sx={{ maxHeight: 420, overflow: "auto" }}>
        <Table size="small" stickyHeader>
          <TableHead>
            <TableRow>
              <TableCell>When</TableCell>
              <TableCell>Channel</TableCell>
              <TableCell>Stream</TableCell>
              <TableCell>What</TableCell>
              <TableCell>Message</TableCell>
            </TableRow>
          </TableHead>
          <TableBody>
            {events.map((e, i) => (
              <ModerationRow key={i} event={e} />
            ))}
          </TableBody>
        </Table>
      </Box>
    </Section>
  );
}

/** A ban takes down everything the account wrote in that stream, so only its last message shows until opened. */
function ModerationRow({ event: e }: { event: ModerationEvent }) {
  const [open, setOpen] = useState(false);
  const shown = open ? e.messages : e.messages.slice(-1);
  const more = e.messages.length - 1;
  const cell = { verticalAlign: "top" };
  const cut = { ...cell, maxWidth: 220, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" };
  return (
    <TableRow hover>
      <TableCell sx={{ ...cell, whiteSpace: "nowrap" }}>{e.ts_us === null ? "–" : fmtTimeUs(e.ts_us)}</TableCell>
      <TableCell sx={cut}>{e.channel_title}</TableCell>
      <TableCell sx={cut}>
        <Link component={RouterLink} to={`/streams/${e.video_id}`}>
          {e.stream_title ?? e.video_id}
        </Link>
      </TableCell>
      <TableCell sx={{ ...cell, whiteSpace: "nowrap" }}>{e.kind === "banned" ? "Banned or timed out" : "Deleted"}</TableCell>
      <TableCell sx={{ ...cell, overflowWrap: "anywhere" }}>
        {e.messages.length === 0 && (
          <Typography variant="body2" sx={{ color: "text.secondary" }}>
            None of its messages in this stream were recorded.
          </Typography>
        )}
        {shown.map((m) => (
          <Box key={m.message_id}>
            <Link href={ytWatch(e.video_id, m.offset_ms)} target="_blank" rel="noreferrer" sx={{ mr: 1, fontVariantNumeric: "tabular-nums" }}>
              {fmtOffset(m.offset_ms)}
            </Link>
            <ChatText text={m.raw_text} />
          </Box>
        ))}
        {more > 0 && (
          <Button size="small" onClick={() => setOpen(!open)} sx={{ mt: 0.5, ml: -0.5 }}>
            {open ? "Show only the last message" : `Show ${more} earlier message${more > 1 ? "s" : ""}`}
          </Button>
        )}
      </TableCell>
    </TableRow>
  );
}

/** Every account that posts the same texts as this one, with the texts, and the rest of its copy ring. */
function CopyAccounts({ ring, authorId, flagScore }: { ring: Ring; authorId: string; flagScore: number }) {
  const partners = ring.partners ?? [];
  const linked = new Set(partners.map((p) => p.author_id));
  const others = ring.members.filter((m) => m.author_id !== authorId && !linked.has(m.author_id));
  const plural = partners.length === 1 ? "account posts" : "accounts post";
  return (
    <Section
      title={`Copy accounts: ${partners.length} ${plural} the same texts as this one`}
      actions={
        <Link component={RouterLink} to={`/rings#ring-${ring.ring_id}`} variant="body2">
          See the whole ring ({ring.n_members} accounts, {ring.n_texts} texts)
        </Link>
      }
    >
      {partners.length > 0 && (
        <Box sx={{ overflowX: "auto" }}>
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell sx={{ width: 40 }} />
                <TableCell>Account</TableCell>
                <TableCell>Score</TableCell>
                <TableCell align="right">Same texts</TableCell>
                <TableCell align="right">Msgs</TableCell>
                <TableCell>Created</TableCell>
                <TableCell>Example</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {partners.map((p) => (
                <PartnerRow key={p.author_id} partner={p} flagScore={flagScore} />
              ))}
            </TableBody>
          </Table>
        </Box>
      )}
      {others.length > 0 && (
        <>
          <Typography variant="body2" sx={{ color: "text.secondary", mt: partners.length ? 2 : 0, mb: 1 }}>
            In the same ring through other accounts, without a text in common with this one:
          </Typography>
          <Stack direction="row" sx={{ flexWrap: "wrap", gap: 1 }}>
            {others.map((m) => (
              <Chip
                key={m.author_id}
                component={RouterLink}
                to={`/accounts/${m.author_id}`}
                clickable
                size="small"
                variant="outlined"
                label={m.display_name ?? m.author_id}
              />
            ))}
          </Stack>
        </>
      )}
    </Section>
  );
}

function PartnerRow({ partner: p, flagScore }: { partner: RingPartner; flagScore: number }) {
  const [open, setOpen] = useState(false);
  const label = open ? "Hide the shared texts" : `Show all ${p.texts.length} shared texts`;
  return (
    <>
      <TableRow hover sx={{ "& > td": { borderBottom: open ? "unset" : undefined } }}>
        <TableCell>
          <Tooltip title={label}>
            <IconButton size="small" aria-label={label} onClick={() => setOpen(!open)}>
              {open ? <KeyboardArrowUpIcon fontSize="small" /> : <KeyboardArrowDownIcon fontSize="small" />}
            </IconButton>
          </Tooltip>
        </TableCell>
        <TableCell sx={{ maxWidth: 220, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
          <Link component={RouterLink} to={`/accounts/${p.author_id}`}>
            {p.display_name ?? p.author_id}
          </Link>
        </TableCell>
        <TableCell>
          <ScoreChip score={p.score} flagScore={flagScore} />
        </TableCell>
        <TableCell align="right" sx={{ fontVariantNumeric: "tabular-nums" }}>
          {p.shared_with}
        </TableCell>
        <TableCell align="right" sx={{ fontVariantNumeric: "tabular-nums" }}>
          {fmtNum(p.msg_count)}
        </TableCell>
        <TableCell sx={{ whiteSpace: "nowrap" }}>{p.missing ? "gone" : fmtDay(p.created_at)}</TableCell>
        <TableCell sx={{ maxWidth: 360, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
          <ChatText text={p.texts[0] ?? ""} />
        </TableCell>
      </TableRow>
      <TableRow>
        <TableCell colSpan={7} sx={{ py: 0, ...(open ? {} : { borderBottom: "none" }) }}>
          <Collapse in={open} unmountOnExit>
            <List dense disablePadding sx={{ py: 1, pl: 5 }}>
              {p.texts.map((t, i) => (
                <ListItem key={i} disableGutters sx={{ overflowWrap: "anywhere" }}>
                  <ListItemText primary={<ChatText text={t} />} />
                </ListItem>
              ))}
            </List>
          </Collapse>
        </TableCell>
      </TableRow>
    </>
  );
}
