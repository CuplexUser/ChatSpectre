import Alert from "@mui/material/Alert";
import Box from "@mui/material/Box";
import Chip from "@mui/material/Chip";
import Link from "@mui/material/Link";
import Stack from "@mui/material/Stack";
import Table from "@mui/material/Table";
import TableBody from "@mui/material/TableBody";
import TableCell from "@mui/material/TableCell";
import TableHead from "@mui/material/TableHead";
import TableRow from "@mui/material/TableRow";
import Typography from "@mui/material/Typography";
import { Link as RouterLink } from "react-router";
import { useRings } from "../api/client";
import type { Ring } from "../api/types";
import { Loading, PageHeader, QueryError, ScoreChip, Section } from "../components/common";
import { fmtDay, fmtNum, fmtTimeUs } from "../lib/format";
import { ChatText, useChatTextPlain } from "../components/ChatText";

export function RingsPage() {
  const q = useRings();

  return (
    <>
      <PageHeader
        title="Copy rings"
        subtitle="Groups of accounts that each post several of the same distinct texts. One shared phrase is a coincidence; the same handful of unusual lines from several accounts usually means one operator."
      />
      {q.isPending && <Loading />}
      {q.error && <QueryError error={q.error} />}
      {q.data && q.data.items.length === 0 && (
        <Alert severity="info">No copy rings in the latest run. Rings appear once two accounts share at least two distinct texts.</Alert>
      )}
      {q.data?.items.map((ring) => <RingCard key={ring.ring_id} ring={ring} flagScore={q.data.flag_score} />)}
    </>
  );
}

function RingCard({ ring, flagScore }: { ring: Ring; flagScore: number }) {
  const texts = ring.texts ?? [];
  const plain = useChatTextPlain();
  return (
    <Section
      title={
        <span id={`ring-${ring.ring_id}`}>
          {ring.n_members} accounts · {ring.n_texts} shared texts · {fmtNum(ring.n_messages)} messages
        </span>
      }
      actions={
        ring.first_ts_us && ring.last_ts_us ? (
          <Typography variant="body2" sx={{ color: "text.secondary" }}>
            {fmtTimeUs(ring.first_ts_us)} – {fmtTimeUs(ring.last_ts_us)}
          </Typography>
        ) : undefined
      }
    >
      <Stack direction="row" sx={{ flexWrap: "wrap", gap: 0.75, mb: 2 }}>
        {(ring.channels ?? []).map((c) => (
          <Chip key={c.channel_id} size="small" variant="outlined" label={c.title} />
        ))}
      </Stack>
      <Stack sx={{ gap: 3 }}>
        <Box sx={{ minWidth: 0, maxWidth: 760, overflowX: "auto" }}>
          <Typography variant="overline" sx={{ color: "text.secondary" }}>
            Members
          </Typography>
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell>Account</TableCell>
                <TableCell>Score</TableCell>
                <TableCell align="right">Shared</TableCell>
                <TableCell align="right">Msgs</TableCell>
                <TableCell>Created</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {ring.members.map((m) => (
                <TableRow key={m.author_id} hover>
                  <TableCell sx={{ maxWidth: 220, overflow: "hidden", textOverflow: "ellipsis", whiteSpace: "nowrap" }}>
                    <Link component={RouterLink} to={`/accounts/${m.author_id}`}>
                      {m.display_name ?? m.author_id}
                    </Link>
                  </TableCell>
                  <TableCell>
                    <ScoreChip score={m.score} flagScore={flagScore} />
                  </TableCell>
                  <TableCell align="right" sx={{ fontVariantNumeric: "tabular-nums" }}>
                    {m.shared_texts}
                  </TableCell>
                  <TableCell align="right" sx={{ fontVariantNumeric: "tabular-nums" }}>
                    {fmtNum(m.msg_count)}
                  </TableCell>
                  <TableCell sx={{ whiteSpace: "nowrap" }}>{m.missing ? "gone" : fmtDay(m.created_at)}</TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Box>
        <Box sx={{ minWidth: 0, overflowX: "auto" }}>
          <Typography variant="overline" sx={{ color: "text.secondary" }}>
            Shared texts
          </Typography>
          <Table size="small">
            <TableHead>
              <TableRow>
                <TableCell>Text</TableCell>
                <TableCell align="right" sx={{ width: 90 }}>Accounts</TableCell>
                <TableCell align="right" sx={{ width: 70 }}>Times</TableCell>
              </TableRow>
            </TableHead>
            <TableBody>
              {texts.map((t, i) => (
                <TableRow key={i}>
                  <TableCell title={plain(t.text)} sx={{ overflowWrap: "anywhere" }}>
                    <Box sx={{ display: "-webkit-box", WebkitLineClamp: 3, WebkitBoxOrient: "vertical", overflow: "hidden" }}>
                      <ChatText text={t.text} />
                    </Box>
                  </TableCell>
                  <TableCell align="right" sx={{ fontVariantNumeric: "tabular-nums" }}>
                    {t.n_authors}
                  </TableCell>
                  <TableCell align="right" sx={{ fontVariantNumeric: "tabular-nums" }}>
                    {t.n_msgs}
                  </TableCell>
                </TableRow>
              ))}
            </TableBody>
          </Table>
        </Box>
      </Stack>
    </Section>
  );
}
