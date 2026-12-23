# Archive Dial — Engineering & Curation Backlog

Prioritized work items mapped to [ROADMAP.md](ROADMAP.md).

**Priority Legend:**
- **P0** — Blockers / broken wiring in current repo
- **P1** — Core MVP experience (curation quality, live guide feel, essential controls)
- **P2** — Broadcast immersion & audio polish (interstitials, loudness leveling, mobile integration)
- **P3** — Advanced scheduling, rotation & long-term resilience

---

## P0: Pipeline Fixes & Schema Alignment (Phase 0)

- [x] **P0-01 · Fix build script & manifest output paths** (`Pipeline / CI`)
  - **Context:** `.github/workflows/deploy.yml` runs `python build_channels.py` from repo root and verifies `public/channels.json`, whereas the script currently lives at `.github/build_channels.py` and writes `./channels.json`.
  - **Acceptance Criteria:**
    - Script path in `deploy.yml` matches actual script location (e.g., `scripts/build_channels.py` or `.github/build_channels.py`).
    - Builder writes directly to `public/channels.json` (creating parent dirs if needed).
    - Running the builder locally generates `public/channels.json` and allows `python3 -m http.server -d public` to work out of the box.

- [x] **P0-02 · Align manifest schema (`category` and `creator`) with frontend** (`Pipeline / Frontend`)
  - **Context:** `public/script.js` filters/groups channels by `ch.category` (missing from `STATIONS`), while `build_channels.py` writes `track.creator` (unused in UI, and Archive.org returns `creator` as either a `string` or `list[str]`).
  - **Acceptance Criteria:**
    - Add `category` (and optional `description` / `number`) to every station definition in `build_channels.py` and emit them in `public/channels.json`.
    - Normalize `creator` to a clean string (joining lists with `", "`).
    - Display `creator` and `[Archive]` source link for the *currently playing* track in `#now-playing`, not only in `#schedule-list`.

- [x] **P0-03 · Deduplicate Archive.org derivative MP3s & exclude sample-only items** (`Pipeline`)
  - **Context:** Archive.org items often contain `track.mp3` (`source: "original"`), `track_vbr.mp3`, and `track_64kb.mp3` (`source: "derivative"`). Current `.endswith(".mp3")` check pulls duplicate copies and low-bitrate files, and queries can hit `collection:samples_only`.
  - **Acceptance Criteria:**
    - Append `-collection:samples_only` (or equivalent filter) to search queries.
    - Group files within an item by base track / `original` reference and select only one best playable MP3 per recording (preferring `VBR MP3` or original `.mp3` over `64Kbps MP3`).
    - Clean fallback titles derived from filenames (strip track number prefixes, `_vbr`, `_64kb`, underscores).

- [x] **P0-04 · Fix end-of-track stutter / static flip-flop loop on duration mismatch** (`Bug / Audio`)
  - **Context:** Archive.org metadata `length` (`track.duration`) can exceed the actual decoded MP3 `player.duration` by 1–15s (common on VBR MP3s and historical transfers). When the file finishes early and fires `ended`, wall-clock `getSyncState()` still resolves to the *same* track; `tuneTo()` reloads it, starts static, clamps `player.currentTime` to `player.duration - 1` (replaying the last 1 second), hits `ended` 1s later, and loops `"Loading"` ↔ white noise static ↔ 1s of audio until wall-clock time passes `track.duration`.
  - **Acceptance Criteria:**
    - Detect when `ended` fires while `getSyncState()` still points to the track that just finished (or when `offset >= player.duration - 0.5`).
    - Never re-seek backward into the tail of a track that just ended; instead bridge the remaining `(track.duration - offset)` gap cleanly (e.g., gentle inter-program static / standby status) and schedule a single timer for the exact start of the next track.

