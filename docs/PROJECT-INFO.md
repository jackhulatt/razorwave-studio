# Razorwave Studio | Project information and résumé notes

**December 2026 snapshot** · [README](../README.md) · [Deployment guide](DEPLOY.md) · [Reporting coverage](SEARCH.md)

Razorwave Studio helps a solo gaming creator run a livestream and decide which videos
to make next. On Windows, a replay file can trigger a battle summary for OBS. After
publication, the analytics pipeline measures how each upload performed against similar
work on the channel.

## Where each application runs

**Razorwave Studio** is the private channel website planned for the VPS. It brings together YouTube
analytics, strategy, the Notion planner, editorial standards and operating procedures. It can show
how a published livestream performed using YouTube data.

**Razorwave Live** runs on demand on the Windows streaming PC. OBS control, microphones, audio
presets, overlays, hotkeys, ship selection, chaos and replay processing stay local. Live must work
when the VPS is offline. A future Setup page in Live will bring streaming settings together.

The website has no streaming controls or device settings. It requires no connection to Live.
Wargaming account snapshots come directly from the API.

## System connections

Solid arrows show implemented data flows. Dotted arrows show the proposed web platform.
Streamlit and the local website currently read the same underlying analytics schema independently.

```mermaid
flowchart LR
    Y[YouTube Data and Analytics APIs] --> P[Python collection jobs]
    R[YouTube Reporting API] -->|Optional bulk reports| P
    W[Wargaming API] --> S[Account snapshots]
    P --> D[(DuckDB)]
    S --> D
    D --> A[Streamlit analytics]
    D --> B[Strategy rules]
    B --> H[Offline HTML briefing]
    D --> E[Weekly reports and Parquet exports]
    B --> L[Local Studio website]
    N[Notion planner and handbook] --> L
    L -->|Explicit planner saves| N
    L -.-> U[Authenticated VPS website]
    U -.-> C[Mac, Windows and mobile browsers]
```

### What runs today

| Component | Engineering decision | Evidence |
|---|---|---|
| Collection | Refresh recent YouTube data to pick up revisions. Collect optional bulk reports and Wargaming snapshots separately. | [Scheduler](../analytics/__main__.py), [pipeline](../analytics/pipeline.py), [bulk imports](../analytics/bulk.py) |
| Storage | Use DuckDB for historical queries and write a consistent database copy for analysis on another machine. | [Schema and views](../analytics/db.py), [copy job](../analytics/pipeline.py) |
| Analytics | Seven Streamlit tabs cover monetisation, formats, upload timing, retention, playback, the video catalogue and search. Weekly Markdown reports summarise trends and data coverage. | [Dashboard](../dashboard/app.py), [weekly report](../analytics/strategy.py) |
| Strategy | Generate an interactive HTML snapshot with channel trends, peer comparisons, a searchable library and a browser-local planner. | [Rules](../analytics/brief.py), [interface](../dashboard/brief/), [tests](../tests/test_brief.py) |
| Live production | Watch replay files, extract battle results and coordinate OBS scenes and browser overlays. Keep gameplay controls on Windows. | [Replay reader](../live/replays/), [OBS integration](../live/obs.py), [session logic](../live/session.py) |

### Example decision to discuss in an interview

Should a strong ship guide get a follow-up? Comparing lifetime totals favours older
videos. The briefing instead compares watch hours over each upload’s first 28 reported
calendar days, starting on its publication date. It requires all 28 days and at least
three other public uploads in the same game, format and content type. The video under
review is excluded from its own benchmark.

For uploads from the past year, the briefing suggests a follow-up at 1.5 times the
peer median and a review at 0.6 times or below. The creator can inspect the comparison
set and dismiss the suggestion. Sparse reporting can exclude a video, and the comparison
cannot establish why it performed well. These thresholds are design choices.

### Deployment and planned connections

The Docker image was built on a Linux VPS. A private dashboard health check passed
and all seven tabs rendered with synthetic data. The services were then stopped.
Historical data transfer, credential setup and verification of scheduled collection
are still pending. The offline strategy briefing was developed separately on the Mac.

The local Studio website reads the analytics database and a private Notion snapshot.
It ranks existing ideas and proposes new topics. The planner supports explicit title and
status changes and saving selected pitches. Live Notion reads were verified. Writes were
tested with simulated responses. The hosted website and durable links from planner records
to published YouTube video IDs remain planned. See the [Windows handover](WINDOWS-HANDOFF.md).

## Résumé material

Choose the examples that fit the role and your own contribution.

- Built a Python and DuckDB analytics pipeline integrating YouTube Data, Analytics and Reporting APIs, with seven Streamlit views and automated weekly Markdown reports.
- Developed a content strategy tool that benchmarks 28-day watch time against comparable uploads and exposes the evidence behind each recommendation.
- Integrated World of Warships replay parsing with OBS scene changes and browser overlays to support live battle summaries on Windows.
- Containerised the analytics pipeline and dashboard with Docker Compose and validated all seven dashboard tabs on a Linux VPS using synthetic data.

### Evidence to keep current

At the December 2026 local checkpoint, 301 tests passed and one optional native audio
test was skipped. Chrome checks covered planner persistence, dismissal and restoration,
library search and narrow layouts. These are verification results for the development
branch. Re-run the suite before quoting a current count.

After migration, record the date range and number of videos processed, successful daily
refreshes, and measured planning or editing time saved. Keep channel data private and
use measured outcomes for any growth or productivity claims.
