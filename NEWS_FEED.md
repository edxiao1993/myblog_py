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

AI sources: 36kr (including discovery for 8点1氪), Hugging Face Daily Papers and
leaderboard discovery, arXiv cs.AI/cs.CL, GitHub Trending, Google DeepMind, InfoQ,
O'Reilly, AWS, OpenAI and Anthropic. Huxiu is no longer collected or retained in
the current feed (historical daily snapshots are not rewritten).

Economy sources: STCN, CNFIN, SEC EDGAR, Yahoo Finance, FRED, Financial Times,
Bloomberg, WSJ, Seeking Alpha, Substack Finance, 有知有行 and 雪球. Substack uses
broad finance/economy discovery rather than an author-specific subscription list.
SEC covers recent filings broadly, not selected companies; FRED covers releases,
not stock prices or generated economic analysis. Paywalls are not bypassed.

Native collectors are attempted for Hugging Face Daily Papers (public JSON API)
and GitHub Trending (public daily page). GitHub results are dated *collection
snapshots*, not repository publication dates, and are labelled accordingly.
Leaderboard discovery finds recently indexed leaderboard pages/articles; it does
not compute or verify model rankings. Native RSS is attempted for arXiv, DeepMind,
SEC, Yahoo Finance, FRED, FT, WSJ and Seeking Alpha in addition to the original RSS
sources. Set `NEWS_USER_AGENT` to a descriptive application identity with a real
contact address for publishers such as SEC; do not put credentials in it.

Only supplied summaries and links are stored, not full article bodies. Collection
resolves Google News article links to publisher URLs when available and retries
unresolved entries while they are still current. No summaries are invented when unavailable.
Items must have a timezone-aware publication date within the last three days;
undated, older, and future-dated articles are excluded. GitHub ranking snapshots
are explicitly labelled with collection time instead of a publication time.
This rolling window accommodates indexing delays; it does not guarantee the
latest article has been indexed. Each source retains only its 3 newest entries, preventing
high-volume sources from crowding out smaller ones. Results are deduplicated by
source and URL and sorted by publication time (collection time for snapshots).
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
