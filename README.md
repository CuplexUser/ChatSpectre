# ChatSpectre

A research tool for mapping bot activity in YouTube live chats. You add channels, pick which live or
past streams to record, and ChatSpectre stores every chat message in SQLite. It then looks for:

- **Scripted timing.** Accounts that post at near-constant intervals (low coefficient of variation of the gaps between their messages), and bursts.
- **Paraphrase clusters.** The same message reworded and posted by different accounts, grouped by sentence-embedding similarity (`all-MiniLM-L6-v2`) rather than exact matching.
- **Topic-triggered joins.** Accounts whose first message lands right after a topic mark you set, compared with chance.
- **Cross-stream overlap.** The same channel IDs turning up across different shows and channels.
- **Account metadata.** Creation date and subscriber count from the YouTube Data API. Terminated accounts are noted, and so are moderator deletions and bans seen during live capture.

Each account gets an explainable score made of the rules that fired. **A flag means "worth a closer look",
not "proven bot".**

## Architecture

```
backend/   Python 3.12 · FastAPI · chat-downloader · sentence-transformers · SQLite (WAL)
  chatspectre/api/        REST API used by the dashboard
  chatspectre/worker.py   long-running worker: polls channels, records chats, runs jobs
  chatspectre/collect/    stream discovery (RSS + Data API), recorder, account lookup
  chatspectre/analysis/   features, embeddings, clustering, topic timing, overlap, scoring
frontend/  React · TypeScript · MUI · MUI X (DataGrid, Charts) · TanStack Query · Vite · pnpm
data/      chatspectre.db (gitignored)
```

The API only records what you asked for in the database. The worker does the actual work, so you can
restart the API without interrupting a live capture.

**YouTube quota.** Chat collection uses chat-downloader and costs no quota. The Data API is used for:

| Call | Cost |
|---|---|
| Resolving a channel | 1 unit |
| Checking stream status | 1 unit per 50 videos (new videos are found through the free RSS feed) |
| Looking up accounts | 1 unit per 50 accounts |

`search.list` is never used. The daily quota is 10,000 units.

## Setup

