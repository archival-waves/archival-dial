<p align="center">
  <img src="public/favicon.svg" alt="Archival Dial [AD] logo" width="56" height="56" />
</p>

<h1 align="center">Archival Dial</h1>

<p align="center">
  <strong>24/7 Serverless Virtual Radio • 38 Stations Across 7 Bands • Powered by the Internet Archive</strong><br />
  <a href="https://archival-waves.github.io/archival-dial/"><strong>Listen Live → archival-waves.github.io/archival-dial</strong></a>
</p>

Archival Dial is a free, non-commercial, 24/7 retro internet radio network streaming forgotten audio, live soundboard concert tapes, uncut 1980s/90s FM hip-hop mixshows, rescued pre-1972 vinyl, global shortwave captures, public radio vaults, Old Time Radio drama, early netlabels, and cultural ephemera directly from the [Internet Archive](https://archive.org).

Everyone who tunes into a station hears the exact same program at the exact same moment—with zero backend servers, zero tracking, and $0 hosting cost.

---

## Interface Preview

| Dark Theme (Default) | Light Theme |
| :---: | :---: |
| ![Archival Dial Dark Theme](docs/screenshots/ui-dark.png) | ![Archival Dial Light Theme](docs/screenshots/ui-light.png) |

---

## How It Works

Archival Dial separates **offline station curation** from **deterministic client-side broadcast synchronization**:

1. **Declarative Curation & Manifest Build ([`stations.json`](stations.json) + [`.github/build_channels.py`](.github/build_channels.py)):**
   - A scheduled GitHub Actions workflow runs weekly (every Sunday at `04:00 UTC`, plus on pushes to `main` that touch curation/builder config) to query Archive.org, filter out restricted or sample-only items (`-access-restricted-item:true`, `-collection:samples_only`), deduplicate MP3 derivatives, apply [`blocklist.json`](blocklist.json), and emit [`public/channels.json`](public/channels.json).
   - Concert channels (`playback_mode: "sequential"`) keep multi-track performances in concert order, while crate/variety channels (`"shuffled"`) use deterministic ISO-week seeded rotation so schedules stay fresh week to week without losing each station's identity.
   - If Archive.org temporarily errors on a station during a scheduled rebuild, `--fallback-url` preserves the station's last-known-good schedule rather than dropping the channel.
2. **Wall-Clock Modulo Sync ([`public/script.js`](public/script.js)):**
   - On page load, the single-page web client aligns its clock using the HTTP `Date` response header and computes `((nowSeconds) % channel.totalDuration)` for every station.
   - Selecting a station seeks straight to the live broadcast offset via HTTP `Range` streaming, bridging manual station tuning with synthesized Web Audio API bandpass radio static.

---

## Broadcast Bands & Station Lineup (38 Stations)

| Band | Stations |
| :--- | :--- |
| **Live Stages, Mixshow Tapes & Rescued Vinyl** | `CH 01` Front Row Live (Live Music Archive) · `CH 02` Backroom Acoustic & Club Tapes · `CH 03` Transatlantic Sessions: BBC & Classic FM Live · `CH 04` Empty Bottle & Basement Tape: Underground Club Live · `CH 05` Boombox & Cipher: 80s/90s Hip-Hop Radio Archive · `CH 06` The Unlocked Vault (Orphaned Pre-1972 LPs & 45s) |
| **World Band & Global Shortwave** | `CH 07` Trópico & Salsa: Classic Latin Shellac, Vinyl & Tape · `CH 08` Cantina & Cordillera: Mariachi, Ranchera, Vallenato & Regional Latin · `CH 09` Kingston to London: Ska, Rocksteady, Dub & Sound System · `CH 10` Radio Sans Frontières: Highlife, Rumba & Sahara · `CH 11` Gramophone East: Raga, Kayō & Southeast Asia · `CH 12` Maqam & Silk Road: Arabic, Persian, Turkish & Central Asian · `CH 13` Continental Shellac: Chanson, Klezmer, Rebetiko & European Folk · `CH 14` World Shortwave DX & Global Airwaves |
| **Public Radio, History & Sports** | `CH 15` Public Radio & Freeform FM: Voices, Arts & Community · `CH 16` Terrestrial Time Capsule: 1960s–90s AM/FM Airchecks · `CH 17` History As It Happened: Newsreels, WWII & Presidential Tapes · `CH 18` Classic Ballpark & Ringside Radio · `CH 19` University of the Air: Classic Lectures, Philosophy & Lit |
| **Golden Age Radio Theater** | `CH 20` Late Night Noir & Mystery · `CH 21` Atomic Age Sci-Fi · `CH 22` Midnight Horror & The Unexplained · `CH 23` Golden Age Comedy & Variety · `CH 24` Saddle & Frontier: OTR Westerns & Adventure |
| **Jazz, Soul, Roots & Classical** | `CH 25` 1920s–40s Jazz, Swing & Ballroom Shellac · `CH 26` Wax Cylinder & Ragtime Parlor (1895–1925) · `CH 27` Crossroads: Blues, Folk, Gospel & Field Tapes · `CH 28` Barn Dance & Honky-Tonk: Vintage Country & Western Swing · `CH 29` Symphony Hall & Gramophone Opera |
| **Electronic, Club & Tape Underground** | `CH 30` Underground Ambient & Netlabel Drift · `CH 31` Tracker.MOD // Demoscene & Chiptune FM · `CH 32` 90s Rave, UK Pirate FM & Club Mixtapes · `CH 33` Chrome Bias // Cassette Underground & WFMU Freeform · `CH 34` Dead Mall & Late-Night Signal // The Vapor Vault |
| **Ephemera, Oddities & Soundscapes** | `CH 35` Attention Shoppers! (Retail & Mall Muzak) · `CH 36` Mission Control, Numbers & The Ether · `CH 37` Mid-Century Classroom, Industrial & Self-Help Vinyl · `CH 38` Disembodied Poetics, Pulp & Night Trains |

You can deep-link directly to any station via URL hash (for example, [`#front_row_live`](https://archival-waves.github.io/archival-dial/#front_row_live), [`#boombox_cipher`](https://archival-waves.github.io/archival-dial/#boombox_cipher), or [`#noir_mystery`](https://archival-waves.github.io/archival-dial/#noir_mystery)) or copy a station link using the **`[ Share ]`** button in the Program Guide.

---

## Key Features

- **Minimal Monospace Broadcast Interface:** Zero-asset 100% system monospace UI with **`Dark`**, **`Light`**, and **`System`** appearance themes (`popover="auto"` menu), custom `[AD]` brand mark, favicons, and PWA manifest (`manifest.webmanifest`).
- **Compact Station Dial, Program Guide & Sticky Player Bar:** Browse all 38 stations across 7 bands (with station counts and a horizontally scrollable mobile band bar) via compact 2-line cards, paired with a sticky bottom Audio Player bar (`▶ Play / ■ Stop`, `◄ / ►` station surfing, `Mute`, desktop 10-segment `VOL` meter, and a single live progress bar for the active track), a 6-track 24-hour `Up Next` schedule, and a rolling 10-entry `Recently Aired` session history.
- **Strict Live Transport & Dual-Deck Gapless Playback:** Explicit **`▶ Play` / `■ Stop`** live-sync transport, static **`Mute`** toggle, 10-segment **`VOL`** control persisted in `localStorage`, and dual `<audio>` decks that pre-buffer upcoming programs ~18s ahead (`preload="none"` otherwise) for seamless static-free transitions on the same station.
- **Mobile Wake Sync & Unattended Resilience:** Automatically re-syncs to live wall-clock time after device sleep or network drops (`visibilitychange`, `pageshow`, `online`), suspends background DOM tickers when hidden to save battery, and recovers gracefully if an Archive.org storage node times out.
- **OS Lock-Screen, AirPlay & Headset Controls:** Media Session API integration populates track, creator, station metadata, and lock-screen artwork (`512×512`), updates the browser tab title dynamically while playing, supports AirPlay (`x-webkit-airplay="allow"`), and lets mobile lock screens, AirPods, and hardware media keys play/stop and surf stations (`Previous` / `Next`).
- **In-Page `[About]` Drawer & Direct Archival Attribution:** Browse project info without interrupting live audio, and jump straight to any source recording via its Archive.org identifier and **`[Archive]`** link.
- **Security & Accessibility:** Strict Content Security Policy (`default-src 'self'`, zero inline styles/scripts), HTTPS `archive.org` `/download/` & `/details/` URL allowlisting, WCAG AA contrast tokens, Windows High-Contrast (`forced-colors`) support, skip links, stretched heading-button cards, and `document.ariaNotify()` screen-reader notifications with `aria-live` fallback.

---

## Local Development

### Prerequisites
- Python `3.10+` (uses only the Python standard library—no third-party packages required to build or serve)

### Serve the Frontend Locally
Because [`public/channels.json`](public/channels.json) is committed in the repository, you can start listening locally right away:

```bash
python3 -m http.server 8000 -d public
```

Then open [http://localhost:8000](http://localhost:8000) in your browser.

### Rebuild & Verify the Station Manifest
To re-query Archive.org and regenerate `public/channels.json` from [`stations.json`](stations.json) and [`blocklist.json`](blocklist.json):

```bash
python3 .github/build_channels.py
```

To validate `public/channels.json` against schema, HTTPS Archive.org URL rules, and `blocklist.json` without querying Archive.org:

```bash
python3 .github/build_channels.py --verify
```

Fetched item metadata is cached for 7 days in `.cache/archive_metadata/` (and cached in CI via `actions/cache`) so repeat builds complete in under a minute without straining Archive.org.

### Run Automated Tests
```bash
# Python manifest builder & frontend integrity tests
python3 -m unittest discover -s tests -v

# Node.js player sync, dual-deck & wake-recovery tests
node --test tests/test_frontend_player.js

# Optional: Playwright + axe-core WCAG accessibility audit (requires .venv)
.venv/bin/python -m unittest tests/test_a11y_axe.py -v
```

---

## Repository Structure

```text
├── .github/
│   ├── build_channels.py       # Parallel/cached Archive.org manifest builder & --verify validator
│   └── workflows/deploy.yml    # Weekly Sunday cron + smart push build & GitHub Pages deploy
├── docs/
│   └── screenshots/            # Live Dark & Light UI screenshots used in README.md
├── public/
│   ├── index.html              # Single-page broadcast shell, strict CSP & OpenGraph metadata
│   ├── styles.css              # Minimal monospace Dark/Light/forced-colors token system
│   ├── script.js               # Wall-clock sync, dual-deck preloading, Web Audio static & UI
│   ├── channels.json           # Generated 38-station broadcast manifest
│   ├── manifest.webmanifest    # PWA web app manifest
│   ├── favicon.svg             # Adaptive dark/light [AD] vector icon (plus .ico & PNG icons)
│   └── og-image.png            # 1200×630 social preview card
├── tests/
│   ├── test_build_channels.py  # Manifest builder, rotation, redirect & blocklist unit tests
│   ├── test_frontend.py        # Static HTML/CSP/schema checks
│   ├── test_frontend_player.js # Wall-clock sync, dual-deck & wake-recovery tests
│   └── test_a11y_axe.py        # Automated Playwright + axe-core accessibility checks
├── stations.json               # Declarative 38-station definitions, queries & promo copy
├── blocklist.json              # Owner-reviewed blocklist for broken/unplayable items
├── ROADMAP.md                  # Product vision, station editorial briefs & phased milestones
└── BACKLOG.md                  # Prioritized engineering & curation work items
```

---

## Attribution & Support

Archival Dial is a 100% non-commercial project. All audio streams directly from the [Internet Archive](https://archive.org) and remains under the rights and licenses of its respective creators, tapers, and collections.

If you enjoy listening, please **[Support the Internet Archive](https://archive.org/donate)**.
