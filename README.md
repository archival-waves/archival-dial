# Archival Dial

**24/7 Serverless Virtual Radio • Powered by the Internet Archive**

**Live Broadcast:** [https://archival-waves.github.io/archival-dial/](https://archival-waves.github.io/archival-dial/)

Archival Dial is a free, non-commercial, 24/7 retro internet radio network streaming forgotten audio, live soundboard concert tapes, uncut 1980s/90s FM hip-hop mixshows, rescued pre-1972 vinyl, global shortwave captures, public radio vaults, Old Time Radio drama, early netlabels, and cultural ephemera directly from the [Internet Archive](https://archive.org).

Everyone who tunes into a station hears the exact same program at the exact same moment—with zero backend servers, zero tracking, and $0 hosting cost.

---

## How It Works

Archival Dial separates **offline station curation** from **deterministic client-side broadcast synchronization**:

1. **Declarative Curation & Manifest Build ([`stations.json`](stations.json) + [`.github/build_channels.py`](.github/build_channels.py)):**
   - A scheduled GitHub Actions workflow runs weekly (every Sunday at `04:00 UTC`, plus on pushes to `main`) to query Archive.org, filter out restricted or sample-only items (`-access-restricted-item:true`, `-collection:samples_only`), deduplicate MP3 derivatives, and emit [`public/channels.json`](public/channels.json).
   - Concert channels (`playback_mode: "sequential"`) keep multi-track performances in concert order, while crate/variety channels (`"shuffled"`) use deterministic seeded shuffling.
2. **Wall-Clock Modulo Sync ([`public/script.js`](public/script.js)):**
   - On page load, the single-page web client aligns its clock using the HTTP `Date` response header and computes `((nowSeconds) % channel.totalDuration)` for every station.
   - Selecting a station seeks straight to the live broadcast offset via HTTP `Range` streaming, bridging inter-station tuning with synthesized Web Audio API bandpass radio static.

---

## Broadcast Bands & Station Lineup

| Band | Stations |
| :--- | :--- |
| **Live Stages, Mixshow Tapes & Rescued Vinyl** | `CH 01` Front Row Live (Live Music Archive) · `CH 02` Backroom Acoustic & Club Tapes · `CH 03` Transatlantic Sessions: BBC & Classic FM Live · `CH 04` Empty Bottle & Basement Tape: Underground Club Live · `CH 05` Boombox & Cipher: 80s/90s Hip-Hop Radio Archive · `CH 06` The Unlocked Vault (Orphaned Pre-1972 LPs & 45s) |
| **World Band & Global Shortwave** | `CH 07` Trópico Shellac: Havana to Buenos Aires · `CH 08` Salsa, Cumbia & Merengue: Vintage Latin Vinyl · `CH 09` Cantina & Cordillera: Mariachi, Ranchera, Vallenato & Regional Latin · `CH 10` Radio Sans Frontières: Highlife, Rumba & Sahara · `CH 11` Gramophone East: Raga, Kayō & Southeast Asia · `CH 12` Maqam & Silk Road: Arabic, Persian, Turkish & Central Asian · `CH 13` Continental Shellac: Chanson, Klezmer, Rebetiko & European Folk · `CH 14` World Shortwave DX & Global Airwaves |
| **Public Radio & Broadcast Airwaves** | `CH 15` Public Radio Chronicles · `CH 16` Left of the Dial: Community & Freeform Public FM · `CH 17` Terrestrial Time Capsule: 1960s–80s AM/FM Airchecks |
| **Golden Age Radio Theater** | `CH 18` Late Night Noir & Mystery · `CH 19` Atomic Age Sci-Fi · `CH 20` Midnight Horror & The Unexplained · `CH 21` Golden Age Comedy & Variety |
| **Roots, Shellac & Parlor Heritage** | `CH 22` 1920s–40s Jazz, Swing & Ballroom Shellac · `CH 23` Wax Cylinder & Ragtime Parlor (1895–1925) · `CH 24` Backporch Folk, Blues & Field Tapes |
| **Electronic, Club & Cassette Underground** | `CH 25` Underground Ambient & Netlabel Drift · `CH 26` Tracker.MOD // Demoscene & Chiptune FM · `CH 27` Chrome Bias // Cassette Underground & WFMU Freeform · `CH 28` Dead Mall & Late-Night Signal // The Vapor Vault |
| **Ephemera, Oddities & Soundscapes** | `CH 29` Attention Shoppers! (Retail & Mall Muzak) · `CH 30` Mission Control, Numbers & The Ether · `CH 31` Mid-Century Classroom, Industrial & Self-Help Vinyl · `CH 32` Disembodied Poetics, Pulp & Night Trains |

You can deep-link directly to any station via URL hash (for example, [`#front_row_live`](https://archival-waves.github.io/archival-dial/#front_row_live), [`#boombox_cipher`](https://archival-waves.github.io/archival-dial/#boombox_cipher), or [`#noir_mystery`](https://archival-waves.github.io/archival-dial/#noir_mystery)).

---

## Key Features

- **Minimal Monospace Broadcast Interface:** Zero-asset 100% system monospace UI with **`Dark`**, **`Light`**, and **`System`** appearance themes (`popover="auto"` menu).
- **Live Multi-Channel Dial Previews:** Every station card displays what is airing right now, elapsed/total duration, and a live progress bar alongside a 6-track 24-hour `Up Next` Program Guide.
- **Strict Live Transport & Dual-Deck Gapless Playback:** Explicit **`▶ Play` / `■ Stop`** live-sync transport, static **`Mute`** toggle, 10-segment **`VOL`** control persisted in `localStorage`, and dual `<audio>` decks that pre-buffer upcoming programs ~18s ahead (`preload="none"` otherwise) for seamless static-free transitions on the same station.
- **OS Lock-Screen & Headset Controls:** Media Session API integration populates track, creator, and station metadata and lets mobile lock screens, AirPods, and hardware media keys play/stop and surf stations (`Previous` / `Next`).
- **Direct Archival Attribution:** Every active and upcoming program includes its Archive.org item identifier and a direct **`[Archive]`** link to the source recording.
- **Security & Accessibility:** Strict Content Security Policy (`default-src 'self'`, zero inline styles/scripts), HTTPS `archive.org` URL allowlisting, WCAG AA contrast tokens, stretched heading-button cards, and `document.ariaNotify()` screen-reader notifications with `aria-live` fallback.

---

## Local Development

### Prerequisites
- Python `3.10+` (uses only the Python standard library—no third-party packages required)

### Serve the Frontend Locally
Because [`public/channels.json`](public/channels.json) is committed in the repository, you can start listening locally right away:

```bash
python3 -m http.server 8000 -d public
```

Then open [http://localhost:8000](http://localhost:8000) in your browser.

### Rebuild the Station Manifest
To re-query Archive.org and regenerate `public/channels.json` from [`stations.json`](stations.json) and [`blocklist.json`](blocklist.json):

```bash
python3 .github/build_channels.py
```

Fetched item metadata is cached for 7 days in `.cache/archive_metadata/` (and cached in CI via `actions/cache`) so repeat builds complete in under a minute without straining Archive.org.

---

## Repository Structure

```text
├── .github/
│   ├── build_channels.py       # Parallel/cached Archive.org manifest builder & validator
│   └── workflows/deploy.yml    # Weekly Sunday cron + push build & GitHub Pages deploy
├── public/
│   ├── index.html              # Single-page broadcast shell & strict CSP
│   ├── styles.css              # Minimal monospace Dark/Light token system & responsive grid
│   ├── script.js               # Wall-clock sync, Web Audio tuning static & live guide UI
│   └── channels.json           # Generated multi-station broadcast manifest
├── stations.json               # Declarative station definitions, queries & promo copy
├── blocklist.json              # Owner-reviewed blocklist for broken/unplayable items
├── ROADMAP.md                  # Product vision, station editorial briefs & phased milestones
└── BACKLOG.md                  # Prioritized engineering & curation work items
```

---

## Attribution & Support

Archival Dial is a 100% non-commercial project. All audio streams directly from the [Internet Archive](https://archive.org) and remains under the rights and licenses of its respective creators, tapers, and collections.

If you enjoy listening, please **[Support the Internet Archive](https://archive.org/donate)**.
