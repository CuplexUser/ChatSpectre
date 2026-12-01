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

Use three terminals:

```sh
# 1. API (http://127.0.0.1:8000, docs at /docs)
cd backend && uv run uvicorn chatspectre.api.main:app --reload --port 8000

# 2. Worker: discovery, recording, analysis jobs
cd backend && uv run chatspectre-worker

# 3. Dashboard (http://localhost:5173)
cd frontend && pnpm dev
```

### Workflow

1. **Channels:** add a channel by `@handle`, URL or channel ID. Its recent streams are discovered automatically.
2. **Streams:** click **Record** on live streams, **Record when live** on upcoming ones, or **Fetch replay** on finished ones.
   Live capture is better: replays no longer contain messages that moderators deleted.
3. **Stream detail:** click the timeline to add topic marks, or import chapters from the video description.
4. **Overview:** click **Look up accounts** to fetch account ages. This also runs automatically after each recording.
5. **Analysis runs:** start a run, adjusting thresholds if needed. Then explore **Accounts**, **Paraphrase clusters** and **Cross-channel overlap**.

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
