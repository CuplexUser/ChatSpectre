# TODO

## Create report

A way to turn what ChatSpectre found into a document someone else can read: to hand to a channel's moderators, to
attach to a YouTube abuse report, or to keep as a record of a run. Not needed yet.

### What a report covers

Two kinds, sharing one renderer:

- **Account report** (from the account page): one account and, if it has any, its copy accounts.
  - Header: handle, channel ID and link, account created, subscribers, first seen, score and the flag threshold of
    the run it comes from, run ID and date.
  - Why this score: every rule that fired with its detail line and weight, as on the account page.
  - Copy accounts: the partners table (handle, link, score, texts shared with this account), and each shared text.
  - Evidence: a sample of its messages, each with time, stream title and a timestamped `youtube.com/watch?v=…&t=…s`
    link. Pick the messages behind the rules that fired: the reposted script lines, the talking points that come
    back across streams, the pasted long messages, the shared ring texts. Cap it (around 30), oldest first.
  - Streams and channels it was seen in, with message counts.
  - The disclaimer from the app: a high score means "worth a closer look", not proof.
- **Run report** (from the Runs page): every flagged account in one run.
  - Run summary: date, messages, accounts, streams, flagged count, settings that differ from the defaults.
  - Table of flagged accounts with score and rule chips, then the copy rings with members and shared texts.
  - Optionally a short section per flagged account (the account report without the evidence sample).

### How it would be set up

- **Backend:** a new `backend/chatspectre/api/routes_reports.py` with
  - `GET /api/reports/accounts/{author_id}?run_id=` and `GET /api/reports/runs/{run_id}`, returning one JSON
    object with everything the report shows, so the report never makes follow-up requests.
  - Reuse what exists: the author query in `routes_analysis.py`, `author_ring` / `_ring_partners` in
    `routes_tuning.py`, the stored `reasons` and `signals` in `author_features`. Pull the shared parts out into
    functions instead of copying them.
  - Evidence selection in a small pure function (`analysis/evidence.py`) that takes the account's messages and
    signals and returns the message IDs to show, with the rule each one backs. Easy to unit test.
- **Frontend:** a `/reports/accounts/:authorId` and `/reports/runs/:runId` route that renders a plain, print-ready
  page (no app sidebar, light theme forced, `@media print` styles, page breaks before each account). "Create report"
  buttons on the account page and the Runs page open it in a new tab.
- **Export formats**, in order of effort:
  1. Print to PDF from the browser: needs only the print stylesheet.
  2. Markdown download: render the same JSON to Markdown on the server
     (`GET /api/reports/…?format=md`), handy for pasting into a ticket or a chat.
  3. Self-contained HTML download (inline CSS, no scripts), if the PDF route turns out too fiddly.
- **Privacy:** reports name third-party accounts. Keep them local (no upload anywhere), and show the run date
  prominently so an old report is not mistaken for current data. Consider an option to leave out the handles of
  accounts that only appear as reply targets.
- **Tests:** evidence selection, the report JSON for a synthetic run (`synthetic.py` already seeds one), and the
  Markdown renderer against a snapshot.
