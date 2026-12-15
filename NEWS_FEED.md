# Shared news feed

`/news` requires the existing website login. All users see the same feed; no news
is written to the database. The mobile-friendly page has English and Chinese
controls, but titles and supplied summaries are never translated.

Files (already ignored by Git):
- `data/news/YYYY-MM-DD.json`: daily snapshot, refreshed in place twice daily.
- `data/news/latest.json`: current snapshot used by the page.
- Hidden lock and slot files: prevent duplicate work across same-host workers.

The app schedules collection at 08:10 and 20:10 Asia/Shanghai while running.
On startup it catches up the most recent slot. Polling resolution is one minute.
Gunicorn hooks start collection even without web requests; a plain WSGI server
starts it on its first request. Set `NEWS_ENABLED=false` to disable collection.
Do not run a second cron task. Persistent writable `data/` storage is required.
All workers must share the same directory; multi-host scheduling is not supported.

## Collection limitations

The DeepSeek search tool used during planning is not an application API. This
initial implementation uses public RSS/APIs and Google News RSS discovery without
API keys. A failed or empty direct feed falls back to discovery. Google News may
be inaccessible in China. Source failures appear explicitly on the page; source
access must also be tested on the actual deployment server.

The main briefing includes up to two stories each from OpenAI, Anthropic,
Google DeepMind and WSJ, and three each from 36氪, InfoQ, Bloomberg, Financial
Times and 中国金融信息网. The maximum is 23 stories.

`/news?tab=research` includes up to three items each from Hugging Face Daily
Papers, arXiv cs.AI and cs.CL, GitHub Trending, FRED, 证券时报 and Yahoo Finance.
GitHub uses only the daily ranking page to avoid unrelated search results.
The source status and JSON download cover both views. The download contains
the stored snapshot, so changes to collection rules appear there after refresh.

Only supplied summaries and links are stored, not full article bodies. Collection
resolves Google News article links to publisher URLs when available and retries
unresolved entries while they are still current. No summaries are invented when unavailable.
Items must have a timezone-aware publication date within the last three days;
undated, older, and future-dated articles are excluded. GitHub ranking snapshots
are explicitly labelled with collection time instead of a publication time.
This rolling window accommodates indexing delays; it does not guarantee the
latest article has been indexed. Stories are ranked by time, with a six-hour
boost for selected AI and economic headlines and a twelve-hour penalty for
promotions and routine stock moves. Matching links and near-identical headlines
are deduplicated before applying publisher limits.
Missing-title pages and generic live-stream reservation entries are rejected.
Summaries identical to headlines are omitted rather than shown as duplicate text.
Source failures preserve existing items within that window; daily snapshots remain
on disk. Older snapshots are not automatically deleted.

The configured sites include general technology/business reporting, not just AI
agents. Feed selection is in `services/news_feed.py`. There is no external
DeepSeek or Jina integration yet, and no claim of live access to every source.

## RSS feeds stream

`/news?tab=rss` is a separate, login-only view with all 60 supplied subscriptions
in `config/rss-feeds.tsv`. The malformed OPML's Engineering group was closed
before Technology Media; no subscription URLs were changed. Source titles remain
in their original language; category and interface labels are localized.

The page reads the shared cache immediately and never fetches feeds on GET.
Use Refresh all sources or a source's Refresh button to launch background refresh
via a CSRF-protected POST. Four fetches run concurrently, with the existing
15-second socket timeout and 2 MB response limit. Polling updates the page after
the job ends. A cross-worker file lock prevents overlapping refresh jobs; while
one job runs, other refresh requests reuse its progress instead of launching more.
These jobs are best-effort within the web worker, not a durable external queue.
A worker restart may interrupt a refresh; cached files survive and manual retry
is safe. There is no automatic RSS schedule or search fallback in this tab.

Each source stores three newest dated entries in `data/news/rss/<source-id>.json`,
including older entries from quiet blogs/podcasts (no three-day cutoff). Failed
fetches preserve the last successful content and timestamp. Successful empty
feeds clear that source's items and are labelled separately from failures. Raw
HTML is stripped; original titles, plain-text excerpts and links are escaped in
templates. Images, media playback, and full article bodies are not downloaded.

Keep `config/rss-feeds.tsv` packaged with deployments. Only allowlisted catalog
sources can be refreshed; the browser cannot submit arbitrary fetch URLs.
The supplied list includes Huxiu in this RSS tab only, not scheduled news discovery.

## Tests

Activate the project environment, then run:

```sh
source /home/developer/devenv/bin/activate
python -m unittest discover -s tests -p 'test_news_feed.py'
python -m unittest discover -s tests -p 'test_rss_stream.py'
python -m unittest discover -s tests -p 'test_i18n.py'
python -m unittest discover -s tests -p 'test_home_routes.py'
```