- [x] **P0-05 · Cancel stale media listeners, timers, and edge-case audio errors** (`Bug / Concurrency`)
  - **Context:** `onMeta` in `public/script.js` only removes its `loadedmetadata` listener *inside* `onMeta`, leaking stale closures onto `player` if the user switches channels or powers off mid-load. Pending `setTimeout`s (`stopStatic` 180ms delay and `error` retry timer) are also uncancelled across transitions. Additionally, `getSyncState()` lacks guards for `totalDuration <= 0` or invalid `Date` headers (`NaN`), and `startStatic(0)` would throw a Web Audio `RangeError` on `exponentialRampToValueAtTime(0, ...)`.
  - **Acceptance Criteria:**
    - Track a monotonic `tuneRequestId` / `AbortController` and clear `retryTimerId` + `staticTimerId` in a shared `cancelPendingTune()` helper called on every retune and power-off.
    - Guard `clockOffsetMs` (`Number.isFinite`) and `channel.totalDuration > 0`, and clamp exponential gain targets to `Math.max(volume, 0.0001)`.

- [x] **P0-06 · Add `.gitignore` and remove untracked Python bytecode** (`Repo Hygiene / Secrets`)
  - **Context:** No API keys, tokens, or passwords are present in the codebase, but there is no `.gitignore`—local runs already produced `.github/__pycache__/build_channels.cpython-*.pyc` and future `.DS_Store` or local `.env*` files could be committed accidentally.
  - **Acceptance Criteria:**
    - Add a `.gitignore` covering `__pycache__/`, `*.py[cod]`, `.venv/`, `.DS_Store`, and `.env*`.
    - Delete `.github/__pycache__/`.

- [x] **P0-07 · Enforce HTTPS Archive.org URL validation and Content Security Policy (CSP)** (`Security`)
  - **Context:** Text fields safely use `textContent`, but `createSourceLink()` (`link.href`) and `player.src` accept raw URLs from `channels.json` without protocol/host validation (`javascript:` XSS vector if manifest is ever tainted). `public/index.html` also uses `<style>@import url('./styles.css');</style>` instead of `<link rel="stylesheet">`, preventing a strict CSP without `'unsafe-inline'`, and `build_channels.py` interpolates `identifier` into URLs without `urllib.parse.quote`.
  - **Acceptance Criteria:**
    - Replace `<style>@import ...>` with `<link rel="stylesheet" href="./styles.css" />` and add a strict `<meta http-equiv="Content-Security-Policy">` (`default-src 'self'; media-src https://archive.org https://*.archive.org; script-src 'self'; style-src 'self'; object-src 'none'; base-uri 'self'`).
    - Validate `url` and `source` in `script.js` (`https:` protocol + `archive.org` / `*.archive.org` host) before assigning `href` or `player.src`.
    - URL-quote `identifier` (`urllib.parse.quote(identifier, safe="")`) in `build_channels.py`.

---

## P1: Channel Lineup, Live Guide & Core Player UX (Phases 1 & 2)

- [ ] **P1-01 · Declarative `stations.json`, sequential mode, parallel/cached builds & dual promo copy** (`Pipeline / Frontend`)
  - **Context:** With 22 launch stations, editorial definitions belong in a declarative `stations.json` (plus an owner-reviewed `blocklist.json`). Concert channels (`etree`) need sequential track ordering; `unlockedrecordings` needs `-access-restricted-item:true`; and the UI will show both a short dial `tagline` and a full Program Guide radio-ad `description` plus a "Support the Internet Archive" footer link.
  - **Acceptance Criteria:**
    - Move station configs to `stations.json` supporting `query`, `identifiers`, `playback_mode` (`"sequential"` | `"shuffled"`), `tagline`, `description`, `min_sec`, and `max_sec`, plus an owner-reviewed `blocklist.json`.
    - Enforce `-access-restricted-item:true` alongside `-collection:samples_only`, and add bounded parallel metadata fetching + CI caching so 22 stations build fast and politely.
    - Render `tagline` under each station button, `description` in the Program Guide banner, and a "Support the Internet Archive" footer link inside the single-page shell.