Prerequisites:
- [uv](https://docs.astral.sh/uv/)
- Node 22+ with pnpm
- A YouTube Data API v3 key

```sh
cp .env.example .env            # then add YOUTUBE_API_KEY
cd backend && uv sync
cd ../frontend && pnpm install
```

## Running

Start everything with one command from the repo root:

```sh
start.cmd        # Windows (or double-click it)
./start.sh       # macOS / Linux
```

This starts the API (http://127.0.0.1:8000, docs at /docs), the worker (discovery, recording, analysis jobs) and
the dashboard, shows their output in one window with a prefix per service, and opens http://localhost:5173 once
everything is up. **Ctrl+C stops all three**, including their child processes, and the worker saves what it is
recording first. Options: `--no-browser`, `--no-worker` (only browse data), `--api-port N`, `--web-port N`.

To run the parts separately, for example to restart only one of them while developing:

```sh
cd backend && uv run uvicorn chatspectre.api.main:app --reload --port 8000   # API
cd backend && uv run chatspectre-worker                                       # worker
cd frontend && pnpm dev                                                       # dashboard
```

### Workflow

1. **Channels:** add a channel by `@handle`, URL or channel ID. Its recent streams are discovered automatically.
   Switch **Watch** off to stop polling a channel: its streams disappear from the list, except the ones you recorded.
   Pick the channel in the filter on the Streams page to see them all.
2. **Streams:** click **Record** on live and upcoming streams, or **Fetch replay** on finished ones.
   Live capture is better: replays no longer contain messages that moderators deleted. An upcoming stream is recorded
   from its waiting room on, since chat opens well before the video; those messages get negative stream times.
3. **Stream detail:** click the timeline to add topic marks, or import chapters from the video description.
4. **Overview:** click **Look up accounts** to fetch account ages. This also runs automatically after each recording.
5. **Analysis runs:** start a run. Then explore **Accounts**, **Copy rings**, **Paraphrase clusters** and **Cross-channel overlap**.
   Scores change from run to run, so each account also keeps its highest and its mean score over all runs. The account
   page lists the messages moderators removed, with the stream and channel.
6. **Tuning:** switch rules on and off, change their weights and thresholds, and see right away how the latest run would
   score: flagged counts, the score distribution, any two signals plotted against each other, and which accounts get
   flagged or dropped. **Run analysis with these settings** starts a new run with them; nothing changes until then.
   This is the only place to change settings: a run started from **Analysis runs** keeps those of the latest finished run.

### What adds to a score

An account is flagged at 2.5 or more (each run records its own threshold). Every rule that fires is listed on the account
page with the numbers behind it. Default thresholds live in `AnalysisParams` in `backend/chatspectre/config.py` and
default weights in `RULE_WEIGHTS` in `backend/chatspectre/analysis/scoring.py`; the **Tuning** page overrides both, and
later runs keep what it set.

| Rule | Weight | Fires when |
|---|---|---|
| copy ring | 3.0 | posts 2+ of the same distinct texts (4+ words, emoji ignored) as another account |
| look-alike names | 1.0 | a ring member's handle resembles this one, like `@Sam-a1b2c` and `@Sam-x9y8z` (supporting) |
| pasted / pasted a lot | 1.5 / 2.5 | 3+ / 8+ long messages (80+ chars) arrive faster than 8 chars/s after the account's previous message |
| high / heavy volume | 1.0 / 2.0 | 1,500+ / 3,000+ characters in one stream and 10× / 25× the stream's median account (supporting) |
| repeating script | 3.0 | reposts 3+ different texts in rotation, coming back 3+ minutes later, in the same order |
| rotates canned msgs | 2.0 | reposts 3+ different texts in rotation (A…B…A), 3+ minutes apart, in no fixed order |
| talking points / many talking points | 1.0 / 2.0 | 3+ / 5+ lines, as is or reworded, each come back in 3+ streams, recurring lines turn up in 8+ / 15+ streams, and they are 30+ messages and 40%+ of all it posts |
| ignores replies | 1.0 / 2.0 | 5+ replies from 3+ accounts / 15+ from 8+, never replies to anyone, and 30%+ of its messages are long |
| polished prose | 1.0 | 5+ long messages, 80%+ of them capitalized, punctuated, with no slang, emoji or casual spelling |
| em-dashes | 1.0 | 2+ messages put an em-dash between words |
| paraphrase-heavy / paraphrases | 2.0 / 1.0 | many of its messages are rewordings that 3+ accounts share |
| regular timing | 2.0 | 8+ messages at near-constant intervals |
| burst | 1.0 | 8+ messages and 400+ characters within 60 s (quick one-word fragments are just fast typing) |
| topic-triggered | 1.5 | keeps joining right after a topic mark |
| cross-channel | 0.75 | seen on 3+ channels (supporting) |
| moderated | 1.0 | messages deleted or account banned while recording live |
| account gone | 1.5 | the channel has been terminated or hidden |
| young / brand-new account | 1.0 / 1.5 | under 60 / 7 days old (supporting) |
| converses | −1.5 | replied to 3+ different accounts: real viewers talk to each other, scripts rarely do |
| pays super chats | −1.0 | paid for 3+ super chats |
| fixes typos | −1.5 | 2+ corrections like "they*" right after its own message |
| copies by hand | −1.5 | a large share of its long messages are passages split mid-sentence over several messages, or have line breaks lost in copying ("togetherPushing") |

Rules marked *supporting* (volume, cross-channel, account age, look-alike names) only count when another behavior
rule also fired: plenty of real viewers are prolific, new, or follow a genre across channels.

Reposting a single catchphrase ("hit the like button") does not count, and neither does re-pasting a block several
times in a row: repeats only score when several different messages come back over the course of the stream.
A passage split over several messages counts as one paste. Reposts are also left out of the paste-speed and volume counts, and near-identical copies (a
changed greeting, a typo fixed) count as the same text.

## Trying it without YouTube

A seeder builds a database with planted bots. They post at a fixed interval, reword a campaign message,
have young accounts, join after a topic mark and show up on several channels.

```sh
cd backend
uv run python scripts/seed_synthetic.py --db ../data/synthetic.db --analyze
CHATSPECTRE_DB=../data/synthetic.db uv run uvicorn chatspectre.api.main:app --port 8000
```

The script exits non-zero unless the flagged set is exactly the set of planted bots.

## Tests

```sh
cd backend && uv run pytest        # features, clustering, topic timing, scoring, ingest, end-to-end pipeline
cd frontend && pnpm build          # type-check + production build
```

## Notes and limits

- chat-downloader reads YouTube's internal chat endpoints and can break when YouTube changes them. It sits
  behind the `ChatSource` interface in `collect/recorder.py`, so another library can be swapped in.
- chat-downloader 0.2.8 no longer works on current YouTube pages without help. `collect/yt_compat.py` patches it
  at runtime:
  - YouTube sometimes serves a "confirm you're not a bot" watch page with no player data. The live/past status
    then comes from the Data API, or from the page's "watching now" flag.
  - The chat-view tokens on the watch page are placeholders now. The shim takes the page's default continuation
    and switches it to the unfiltered **Live chat** view. Top chat hides exactly the spam this tool looks for.
  - The first batch of messages is fetched through the `get_live_chat(_replay)` API, because the old init page
    returns an error.
  - Videos whose chat replay is turned off fail at once with `ChatDisabled` instead of being retried.
  Each patch only takes effect when the original code comes up empty, so upgrading chat-downloader is safe. If
  recording breaks again, check this file first (`uv run pytest tests/test_yt_compat.py` covers the token logic).
- Embedding and clustering run in memory. numpy handles a few hundred thousand unique messages. Beyond that,
  swap FAISS into `analysis/clusters.knn_edges`.
- The data includes public channel IDs and chat messages. Keep `data/` private and follow YouTube's Terms of
  Service and your institution's research-ethics rules.