- [ ] **P1-02 · Curate & launch all 22 signature stations across the 5 bands** (`Curation`)
  - **Context:** Expand from the 3 prototype stations to all 22 roadmap stations across `Live Stages, Mixshow Tapes & Rescued Vinyl` (`etree`, `hiphopradioarchive`, `unlockedrecordings`), `World Band & Global Shortwave`, `Public Radio, Old Time Drama & Spoken Airwaves` (`pacificaradioarchives`, `studsterkel`, `oldtimeradio`), `Archival & Underground Music`, and `Ephemera, Oddities & Soundscapes`.
  - **Acceptance Criteria:**
    - All 22 stations defined in `stations.json` with short dial `tagline`, full radio-ad `description`, appropriate `playback_mode`, and tuned `min_sec` / `max_sec` bounds (including 60–120m ceilings for uncut `hiphopradioarchive` cassette airchecks and long-form public radio interviews).
    - Every station builds multi-hour unrestricted schedules with verified playable streams.

- [ ] **P1-03 · Multi-channel "On Air Now" live preview across the dial** (`Frontend / UX`)
  - **Context:** Currently listeners must click a channel to discover what is airing on it.
  - **Acceptance Criteria:**
    - Each channel button/card renders the title of the track airing *right now* and a subtle elapsed progress bar or remaining time indicator.
    - A lightweight `setInterval` (every 5–15s) updates the dial previews and "Up Next" schedule automatically without requiring user interaction.

- [x] **P1-04 · Re-sync playback offset after buffering / Range seek** (`Frontend / Audio`)
  - **Context:** `getSyncState()` is calculated before `player.load()`. If Archive.org takes 3–5 seconds to respond and seek a large MP3, playback starts several seconds behind wall-clock sync.
  - **Acceptance Criteria:**
    - Recompute `getSyncState(channel)` inside the `loadedmetadata` / `canplay` handler right before setting `player.currentTime` and calling `player.play()`.
    - Handle track boundary rollover gracefully if the track ended while buffering.

- [ ] **P1-05 · Replace Power toggle with `▶ Play / ■ Stop`, volume/mute control & shareable channel URLs** (`Frontend / UX`)
  - **Acceptance Criteria:**
    - Use explicit `▶ Play` / `■ Stop` transport controls (avoiding `Pause` ambiguity on a live-synced stream) alongside a volume slider + mute button persisted in `localStorage`.
    - Selecting a channel updates URL hash/query (e.g., `#noir_mystery`) via `history.replaceState`, and loading a URL with a valid hash selects that channel automatically.

- [ ] **P1-06 · Add "Recently Aired" session history panel** (`Frontend / UX`)
  - **Context:** Listeners tuning into unfamiliar archival audio often want to inspect or bookmark a track *after* it finishes playing.
  - **Acceptance Criteria:**
    - Record finished/visited tracks in a rolling "Recently Aired" list (up to 10 entries) with timestamp, station, title, creator, and `[Archive]` link.

- [x] **P1-07 · Fix ARIA semantics, landmarks, link labels, and disabled/live states** (`Accessibility`)
  - **Context:**
    - `<div id="channel-list" aria-label="Radio Channels">` places `aria-label` on a generic `<div>` with no ARIA role (ignored/prohibited per ARIA-in-HTML), and `public/index.html` has no `<main>` landmark.
    - Category and station buttons use `aria-pressed` (which announces binary on/off toggle buttons) for mutually exclusive single-select choices that cannot be toggled off.
    - Up to four identical `[Archive]` links open new tabs without identifying which track they reference or announcing new-tab behavior (WCAG 2.4.4).
    - `#now-playing` (`aria-live="polite"`) mutates twice within ~180ms (`"Loading..."` then `"Now Playing..."`), causing redundant screen-reader chatter, and `button:disabled` has no visual disabled styling (`cursor: pointer` remains active).
  - **Acceptance Criteria:**
    - Wrap core content in `<main>` and give `#channel-list` a valid landmark/group role.
    - Keep `aria-pressed` on `#power-btn`, but switch single-select category/channel buttons to `aria-current="true"` (or `radiogroup`/`radio` pattern).
    - Add descriptive `aria-label`s to `[Archive]` links (`"View <Title> on Internet Archive (opens in new tab)"`) and increase link hit area.
    - Debounce or separate screen-reader announcements so rapid `"Loading"` → `"Now Playing"` transitions announce cleanly once, and add `button:disabled` styling (`opacity`, `cursor: not-allowed`).

- [x] **P1-08 · DRY refactor of state/DOM helpers and CSS formatting** (`DRY / Best Practices`)
  - **Context:** `ch.category || "General"` is repeated across render functions instead of normalized once on load; DOM clearing mixes `innerHTML = ""` with `textContent = ""`; playback teardown logic is duplicated across power-off, retune, and error handlers; and `public/styles.css` compresses all rules onto single lines.
  - **Acceptance Criteria:**
    - Normalize channel/track defaults once in `init()` and replace all `innerHTML = ""` calls with `replaceChildren()`.
    - Consolidate playback/static teardown into a single `stopPlayback()` helper.
    - Format `public/styles.css` into standard multi-line CSS blocks.

- [x] **P1-09 · Harden GitHub Actions supply chain & atomic manifest writes** (`Security / CI`)
  - **Context:** `.github/workflows/deploy.yml` uses mutable major tags (`@v4`, `@v5`) and leaves `persist-credentials` enabled on `actions/checkout`; `build_channels.py` calls `resp.read()` without a byte cap and writes `public/channels.json` non-atomically.
  - **Acceptance Criteria:**
    - Pin workflow Actions to immutable commit SHAs and set `persist-credentials: false` on `actions/checkout`.
    - Cap `resp.read()` payload size in `build_channels.py`, write `public/channels.json` atomically via a temporary file + `os.replace()`, and validate HTTPS `archive.org` URLs in the CI verification step.

- [x] **P1-10 · Draft & review UI Design Annotations spec before Phase 1 frontend build** (`Design / UX`)
  - **Context:** Based on `current-UI-dark.jpeg` and `current-UI-light.jpeg`, document every UI region, element, state, responsive breakpoint, and Archive.org metadata mapping in `UI_ANNOTATIONS.md` for owner feedback prior to frontend coding.
  - **Acceptance Criteria:**
    - `UI_ANNOTATIONS.md` drafted, reviewed, and approved by owner before Phase 1 CSS/HTML/JS layout work begins.

---

## P2: Broadcast Immersion, Audio Processing & OS Integration (Phases 2 & 3)

- [ ] **P2-01 · Interleave vintage commercials, PSAs & station bumpers** (`Pipeline / Curation`)
  - **Context:** Station breaks are key to `spelunkr.tv`'s broadcast feel.
  - **Acceptance Criteria:**
    - Curate reusable interstitial pools on Archive.org (vintage radio ads, mid-century PSAs, shortwave chimes/IDs).
    - Allow stations to opt into interstitials (`interstitial_pool`, `every_n_tracks: 3`) during manifest build, marking interstitial items in `channels.json` (`"type": "bumper"`) so the UI can badge them (`[Station Break]`).

- [ ] **P2-02 · Web Audio broadcast compressor / loudness leveling** (`Audio`)
  - **Context:** Archival transfers from 1920s–2020s vary wildly in RMS loudness and peak levels.
  - **Acceptance Criteria:**
    - Verify CORS behavior (`crossorigin="anonymous"`) across Archive.org download redirects (`archive.org/download/...` -> `ia*.us.archive.org`).
    - Route `<audio>` through `MediaElementAudioSourceNode -> DynamicsCompressorNode -> GainNode -> destination` with gentle broadcast limiting, falling back cleanly to direct `<audio>` playback if CORS blocks Web Audio routing on any file.

- [ ] **P2-03 · Optional "AM Radio / Warmth" EQ & crackle toggle** (`Audio / UX`)
  - **Acceptance Criteria:**
    - Add an optional toggle button (`Hi-Fi` / `AM Warmth`) inserting a warm bandpass/lowpass filter and subtle background vinyl/tube floor when enabled.

- [ ] **P2-04 · Integrate Media Session API & keyboard shortcuts** (`Frontend / UX`)
  - **Acceptance Criteria:**
    - Populate `navigator.mediaSession.metadata` with track title, creator, and channel name.
    - Wire `play`, `pause`, `previoustrack` (previous station), and `nexttrack` (next station) Media Session handlers so mobile lock screens, AirPods, and media keys can surf the dial.
    - Add keyboard shortcuts (`Space` = power/play toggle, `[` / `]` or arrows = previous/next channel, `M` = mute).

- [ ] **P2-05 · Dual-deck gapless preloading for seamless same-channel transitions** (`Frontend / Audio`)
  - **Context:** Using a single `<audio>` element causes a 1–3s redirect/buffer pause and triggers tuning static between back-to-back tracks on the same channel.
  - **Acceptance Criteria:**
    - Unlock two reusable `<audio>` decks (`deckA` / `deckB`) on the initial `"Tune In"` tap (preserving iOS/Android background autoplay blessing) while keeping `preload="none"` outside the ~15–20s pre-buffer window to conserve cellular data on large archival MP3s.
    - Swap decks seamlessly at track end with **no tuning static** on same-channel transitions (reserving static strictly for manual channel switches and genuine stalls).

- [ ] **P2-06 · Rolling 7-day "Broadcast Log" drawer, `SCAN` dial seeker & stateful `ON AIR` lamp** (`Pipeline / Frontend`)
  - **Context:** Listeners want to look up a track they heard days ago without a backend database or leaving the single-page live stream.
  - **Acceptance Criteria:**
    - Preserve `[previous_manifest, current_manifest]` with `effectiveFrom` UTC timestamps during builds, automatically pruning snapshots older than **7 days**.
    - Add an in-page SPA "Broadcast Log" drawer allowing listeners to pick any station + date/time block within the past 7 days to view the deterministically reconstructed setlist and `[Archive]` links without interrupting audio.
    - Add a car-stereo `SCAN` button that previews stations across the dial for ~6 seconds each until stopped.

- [ ] **P2-07 · Sleep/wake wall-clock re-sync, AirPlay metadata & unattended dead-node recovery** (`Frontend / Mobile`)
  - **Acceptance Criteria:**
    - Re-check wall-clock sync on `visibilitychange`, `pageshow`, and `online` so waking devices snap back to live broadcast time automatically if drifted >5s.
    - Add OpenGraph social preview tags, `x-webkit-airplay="allow"`, and graceful unattended recovery (advancing/waiting for the next scheduled slot instead of permanently halting if one Archive.org storage node times out).

---

## P3: Weekly Rotation, Dayparting & Build Resilience (Phase 4)

- [ ] **P3-01 · Non-stale ISO-week seeded rotation ("Evergreen Sources, Rotating Tracks")** (`Pipeline`)
  - **Context:** Pure `downloads desc` top-N queries repeat identical tracks weekly, and pinning the exact same 30% tracks every week would also grow stale for daily listeners.
  - **Acceptance Criteria:**
    - Support per-station rotation configs seeded by ISO year+week (`YYYY-WW` + `station_id`), anchoring station identity via curated series/collections that pick *different* episodes/concerts each week and sampling at most a small multi-week-cooldown slice (e.g., 10–15%) from any finite pinned "Hall of Fame" crate.

- [ ] **P3-02 · Build-time URL health validation & previous-manifest fallback** (`Pipeline / CI`)
  - **Acceptance Criteria:**
    - Add HTTP timeouts, retry with backoff, and a polite `User-Agent` header to Archive.org API requests in `build_channels.py`.
    - Optionally fetch existing deployed `channels.json` before building so if Archive.org's search API times out on one station during a Sunday cron job, the last-known-good station schedule is preserved rather than dropping the channel.

- [ ] **P3-03 · 24-hour cycle fitting, dayparting & full-concert sequential blocks** (`Pipeline / Frontend`)
  - **Acceptance Criteria:**
    - Support sequential multi-track "Full Show / Concert Hall" blocks (especially for `collection:etree` concerts and multi-part radio serials) so gapless live sets play in order rather than isolated shuffled tracks.
    - Explore trimming/padding channel loops close to `86400s` (24 hours) or defining daypart sub-schedules (Morning / Daytime / Late Night).
