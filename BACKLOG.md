# Archival Dial — Engineering & Curation Backlog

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

- [x] **P1-01 · Declarative `stations.json`, sequential mode, parallel/cached builds & dual promo copy** (`Pipeline / Frontend`)
  - **Context:** With 22 launch stations, editorial definitions belong in a declarative `stations.json` (plus an owner-reviewed `blocklist.json`). Concert channels (`etree`) need sequential track ordering; `unlockedrecordings` needs `-access-restricted-item:true`; and the UI will show both a short dial `tagline` and a full Program Guide radio-ad `description` plus a "Support the Internet Archive" footer link.
  - **Acceptance Criteria:**
    - Move station configs to `stations.json` supporting `query`, `identifiers`, `playback_mode` (`"sequential"` | `"shuffled"`), `tagline`, `description`, `min_sec`, and `max_sec`, plus an owner-reviewed `blocklist.json`.
    - Enforce `-access-restricted-item:true` alongside `-collection:samples_only`, and add bounded parallel metadata fetching + CI caching so 22 stations build fast and politely.
    - Render `tagline` under each station button, `description` in the Program Guide banner, and a "Support the Internet Archive" footer link inside the single-page shell.

- [x] **P1-02 · Curate & launch all 22 signature stations across the 5 bands** (`Curation`)
  - **Context:** Expand from the 3 prototype stations to all 22 roadmap stations across `Live Stages, Mixshow Tapes & Rescued Vinyl` (`etree`, `hiphopradioarchive`, `unlockedrecordings`), `World Band & Global Shortwave`, `Public Radio, Old Time Drama & Spoken Airwaves` (`pacificaradioarchives`, `studsterkel`, `oldtimeradio`), `Archival & Underground Music`, and `Ephemera, Oddities & Soundscapes`.
  - **Acceptance Criteria:**
    - All 22 stations defined in `stations.json` with short dial `tagline`, full radio-ad `description`, appropriate `playback_mode`, and tuned `min_sec` / `max_sec` bounds (including 60–120m ceilings for uncut `hiphopradioarchive` cassette airchecks and long-form public radio interviews).
    - Every station builds multi-hour unrestricted schedules with verified playable streams.

- [x] **P1-03 · Multi-channel "On Air Now" live preview across the dial** (`Frontend / UX`)
  - **Context:** Currently listeners must click a channel to discover what is airing on it.
  - **Acceptance Criteria:**
    - Each channel button/card renders the title of the track airing *right now* and a subtle elapsed progress bar or remaining time indicator.
    - A lightweight `setInterval` (every 5–15s) updates the dial previews and "Up Next" schedule automatically without requiring user interaction.

- [x] **P1-04 · Re-sync playback offset after buffering / Range seek** (`Frontend / Audio`)
  - **Context:** `getSyncState()` is calculated before `player.load()`. If Archive.org takes 3–5 seconds to respond and seek a large MP3, playback starts several seconds behind wall-clock sync.
  - **Acceptance Criteria:**
    - Recompute `getSyncState(channel)` inside the `loadedmetadata` / `canplay` handler right before setting `player.currentTime` and calling `player.play()`.
    - Handle track boundary rollover gracefully if the track ended while buffering.

- [x] **P1-05 · Replace Power toggle with `▶ Play / ■ Stop`, volume/mute control & shareable channel URLs** (`Frontend / UX`)
  - **Acceptance Criteria:**
    - Use explicit `▶ Play` / `■ Stop` transport controls (avoiding `Pause` ambiguity on a live-synced stream) alongside a volume slider + mute button persisted in `localStorage`.
    - Selecting a channel updates URL hash/query (e.g., `#noir_mystery`) via `history.replaceState`, and loading a URL with a valid hash selects that channel automatically.

- [x] **P1-06 · Add "Recently Aired" session history panel** (`Frontend / UX`)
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

- [x] **P1-11 · Fix mobile visual/DOM focus order mismatch, add skip links & manage theme popover focus** (`Accessibility`)
  - **Context:**
    - With 23 station cards plus header controls and band filters (33 tab stops before the Program Guide), keyboard users lack a `"Skip to Program Guide"` / `"Skip to Radio Stations"` bypass link (WCAG 2.4.1).
    - On `< 900px` viewports, `#main-content` sets `grid-template-areas: "guide" "bands" "dial"` in `public/styles.css`, visually placing the Program Guide first at the top of the screen while keeping it last in DOM/Tab order after all 23 station cards (WCAG 1.3.2 / 2.4.3 focus-order mismatch).
    - Opening `#theme-menu` (`popover="auto" role="dialog"`) via keyboard does not move focus onto the checked `<input type="radio">`, so pressing arrow keys scrolls the page instead of cycling themes; `#volume-slider` overrides its visible `<label>Vol</label>` with `aria-label="Volume"` (WCAG 2.5.3 Label in Name); and `#mute-btn` fires a redundant `notifyScreenReader()` message on top of its native `aria-pressed` state announcement.
  - **Acceptance Criteria:**
    - Add visible-on-focus skip link(s) at the top of `<body>` and align visual reading order with DOM focus order across desktop and mobile breakpoints.
    - Move focus to the currently checked theme radio input when `#theme-menu` opens (`toggle` event with `newState === "open"`) and verify `Escape` returns focus cleanly to `#theme-btn`.
    - Align `#volume-slider`'s accessible name with its visible label and remove duplicate screen-reader announcements on `#mute-btn`.

- [x] **P1-12 · Support Windows High-Contrast (`forced-colors`) mode, 24×24px link hit areas & remove dead CSS** (`Accessibility / CSS`)
  - **Context:**
    - `.vol-seg` volume segments and `.station-progress` rely solely on background/SVG fills while hiding `#volume-slider` via `opacity: 0`. In `@media (forced-colors: active)`, forced system palettes strip background fills, making volume level and track progress invisible while the underlying `<input type="range">` stays transparent, and active station/button states lose distinction when border colors flatten.
    - `.source-link` (`[Archive]`) and `.footer-donate-link` have ~`20px` vertical hit height (`padding: 0.15rem 0.25rem`), below WCAG 2.2 AA 2.5.8 Target Size (`24×24 CSS px`), and `public/styles.css` contains an orphaned `.vol-slider:focus-visible + .vol-focus-ring` selector.
  - **Acceptance Criteria:**
    - Add `@media (forced-colors: active)` rules revealing the native `#volume-slider` (`opacity: 1`), hiding decorative `.vol-meter`, applying `Highlight` / `CanvasText` fills to SVG progress bars, and distinguishing `[data-active="true"]`, `[aria-current="true"]`, and `[aria-pressed="true"]` with `2px` outlines.
    - Ensure `.source-link` and `.footer-donate-link` meet `min-height: 24px; min-width: 24px` (`inline-flex` centered) and remove dead CSS selectors.

- [x] **P1-13 · Harden HTTP redirect handling, Archive.org URL path/credential checks & CSP directives** (`Security`)
  - **Context:**
    - `urllib.request.urlopen()` in `.github/build_channels.py` uses Python's default redirect handler, which follows `30x` redirects without verifying that redirect targets remain on `https://` and `archive.org` / `*.archive.org`.
    - `isSafeArchiveUrl()` in `public/script.js` checks `https:` and `archive.org` / `*.archive.org` hostnames, but does not reject embedded URL credentials (`username` / `password`) or enforce `/download/` path prefixes on `track.url` and `/details/` on `track.source`.
    - `fetch_item_metadata()` trusts restored `.cache/archive_metadata/*.json` entries without verifying `cached_at <= now` or `metadata` dict types, and the CSP `<meta>` tag in `public/index.html` permits unused `data:` image URIs while omitting `upgrade-insecure-requests`.
  - **Acceptance Criteria:**
    - Install a custom `urllib.request.HTTPRedirectHandler` in `build_channels.py` restricting redirects to `https://` on `archive.org` / `*.archive.org`, and validate cached JSON schema + non-future `cached_at` timestamps.
    - Reject embedded URL credentials in `public/script.js` and enforce `/download/` for stream URLs and `/details/` for source attribution links.
    - Tighten CSP in `public/index.html` to `img-src 'self'; upgrade-insecure-requests;`.

- [x] **P1-14 · Decouple static UI/docs deploys from live Archive.org crawls & stop CI cache churn** (`Security / CI / Best Practices`)
  - **Context:**
    - `.github/workflows/deploy.yml` runs `python .github/build_channels.py` on every push to `main`—even for `README.md`, `BACKLOG.md`, or CSS-only commits—sending unnecessary live search traffic to Archive.org and coupling urgent frontend deploys to external API availability.
    - Keying `actions/cache` with `${{ github.run_id }}` uploads a new cache archive on every push to `main`, churning the repository's GitHub Actions cache quota.
  - **Acceptance Criteria:**
    - Only rebuild `public/channels.json` in CI on `schedule`, `workflow_dispatch`, or when `stations.json`, `blocklist.json`, or `.github/build_channels.py` change; otherwise verify and deploy the committed `public/channels.json`.
    - Key `actions/cache` by config hash + ISO year-week (`YYYY-WW`) rather than `github.run_id`.

- [x] **P1-15 · DRY manifest builder loops, unify `--verify` CLI check & add unit tests** (`DRY / Best Practices`)
  - **Context:**
    - `build_manifest()` in `.github/build_channels.py` duplicates the item metadata lookup and `extract_item_tracks()` loop across the `"sequential"` and `"shuffled"` branches.
    - Manifest schema verification is duplicated across an inline `python -c '...'` block in `.github/workflows/deploy.yml` (prone to YAML/shell quoting pitfalls), `build_channels.py`, and `normalizeManifest()` in `public/script.js`.
    - Core pure functions (MP3 derivative deduplication, multi-disc natural track sorting, blocklist matching, and wall-clock modulo sync) lack automated unit tests.
  - **Acceptance Criteria:**
    - Consolidate per-item track extraction in `build_manifest()` into a single loop that branches only on track/block ordering.
    - Extract manifest verification into a reusable `verify_manifest()` function invoked via `python .github/build_channels.py --verify` in `deploy.yml`, removing inline YAML Python.
    - Add a standard-library `unittest` suite (`tests/test_build_channels.py`) executed in CI prior to Pages artifact upload.

---

## P2: Broadcast Immersion, Audio Processing & OS Integration (Phases 2 & 3)

- [ ] **P2-01 · Interleave vintage commercials, PSAs & station bumpers** (`Pipeline / Curation`)
  - **Context:** Station breaks are key to `spelunkr.tv`'s broadcast feel.
  - **Acceptance Criteria:**
    - Curate reusable interstitial pools on Archive.org (vintage radio ads, mid-century PSAs, shortwave interval chimes, numbers-station bursts, and NASA comms snippets—repurposed from retired novelty channels).
    - Allow stations to opt into interstitials (`interstitial_pool`, `every_n_tracks: 3`) during manifest build, marking interstitial items in `channels.json` (`"type": "bumper"`) so the UI can badge them (`[Station Break]`).

- [ ] **P2-02 · Web Audio broadcast compressor / loudness leveling** (`Audio` · *Shelved / Deferred*)
  - **Context:** Archival transfers from 1920s–2020s vary wildly in RMS loudness and peak levels.
  - **Research & Deferral Note:**
    - **CORS probe (passed):** Probed track 1 across all 32 stations with `Origin: https://archival-waves.github.io` and `Range: bytes=0-1023`; 31/31 reachable stations returned `Access-Control-Allow-Origin: *` on both the `archive.org` `302` redirect and the final `206` storage-node response (`ia*.us.archive.org`, `dn*.ca.archive.org`, `dn*.us.archive.org`). No CORS preflight or CSP changes are needed.
    - **Mobile/Safari blocker:** `audioCtx.createMediaElementSource()` permanently detaches an `<audio>` element from the native OS media pipeline (cannot be unbound without a separate `<audio>` element). On iOS Safari this risks background/lock-screen `AudioContext` suspension, hardware silent-switch muting (without `navigator.audioSession.type = "playback"` on iOS 16.4+), and broken native AirPlay handoff.
    - **DSP caveat & future path:** `DynamicsCompressorNode` provides real-time peak/dynamics leveling rather than offline LUFS normalization. Shelved to protect mobile listening; if revisited after higher-priority work, use either desktop-only Web Audio (keeping iOS on native `<audio>`) or opt-in DSP via a separate deck pair, plus a CORS-error fallback.
  - **Acceptance Criteria:**
    - Verify CORS behavior (`crossorigin="anonymous"`) across Archive.org download redirects (`archive.org/download/...` -> `ia*.us.archive.org`).
    - Route `<audio>` through `MediaElementAudioSourceNode -> DynamicsCompressorNode -> GainNode -> destination` with gentle broadcast limiting, falling back cleanly to direct `<audio>` playback if CORS blocks Web Audio routing on any file.

- [ ] **P2-03 · Optional "AM Radio / Warmth" EQ & crackle toggle** (`Audio / UX` · *Shelved / Deferred*)
  - **Research & Deferral Note:** Shelved alongside `P2-02` due to the same `MediaElementAudioSourceNode` iOS Safari background/AirPlay risk; revisit if/when Web Audio DSP is picked back up.
  - **Acceptance Criteria:**
    - Add an optional toggle button (`Hi-Fi` / `AM Warmth`) inserting a warm bandpass/lowpass filter and subtle background vinyl/tube floor when enabled.

- [x] **P2-04 · Integrate Media Session API** (`Frontend / UX`)
  - **Acceptance Criteria:**
    - Populate `navigator.mediaSession.metadata` with track title, creator, and channel name.
    - Wire `play`, `pause`, `stop`, `previoustrack` (previous station), and `nexttrack` (next station) Media Session handlers so mobile lock screens, AirPods, and hardware media keys can surf the dial.

- [x] **P2-05 · Dual-deck gapless preloading for seamless same-channel transitions** (`Frontend / Audio`)
  - **Context:** Using a single `<audio>` element causes a 1–3s redirect/buffer pause and triggers tuning static between back-to-back tracks on the same channel.
  - **Acceptance Criteria:**
    - Unlock two reusable `<audio>` decks (`deckA` / `deckB`) on the initial `"Tune In"` tap (preserving iOS/Android background autoplay blessing) while keeping `preload="none"` outside the ~15–20s pre-buffer window to conserve cellular data on large archival MP3s.
    - Swap decks seamlessly at track end with **no tuning static** on same-channel transitions (reserving static strictly for manual channel switches and genuine stalls).

- [ ] **P2-06 · Rolling 7-day "Broadcast Log" drawer** (`Pipeline / Frontend`)
  - **Context:** Listeners want to look up a track they heard days ago without a backend database or leaving the single-page live stream. *(Scope narrowed: the car-stereo `SCAN` button was dropped in favor of existing `◄ CH` / `CH ►` + Media Session controls to avoid Archive.org buffering lag and mobile dock clutter, and the stateful tuner status indicator was already delivered across `#player-bar`, `#program-guide`, and active station cards in `P2-22`.)*
  - **Acceptance Criteria:**
    - Preserve `[previous_manifest, current_manifest]` with `effectiveFrom` UTC timestamps during builds, automatically pruning snapshots older than **7 days**.
    - Add an in-page SPA "Broadcast Log" slide-over drawer (`<dialog>`) allowing listeners to pick any station + day within the past 7 days to view the deterministically reconstructed setlist and `[Archive]` links without interrupting audio.

- [x] **P2-07 · Sleep/wake wall-clock re-sync, AirPlay metadata & unattended dead-node recovery** (`Frontend / Mobile`)
  - **Acceptance Criteria:**
    - Re-check wall-clock sync on `visibilitychange`, `pageshow`, and `online` so waking devices snap back to live broadcast time automatically if drifted >5s.
    - Add OpenGraph social preview tags, `x-webkit-airplay="allow"`, and graceful unattended recovery (advancing/waiting for the next scheduled slot instead of permanently halting if one Archive.org storage node times out).

- [x] **P2-08 · Pause 1 Hz visual preview ticker in hidden tabs & optimize `channels.json` conditional caching** (`Performance / Best Practices`)
  - **Context:**
    - `window.setInterval(refreshAllLivePreviews, 1000)` in `public/script.js` recalculates and updates 23 station cards every second even when `document.visibilityState === "hidden"`, wasting CPU and battery on background tabs while audio streams.
    - `fetch("channels.json", { cache: "no-store" })` bypasses conditional `ETag` / `304 Not Modified` revalidation (re-downloading the ~350 KB manifest on every page load) and lacks an `AbortSignal.timeout()` guard for stalled mobile connections.
  - **Acceptance Criteria:**
    - Suspend the 1-second visual DOM preview ticker while `document.hidden` is `true` and refresh immediately when returning to `visibilityState === "visible"` (coordinating cleanly with `P2-07`).
    - Switch `fetch("channels.json")` to `{ cache: "no-cache", signal: AbortSignal.timeout(15000) }` so browsers revalidate via `304 Not Modified` with fresh `Date` headers while failing cleanly on hung requests.

- [ ] **P2-09 · Design & implement AT-safe keyboard shortcuts** (`Accessibility / UX`)
  - **Context:** Deferred from `P2-04` pending dedicated planning so application shortcuts do not conflict with screen-reader / assistive-technology browse/virtual-cursor keys or violate WCAG 2.1.4 (Character Key Shortcuts).
  - **Acceptance Criteria:**
    - Conduct an accessibility planning review covering WCAG 2.1.4 compliance (modifier keys, focus scoping, remap/disable toggle, and NVDA/JAWS/VoiceOver single-key navigation conflicts) before binding global shortcuts for transport, station surfing, and mute.

- [x] **P2-10 · Harden `--fallback-url` redirect handling & private-network (SSRF) checks** (`Security`)
  - **Context:** `fetch_fallback_manifest_json()` in `.github/build_channels.py` uses Python's default `urllib.request.urlopen()` redirect handler instead of a custom `HTTPRedirectHandler` (so intermediate redirect hops are followed before `resp.geturl()` is checked), and `is_allowed_fallback_url()` only blocks literal `localhost`/`127.0.0.1`/`::1` rather than all private, loopback, or link-local IP ranges.
  - **Acceptance Criteria:**
    - Route fallback manifest requests through a dedicated `FallbackHttpsRedirectHandler` that validates every redirect hop with `is_allowed_fallback_url()`.
    - Reject private, loopback, link-local, and reserved IP literals via Python's `ipaddress` module, and add unit tests covering malicious fallback redirects and private IP literals.

- [x] **P2-11 · Fix `forced-colors` focus outline, mobile empty-state grid wrap & Recently Aired SR labels** (`Accessibility / CSS`)
  - **Context:**
    - Inside `@media (forced-colors: active)` in `public/styles.css`, `.dial-region:focus-visible` and `.screen:focus-visible` use `var(--accent)` (a hex color) instead of the `Highlight` system color keyword (with inconsistent indentation).
    - On `<= 480px` viewports, `.schedule-list li` and `.history-list li` switch to `display: grid; grid-template-columns: auto 1fr auto;`, squishing single-text-node `.schedule-empty` and `.history-empty` rows into the first `auto` column instead of spanning full width.
    - `Recently Aired` rows rely on the `title` attribute on `CH XX` for the full station name (inaccessible to touch, keyboard-only, and many screen-reader users), and `#schedule-list` / `#recently-aired-list` lack distinguishing `aria-label`s.
  - **Acceptance Criteria:**
    - Use `Highlight` for all focus outlines inside `@media (forced-colors: active)` and fix indentation.
    - Span `.schedule-empty` and `.history-empty` across `grid-column: 1 / -1` (or `display: block`) on `<= 480px`.
    - Replace `title`-only station names in `Recently Aired` with `.sr-only` station text and add descriptive `aria-label`s to `#schedule-list` and `#recently-aired-list`.

- [x] **P2-12 · Handle wake-from-sleep rollover during active gap-bridge timers** (`Bug / Concurrency`)
  - **Context:** In `public/script.js`, `checkLivePlaybackDrift()` returns early whenever `isTuningOrBridging` is `true`. If a device sleeps while `bridgeUntilNextTrack()` (`gapBridgeTimerId`) is waiting for the next slot, OS timer throttling can delay the `setTimeout`, leaving the player stuck in `"Standing By For Next Program..."` on wake even though wall-clock time has already entered the next track.
  - **Acceptance Criteria:**
    - In `checkLivePlaybackDrift()`, detect when `gapBridgeTimerId !== null` and wall-clock `sync.index !== activeTrackIndex`, immediately cancelling the stale bridge timer and re-tuning cleanly to live time.
    - Add a regression test in `tests/test_frontend_player.js` simulating wake rollover during an active gap bridge.

- [x] **P2-13 · DRY manifest track/URL validators in `build_channels.py` & clean redundant `stations.json` fields** (`DRY / Pythonic`)
  - **Context:**
    - `_extract_valid_fallback_tracks()` and `validate_manifest_data()` in `.github/build_channels.py` duplicate track-schema/duration/URL checks, and `is_allowed_archive_url()` / `is_allowed_fallback_url()` duplicate HTTPS/credential/control-char parsing.
    - Stations in `stations.json` using `"queries": [...]` still carry unused `"query": ""` and top-level `"max_items"` fields, and `README.md` / `ROADMAP.md` still mention `"22 launch stations"` in a few places despite 23 live channels.
  - **Acceptance Criteria:**
    - Extract shared `_parse_safe_https_url()` and `_validate_track_entry()` helpers in `.github/build_channels.py`, and use case-insensitive clause checks in `build_effective_query()`.
    - Remove redundant `"query": ""` / unused top-level `"max_items"` on multi-query stations in `stations.json` (while keeping validation strict) and align station-count copy in `README.md` / `ROADMAP.md`.

- [x] **P2-14 · Design brand logo mark & full favicon / icon / web manifest asset suite** (`Branding / Design`)
  - **Context:** The header `.brand` block is currently plain text with no logo mark, and `public/index.html` lacks favicons, iOS touch icons, `<meta name="theme-color">`, and a `manifest.webmanifest`.
  - **Acceptance Criteria:**
    - Finalize a minimal geometric SVG brand mark matching Archival Dial's monospace phosphor-green aesthetic (`#4ade80` dark / `#147236` light) and integrate it into `.brand` in `public/index.html`.
    - Add `favicon.svg` (adapting via `prefers-color-scheme`), `favicon.ico` / PNG fallbacks, `apple-touch-icon.png` (`180×180`), PWA icons (`192×192`, `512×512`), and `manifest.webmanifest`.
    - Add `<meta name="theme-color">` and sync it with Dark (`#111111`) / Light (`#f6f6f3`) theme changes in `applyTheme()`.

- [x] **P2-15 · Add social share card (`og:image`), Media Session lock-screen artwork & live tab title** (`Branding / UX`)
  - **Context:** `public/index.html` defines `og:title`/`og:description` without `og:image`, `navigator.mediaSession.metadata` omits `artwork`, and `document.title` stays static during playback.
  - **Acceptance Criteria:**
    - Create a branded `1200×630` `og-image.png` and wire `og:image` / `twitter:image` (`twitter:card="summary_large_image"`) in `public/index.html`.
    - Populate `MediaMetadata.artwork` (`512×512` PNG) in `public/script.js` so mobile lock screens, macOS Now Playing, and CarPlay display the Archival Dial mark.
    - Update `document.title` dynamically while playing (e.g., `▶ CH 01 Front Row Live — Archival Dial`) and revert to the default title when stopped.

- [x] **P2-16 · Add Program Guide `[ Share ]` deep-link button & in-page `[ About ]` SPA drawer** (`Frontend / UX`)
  - **Context:** Station deep-links (`#station_id`) exist in `script.js` and an `#about` SPA drawer is noted in `ROADMAP.md`, but neither is surfaced in the UI yet.
  - **Acceptance Criteria:**
    - Add a `[ Share ]` / `[ Copy Link ]` control in the Program Guide that copies the current station's deep-link URL with accessible feedback.
    - Add an in-page `#about` drawer/dialog explaining the zero-server wall-clock sync model, zero-tracking ethos, and Internet Archive attribution without interrupting live `<audio>` playback.

- [x] **P2-17 · Refresh README presentation, live UI screenshots & align 32-station / 7-band doc copy** (`Branding / Docs`)
  - **Context:** `README.md` lacks a logo header and UI screenshots, the older reference mockups (`current-UI-*.jpeg`) still show `ARCHIVE DIAL` / `archive.org/dial`, and `ROADMAP.md` still mentions 22/23 stations and 5 bands in several places.
  - **Acceptance Criteria:**
    - Add the finalized logo lockup and fresh Dark/Light screenshots of the live 32-station `Archival Dial` UI to `README.md`.
    - Update outdated station/band counts in `ROADMAP.md` to match the live 32-station / 7-band lineup.

- [x] **P2-18 · Design, branding & usability polish pass (`[AD]` logo, Up Next truncation, state clarity, sticky/mobile header & band counts)** (`Design / Branding / UX`)
  - **Context:** Live 32-station UI review (Desktop Dark/Light + 390px Mobile) identified branding and usability rough edges:
    - The current `[⚡]` zigzag mark feels generic at `16px`–`24px` and `public/og-image.png` still says `28 STATIONS`; replace with a custom `[AD]` bracket-pulse monogram and regenerate the full icon/OG asset suite.
    - In the Program Guide `Up Next` list, long titles ellipsize the `[MM:SS]` duration badge itself (`[16:3...`).
    - When audio is stopped, the selected station card still lights up in full phosphor green alongside a contradictory `ON AIR NOW (AUDIO STOPPED)` label, and `[ ▶ Play ]` has the same visual weight as secondary buttons.
    - Scrolling down the 32-station list pushes header transport controls off-screen; on 390px mobile, controls wrap onto 3 rows (~30% of viewport height) and band pills wrap across multiple lines without station counts.
  - **Acceptance Criteria:**
    - Finalize and ship the `[AD]` bracket-pulse brand mark across `public/index.html`, `favicon.svg`, `favicon.ico`, `apple-touch-icon.png`, `icon-192.png`, `icon-512.png`, and `og-image.png` (updating station count to `32 STATIONS`).
    - Render `Up Next` track durations in a dedicated `flex-shrink: 0` element so only title/creator text truncates.
    - Distinguish **selected/stopped** (`AIRING NOW • TUNER OFF` + neutral highlight) from **actively playing** (`● ON AIR` + phosphor green accent) and elevate `[ ▶ Play ]` as the primary CTA when stopped.
    - Make transport controls reachable while scrolling all 32 stations (sticky header and/or `Prev`/`Next` station buttons in the Program Guide) and tighten mobile header controls to ≤2 rows.
    - Add subtle station counts to Broadcast Bands (or section header) and make the mobile band bar horizontally scrollable.

- [x] **P2-19 · Enforce `blocklist.json` in `--verify`, guard `bool`-as-`int` schema fields & resolve fallback DNS IPs** (`Security / Integrity`)
  - **Context:** Code review of `.github/build_channels.py` found three validation/security gaps:
    - `verify_manifest()` / `validate_manifest_data()` calls `_validate_track_entry(track)` without passing `blocklist`, so adding an identifier to `blocklist.json` without rebuilding `public/channels.json` still passes `--verify`.
    - `load_and_validate_stations()` guards `isinstance(..., bool)` on `rotation.*` and `queries[*].max_items`, but omits the `bool` check on `min_sec`, `max_sec`, `max_items`, and `max_tracks_per_item` (where Python treats `True` as `1`).
    - `is_allowed_fallback_url()` blocks private/loopback IP literals via `ipaddress.ip_address()`, but does not check DNS-resolved IPs (e.g., DNS-rebinding/nip.io hostnames resolving to private ranges).
  - **Acceptance Criteria:**
    - Load `blocklist.json` in `verify_manifest()` and pass it into `validate_manifest_data()` / `_validate_track_entry()` so `--verify` fails if any blocklisted item remains in `public/channels.json`.
    - Reject `bool` values on `min_sec`, `max_sec`, `max_items`, and `max_tracks_per_item` in `load_and_validate_stations()`, with unit tests.
    - Resolve and validate host IPs (rejecting private/loopback/link-local/reserved addresses) when fetching `--fallback-url`.

- [x] **P2-20 · DRY refactor of query resolution, frontend clock/end-of-track helpers & asset cache-busting** (`DRY / Best Practices`)
  - **Context:**
    - `resolve_station_identifiers()` in `.github/build_channels.py` duplicates the `pool_rows` → `search_archive()` → filter → `select_rotated_slice()` → `_add_ids()` pipeline across `if station.get("queries"):` and `elif station["query"]:`.
    - `public/script.js` duplicates 24-hour clock formatting across `formatClock24()` and `formatClock24HM()`, and repeats the `mediaDuration > 0 && offset >= mediaDuration - MIN_REMAINING_PLAY_SEC` guard in `startActiveDeckFromMetadata()` and `checkLivePlaybackDrift()`.
    - `public/index.html` cache-busts `styles.css?v=3`, but omits cache-busters on `script.js`, `favicon.svg`, and `favicon.ico`.
  - **Acceptance Criteria:**
    - Normalize single `query` into a 1-element list inside `resolve_station_identifiers()` so both single- and multi-query stations share one loop.
    - Consolidate `formatClock24` and extract an `isNearOrPastMediaEnd(deck, offset)` helper in `public/script.js`.
    - Align cache-busting query versions on `favicon.svg`, `favicon.ico`, `styles.css`, and `script.js` in `public/index.html`.

- [x] **P2-21 · Polish `<dialog>` focus management & `<summary>` ARIA semantics** (`Accessibility`)
  - **Context:**
    - `#about-btn` lacks `aria-haspopup="dialog"` / `aria-controls="about-drawer"`, and closing `#about-drawer` does not explicitly restore focus to `#about-btn` (notably when opened via `#about` hash or non-modal fallback).
    - `#up-next-details` and `#recently-aired-details` nest `<h4>` headings inside `<summary>` (`role="button"`), where ARIA treats children of buttons as presentational and screen readers like VoiceOver strip the heading role.
  - **Acceptance Criteria:**
    - Add `aria-haspopup="dialog"` and `aria-controls="about-drawer"` on `#about-btn`, focus `#about-close-btn` when opening `#about-drawer`, and restore focus to `#about-btn` on close.
    - Replace `<h4>` inside `<summary>` with `<span class="section-subhead">` (or place headings outside `<details>`) and verify zero regressions with `tests/test_a11y_axe.py`.

- [x] **P2-22 · Streamline station dial to compact cards & sticky bottom player bar (Option B)** (`Design / Frontend / UX`)
  - **Context:** At 32 stations, rendering an `On Air` track line, elapsed/total timestamp, and ticking progress bar on every station card creates vertical bloat (~4–5 cards visible per screen), visual noise from 31 inactive progress bars, and unnecessary 1 Hz DOM updates across all 32 cards—while the currently playing track has no progress bar. Supersedes `P1-03` and incorporates the remaining layout/usability polish items from `P2-18`.
  - **Locked Decisions:**
    - **Option B (Sticky Bottom Player Bar):** Minimal top header (`[AD]` logo + `[ Theme ]` only); docked full-width bottom `<section id="player-bar" aria-label="Audio Player">` topped by a single full-width live progress bar (`role="progressbar"`, no `aria-live`), with `[ ▶ Play / ■ Stop ]`, `[ ◄ ]` / `[ ► ]` station surfing, status + active track + `MM:SS / MM:SS`, `[ Mute ]`, and desktop `VOL` meter.
    - **Accessible Stickiness:** Add `Skip to Audio Player` skip link, `scroll-padding-bottom` + footer bottom clearance (WCAG 2.4.11 Focus Not Obscured), `@media (max-height: 500px)` static fallback (WCAG 1.4.10 Reflow), `>= 44×44px` mobile touch targets, and `forced-colors` rules.
    - **Hide Mobile Volume Slider:** Hide `.volume-box` on mobile/coarse-pointer screens (`<= 640px` / touch `< 900px`) where iOS Safari ignores `audio.volume` anyway, while keeping `[ Mute ]` visible so the mobile bar stays a clean single row.
  - **Acceptance Criteria:**
    - Simplify station cards in `#channel-list` to show only station number/name, short `tagline`, and an active `● ON AIR` badge when playing; distinguish selected/stopped state from actively playing state.
    - Render the single live progress bar + elapsed/total duration in `#player-bar` and simplify the 1 Hz ticker in `public/script.js` to update only the active track.
    - Fix `Up Next` duration truncation (`flex-shrink: 0`), add station counts to Broadcast Bands with horizontal mobile scrolling, and verify with `tests/test_frontend.py` + `tests/test_a11y_axe.py`.

- [x] **P2-23 · Fix `Share`/`Copied` label-in-name drift, spoken error codes & progressbar `aria-valuetext`** (`Accessibility`)
  - **Context:**
    - In `public/script.js`, `#share-station-btn` switches visible text from `Share` to `Copied` while keeping `aria-label="Copy share link for ..."` (WCAG 2.5.3 Label in Name mismatch during copied state).
    - `handleActiveDeckError()` in `public/script.js` announces raw `${failedChannel.code}` / `${retryChannel.code}` (`"CH 01"`) instead of `formatSpokenChannelCode(...)` (`"Channel 01"`), unlike `tuneTo()` and `bridgeUntilNextTrack()`.
    - `#player-progress` (`role="progressbar"`) exposes only numeric `aria-valuenow` without human-readable `aria-valuetext` (e.g., `"04:12 of 10:00 (42%)"` or `"Tuner off"`).
  - **Acceptance Criteria:**
    - Update `#share-station-btn`'s accessible name alongside its `Copied` state (and restore on reset).
    - Use `formatSpokenChannelCode()` consistently in all `handleActiveDeckError()` screen-reader announcements.
    - Set `aria-valuetext` on `#player-progress` inside `updatePlayerBar()` and verify with `tests/test_a11y_axe.py`.

- [x] **P2-24 · DRY frontend player-bar/drawer helpers, modernize SR-only CSS & tighten `CH 15` date filter** (`DRY / Best Practices`)
  - **Context:**
    - `updatePlayerBar()` in `public/script.js` duplicates the 4-element reset block (`playerTrackInfo`, `playerTime`, `playerProgress`, `playerProgressFill`) across the `!currentChannel` and `!sync` guards; `closeAboutDrawer()` and the `#about-drawer` `close` listener duplicate `#about` hash restoration + `restoreAboutDrawerFocus()`.
    - `public/styles.css` repeats the 10-line `.sr-only` clip rules on `.dock-icon-btn .dock-btn-label` inside the mobile media query and uses deprecated `clip: rect(0, 0, 0, 0)` without `clip-path: inset(50%)`.
    - `CH 15` Slice 2 in `stations.json` uses quoted exact-token exclusions (`-title:"200"`, `-title:"201"`, `-title:"202"`) plus 15 individual year clauses instead of a Lucene date range/wildcard (`-date:[2000 TO 2029] AND -title:200* AND -title:201* AND -title:202*`), allowing 2000–2007/2022 date-coded airchecks through.
  - **Acceptance Criteria:**
    - Extract `resetPlayerBarDisplay(message)` and `handleAboutDrawerClosed()` helpers in `public/script.js`.
    - Add `clip-path: inset(50%)` alongside `.sr-only` and consolidate mobile SR-only label rules in `public/styles.css`.
    - Replace `CH 15`'s year-exclusion list in `stations.json` with `-date:[2000 TO 2029] AND -title:200* AND -title:201* AND -title:202*` and align stale `"32 stations"` counts in `ROADMAP.md` to `"30 stations"`.

---

## P3: Weekly Rotation, Dayparting & Build Resilience (Phase 4)

- [x] **P3-01 · Non-stale ISO-week seeded rotation ("Evergreen Sources, Rotating Tracks")** (`Pipeline`)
  - **Context:** Pure `downloads desc` top-N queries repeat identical tracks weekly, and pinning the exact same 30% tracks every week would also grow stale for daily listeners.
  - **Acceptance Criteria:**
    - Support per-station rotation configs seeded by ISO year+week (`YYYY-WW` + `station_id`), anchoring station identity via curated series/collections that pick *different* episodes/concerts each week and sampling at most a small multi-week-cooldown slice (e.g., 10–15%) from any finite pinned "Hall of Fame" crate.

- [x] **P3-02 · Build-time URL health validation & previous-manifest fallback** (`Pipeline / CI`)
  - **Acceptance Criteria:**
    - Add HTTP timeouts, retry with backoff, and a polite `User-Agent` header to Archive.org API requests in `build_channels.py`.
    - Optionally fetch existing deployed `channels.json` before building so if Archive.org's search API times out on one station during a Sunday cron job, the last-known-good station schedule is preserved rather than dropping the channel.

- [x] **P3-03 · 24-hour cycle fitting & full-concert sequential blocks** (`Pipeline`)
  - **Acceptance Criteria:**
    - Support full uncut sequential "Full Show / Concert Hall" blocks (`full_item_blocks: true` + `max_block_sec` cap on `CH 01`–`CH 04`) so gapless live sets play complete opener-to-encore order without mid-concert truncation or splitting blocks at cycle boundaries.
    - Support `target_duration_sec` (`86400s` / 24h originally; later updated to `104400s` / 29h so daily schedules precess by 5h/day) cycle fitting in `.github/build_channels.py`: round-robin backfill from already-fetched multi-track items (capped by `max_backfill_tracks_per_item`) on short-track stations and closest-fit trimming on oversized schedules.
  - **Follow-up Notes:**
    - Optional time-of-day **dayparting** (Morning / Daytime / Late Night) is deferred to a future phase pending discussion of global UTC sync vs. station home-timezone semantics.
    - Bumped `max_items` quotas for `CH 06` (`4.73h`), `CH 07` (`4.81h`), and `CH 12` (`6.34h`) and raised `MAX_SEARCH_POOL_ROWS` to `300` so all 32 stations now run 4h–24h cycles while preserving 3-week rotation. (Minor future curation cleanup: `CH 12`'s `title:"Persian"` clause picks up a few 1920s/40s Western jazz/orchestral tracks like *Persian Rug* / *Persian Moon* / *Dances of the Persian Slaves*.)

- [x] **P3-04 · Audit Archive.org source depth for Latin dance/regional, World Band & international public radio** (`Curation / Research`)
  - **Context:** Non-English genres (*vallenato*, *cumbia*, *merengue*, *mariachi*, *maqam*, Central Asian & Southeast Asian transfers) and international public broadcasters (CBC Canada, ABC Australia, Radio Australia, RNZ, BBC docs) often have uneven `subject:` metadata on Archive.org.
  - **Acceptance Criteria:**
    - Probe Archive.org search queries (combining English genre terms, country keywords, and native-language/title clauses) and verify playable MP3 counts and metadata cleanliness for each target pool before authoring `stations.json` changes.
    - Document findings to confirm whether *Regional Latin* (mariachi, ranchera, vallenato, Andean) has sufficient depth for a standalone station or should launch as a sub-query inside *Vintage Latin Vinyl*.
  - **Audit Findings:** Regional Latin yielded 850+ items across Mexican mariachi/ranchera/corrido (186), Colombian vallenato (428), and Andean/forró (236)—confirming standalone depth for `CH 09` (*Cantina & Cordillera*). Tightened filters across World Band & Public Radio to exclude national anthems (`Himno`), YouTube rip spam (`y2mate`/`yt1s`), religious spoken-word bleed (`Quran`/`Bible`), classical false positives (`Mozart`, `Ravel`), and CBC/BBC radio dramas (`Nightfall`, `dramatized`), and verified CBC *Brave New Waves* (58 items) for `CH 04`.

- [x] **P3-05 · Upgrade `CH 07`, `CH 09`, `CH 10` & `CH 11` with balanced regional & international public radio quotas** (`Curation`)
  - **Context:** `CH 07` uses a single unsplit query, `CH 09` omits Southeast Asia, and `CH 11` is ~95% US-centric despite rich Canadian (CBC) and Australian (ABC) public-radio holdings on Archive.org.
  - **Acceptance Criteria:**
    - Convert `CH 07` (*Trópico Shellac*) to balanced `queries` across son, bolero, tango, samba/choro, and mambo.
    - Add Southeast Asian archival recordings to `CH 09` (*Gramophone East*) once Middle East/Arabic/Turkish/Central Asian pools move to their own station.
    - Add CBC (Canada), ABC (Australia), and BBC documentary/feature clauses to `CH 11` (*Public Radio Chronicles*), Radio Australia / RCI to `CH 10` (*World Shortwave DX*), and evaluate CBC *Brave New Waves* sessions for `CH 03` / `CH 04`.

- [x] **P3-06 · Launch Wave 3 World Band & Latin expansion channels** (`Curation`)
  - **Context:** Following the `P3-04` source audit, expand the World Band to cover classic post-shellac Latin dance, regional Latin traditions, Arabic/Middle Eastern & Central Asian music, and Continental European heritage.
  - **Acceptance Criteria:**
    - Add verified `stations.json` definitions (with dial `tagline`, radio-ad `description`, and balanced `queries`) for *Vintage Latin Vinyl (Salsa, Cumbia & Merengue)*, *Cantina & Cordillera (Mariachi, Ranchera, Vallenato & Regional Latin)*, *Maqam & Silk Road (Arabic, Persian, Turkish & Central Asian)*, and *Continental Shellac (Chanson, Klezmer, Rebetiko, Fado & European Folk)*.
    - Verify every new station passes `build_channels.py --verify` with multi-hour unrestricted schedules.

- [ ] **P3-07 · Scope separate offline subagent audio-tagging & curation catalog project** (`Curation / Research / Tooling` · *Shelved / Deferred*)
  - **Context:** Broad Archive.org collections (`78rpm`, `unlockedrecordings`, `folksoundomy`, `opensource_audio`, `netlabels`) have uneven or inaccurate `subject` metadata, causing off-topic bleed on keyword-carved stations. While third parties cannot directly edit `subject` tags on Archive.org items they don't own, an offline multi-agent review pipeline can produce a verified, cleanly tagged local catalog (and optionally publish an open tag dataset / Archive.org Lists for the community).
  - **Pilot & Deferral Note:**
    - Ran a 2-stage pilot across `CH 11` (62 items) and `CH 22` (36 items): Stage 1 metadata triage resolved 75/98 items (76.5%) at zero audio bandwidth, and Stage 2 HTTP `Range` audio spot-checks (~320 KB / ~20s per clip, 23 clips) caught 3 subtle exclusions (2 unaccompanied religious sermons on `CH 11`, 1 vaudeville comedy-blues duet on `CH 22`) while confirming 20 authentic opaque-title recordings.
    - Total bleed caught: `CH 11` = **3.2%** (2/62), `CH 22` = **19.4%** (7/36, all from overly broad `subject:"folk music"` and `subject:"blues"`/`title:"blues"` clauses in `78rpm`—not `folksoundomy`).
    - **Why shelved:** Because weekly rotation draws from wide Archive.org pools (`MAX_SEARCH_POOL_ROWS: 300`), maintaining a static catalog across the dial is lower ROI than tightening the few overly broad queries in `stations.json` and focusing on listener-facing Phase 2 features (`P2-01`, `P2-06`). Revisit only if Wave 3/4 expansion relies heavily on noisy untagged collections.
  - **Planned 2-Stage Pipeline:**
    - **Stage 1 (Metadata & Filename Triage):** Fan out subagents over cached item metadata (`title`, `creator`, `description`, `subject`, `collection`, track filenames) to assign clean taxonomy tags, flag misclassified items for `blocklist.json` or rehoming to a better station, and isolate ambiguous items.
    - **Stage 2 (Audio Spot-Checking):** For ambiguous items only (e.g., `"Track 01"` / `"Unknown"`), fetch a 15–30s HTTP `Range` slice from the middle of the MP3 and classify genre, language, era, and music-vs-spoken-word using a multimodal audio model.
  - **Acceptance Criteria:**
    - Define catalog schema (`catalog.json` / SQLite) and taxonomy tags, plus how `build_channels.py` consumes verified pools while remaining 100% serverless/$0 at runtime.
    - Prototype on 1–2 highest-bleed stations first to measure precision improvement and token/runtime cost before scaling across the dial.

- [x] **P3-08 · Include pinned `identifiers` in `max_items_per_creator` diversity tracking** (`Pipeline / Best Practices`)
  - **Context:** In `.github/build_channels.py`, `resolve_station_identifiers()` tracks `creator_counts` across search sub-queries, but pinned `identifiers` do not carry creator metadata until `fetch_item_metadata()`. No station using `max_items_per_creator` currently defines pinned `identifiers`, so there is no live impact today, but combining both in the future could allow a pinned artist to exceed the cap.
  - **Acceptance Criteria:**
    - If a station enables both `identifiers` and `max_items_per_creator`, seed `creator_counts` from cached/fetched pinned item metadata (or enforce the cap during `assemble_station_tracks()`) with a unit test in `tests/test_build_channels.py`.

- [x] **P3-09 · Audit & integrate DLARC College Radio (`collection:collegeradio`) subcollections** (`Curation / Research`)
  - **Context:** DLARC's `collection:collegeradio` contains 30 audio-bearing subcollections (~4,553 unrestricted audio items). Audit confirmed `wings-radio`, `kcsb-radio`, `outsight-radio-hours`, `wxdu-radio`, `ckut-radio`, and `wnyu-radio` are clean talk/public-affairs vaults for `CH 15` (*Public Radio & Freeform FM*), whereas `wrmc-middlebury` and `auburn-university-radio` are too talk/jingle-heavy for music channels. Clean college-FM music broadcasts (`KCRW`, `KEXP`, `WFMU`, `WKCR`, `WXPN`, `KALX`, `KFJC`) were wired instead from `fmradioarchive` / `airchecks` into `CH 04` and `CH 16`.
  - **Acceptance Criteria:**
    - Evaluate `wings-radio`, `kcsb-radio`, `outsight-radio-hours`, `wxdu-radio`, `ckut-radio`, and `wnyu-radio` for balanced sub-query inclusion in `CH 15` (`stations.json`).
    - Inspect sample tracks, durations, and audio formats in `wrmc-middlebury` and `auburn-university-radio` to determine suitability for `CH 16` (*Terrestrial Time Capsule*) or the Wave 4 *90s College Radio* candidate.

- [x] **P3-10 · Integrate Helen Hartness Flanders Ballad Collection & Folkways / Ethnic Folkways holdings** (`Curation`)
  - **Context:** Archive.org audit confirmed **426** unrestricted audio items in `collection:helenhartnessflanders` (New England folk ballads on IRENE wax cylinders & archival cassettes), **1,468** unrestricted Folkways Records items (293 pre-1972 LPs in `collection:unlockedrecordings`), and **74** unrestricted Ethnic Folkways Library items across `unlockedrecordings` and `78rpm`/`georgeblood`. *(Audited and ruled out as restricted/`stream_only`: `collection:lomaxky`, `collection:uclaethnomusicologyarchive`, and `collection:uw-ethnomusicology-archives`.)*
  - **Acceptance Criteria:**
    - Add `collection:helenhartnessflanders` (checking MP3 derivative availability and track durations) to `CH 27` (*Crossroads: Blues, Folk, Gospel & Field Tapes*) in `stations.json`.
    - Evaluate targeted Folkways Records / Ethnic Folkways Library clauses across `CH 27`, World Band, and `CH 37` (*Mid-Century Classroom*).

- [x] **P3-11 · Expand existing stations with Cajun/Zydeco, Tejano/Tex-Mex & audited regional archives** (`Curation`)
  - **Context:** Archive.org depth audit showed Cajun/Zydeco/Tejano/Tex-Mex lack clean non-podcast depth for a 29h standalone station, but fit cleanly into existing channels alongside four audited regional collections/items (`jillem-full-archive` was skipped due to `0` MP3 files).
  - **Acceptance Criteria:**
    - Add filtered Cajun/Zydeco clauses (`-collection:podcasts`) to `CH 27` (*Crossroads*), `title:"Louisiana Hayride"` to Wave 3B `CH 28` (*Barn Dance & Honky-Tonk*), and `collection:KyleHuvalAndTheDixieClubRamblers` (4 `etree` Cajun concerts) to `CH 02` (*Backroom Acoustic & Club Tapes*).
    - Add `tejano`, `tex-mex`, and `conjunto` clauses to `CH 08` (*Cantina & Cordillera*) Slice 1.
    - Selectively wire `collection:vinyl_folk-dancer_records` (389 LPs, genre-filtered to exclude comedy/pop) into `CH 13` (*Continental Shellac*) and `CH 11` (*Gramophone East*).
    - Add Rajasthani Manganiar recordings (`dni.ncaa.*`, 94 items) to `CH 11` (*Gramophone East*) with `max_sec: 3000`.

- [x] **P3-13 · Launch Wave 3B Classic Dial & Archive Gaps (30 → 38 stations)** (`Curation`)
  - **Context:** Audited all Wave 3B candidates on Archive.org, refactored country/honky-tonk out of `CH 27` (*Crossroads*), renamed Bands 3/5/6 (`Public Radio, History & Sports`, `Jazz, Soul, Roots & Classical`, `Electronic, Club & Tape Underground`), and deferred *Pure Field Recordings* and *Sunday Morning Sanctuary (Sacred Music)* to Wave 4.
  - **Acceptance Criteria:**
    - Add verified `stations.json` definitions for `CH 09` *Kingston to London*, `CH 17` *History As It Happened*, `CH 18` *Classic Ballpark & Ringside Radio*, `CH 19` *University of the Air*, `CH 24` *Saddle & Frontier*, `CH 28` *Barn Dance & Honky-Tonk*, `CH 29` *Symphony Hall & Gramophone Opera*, and `CH 32` *90s Rave, UK Pirate FM & Club Mixtapes*.
    - Audit built `public/channels.json` for bleed, rebuild cleanly, and pass `build_channels.py --verify` + full Python/JS test suites.

- [x] **P3-14 · Consolidate dial (38 → 32 stations), expand Vapor Vault & reframe Short Fiction** (`Curation`)
  - **Context:** Post-Wave 3B dial audit trimmed novelty/redundant frequencies to sharpen day-to-day listenability and clear space for Wave 4 (where `CH 06` *The Unlocked Vault* is slated for retirement).
  - **Acceptance Criteria:**
    - Drop `World Shortwave DX`, `Classic Ballpark & Ringside Radio`, and `Mission Control, Numbers & The Ether` (folding international public radio into `CH 13` and reserving shortwave chimes/numbers/NASA clips for `P2-01` interstitial bumpers).
    - Fold `University of the Air` into `CH 13` (*Public Radio & Freeform FM*) and `CH 32` (*Short Fiction, Pulp & Poetics*), re-merge `Cantina & Cordillera` into `CH 07` (*Trópico & Salsa*), and merge `Atomic Age Sci-Fi` + `Midnight Horror` into `CH 17`.
    - Upgrade `CH 29` (*The Vapor Vault*) into a curated 3-slice late-night internet-culture channel (vaporwave/mallsoft/signalwave, synthwave/chillwave, Weatherscan/liminal—filtering out stems, sample packs, and breakcore), reframe `CH 32` around standalone short fiction & poetry, rename Bands 2 & 3, and rebuild/verify `public/channels.json`.

- [x] **P3-15 · Tier 1 & Tier 2.1 curation pipeline upgrades (`subject` cache, tag-spam cap, per-station filters, `0-track` refill, `--report`) & 32 → 29 station consolidation** (`Pipeline / Curation`)
  - **Context:** Post-consolidation bleed review showed `_slim_item_payload()` dropped `subject`/`date`/`language`/`description` at cache time, forcing all filtering into Lucene queries, and stations lost schedule hours whenever primary items yielded 0 playable MP3s (`CH 19` lost 16 items, `CH 06` lost 15). Meanwhile, `CH 06` (*The Unlocked Vault*, `4.9h`) caused 9 of 17 cross-station duplicates, `CH 11` (*Maqam & Silk Road*, `4.2h`) was the shortest/most fragile station, and `CH 20` + `CH 21` (`10.0h` + `7.6h`) overlapped sonically.
  - **Acceptance Criteria:**
    - Retain normalized `subject`, `date`, `language`, and truncated `description` in `.github/build_channels.py` cache; return rich search docs in `search_archive()` and add `max_subject_count`, `exclude_identifiers`, `exclude_creators`, track-level `exclude_titles`, bounded `0-track` candidate refill (up to 2 rounds from rotated reserve pools), and `--report` diagnostics.
    - Retire *The Unlocked Vault*, merge *1920s–40s Jazz* + *Wax Cylinder & Ragtime* into `CH 18` (*Shellac Jazz, Swing & Ragtime Parlor*), merge *Gramophone East* + *Maqam & Silk Road* into `CH 09`, tighten `CH 19` (*Crossroads*), `CH 22` (*Ambient*), `CH 25` (*Chrome Bias*), and `CH 26` (*The Vapor Vault*), rebuild `public/channels.json`, and pass unit tests + `--verify --report`.

- [x] **P3-17 · CI curation dashboard (`--report` in `$GITHUB_STEP_SUMMARY`), per-slice balance, cross-station dedup & `CH 23` tag-spam cap** (`Pipeline / Curation`)
  - **Context:** Tier 1 & Tier 2.1 added `--report` and `0-track` refill locally, revealing 8 remaining cross-station duplicates (`CH 04` ↔ `CH 25` WFMU, `CH 18` ↔ `CH 21` Caruso, `CH 14` ↔ `CH 15`/`CH 16` OTR) and 179–182-subject tag-spam items (`Necktar2017Volume7`/`8`) on `CH 23` (*Tracker.MOD*).
  - **Acceptance Criteria:**
    - Run `build_channels.py --report` in `.github/workflows/deploy.yml` and append the curation diagnostics table to `$GITHUB_STEP_SUMMARY` on weekly/push builds.
    - Extend `--report` in `.github/build_channels.py` to break down track count and hours per sub-query slice on multi-query stations.
    - Add an optional dial-wide cross-station deduplication pass so narrower/higher-priority stations claim shared items first without manual whack-a-mole.
    - Add `max_subject_count: 10` to `CH 23` (*Tracker.MOD*) in `stations.json` to drop tag-spam compilations.

- [x] **P3-18 · Broaden short shellac-heavy channels (`CH 09`, `CH 10`, `CH 19`) beyond 78rpm singles** (`Curation`)
  - **Context:** Even with 100% `0-track` refill, 78rpm-heavy channels (`CH 10` *Continental Shellac* `4.7h`, `CH 19` *Crossroads* `5.8h`, `CH 09` *Gramophone East & Silk Road* `7.3h`) hit a duration ceiling because 78rpm items only hold 1–2 three-minute sides.
  - **Acceptance Criteria:**
    - Audit non-shellac archival pools (`collection:folksoundomy`, `collection:vinyl_recycledrecords`, `collection:cassettetapes`, `collection:fmradioarchive`, `collection:oldtimeradio` big-band remotes) protected by Tier 1 `max_subject_count` and structured exclusions.
    - Deepen `CH 09`, `CH 10`, and `CH 19` (and optionally add 1930s–40s big-band radio remotes to `CH 18`) to reach 12–24h+ cycles without sacrificing sonic cohesion.

- [ ] **P3-16 · Local offline audio-ML bleed auditor (`tools/audit_audio.py`, `discogs-effnet` + CLAP)** (`Curation / Tooling`)
  - **Context:** Supersedes the broad dial-wide catalog scope of `P3-07` with a high-ROI, zero-CI-cost local script targeting only the 4–6 tag-noisy music channels (`CH 26` *Vapor Vault*, `CH 25` *Chrome Bias*, `CH 22` *Ambient*, `CH 19` *Crossroads*, `CH 09` *Gramophone East*, `CH 08` *Radio Sans Frontières*).
  - **Acceptance Criteria:**
    - Fetch a single 15–20s mid-track HTTP `Range` slice (~250 KB) per unique item on selected stations using `public/channels.json` + `.cache/archive_metadata/`.
    - Score each clip locally on CPU with **Essentia `discogs-effnet` (`genre_discogs400`)** (400 Discogs genre probabilities + speech/voice heads) and optional **CLAP** (`laion/larger_clap_music_and_speech`) zero-shot station-vibe prompts.
    - Output a ranked report of lowest-confidence / likely-bleed items (with top predicted genres & confidence scores) to feed owner-reviewed `exclude_identifiers` or `blocklist.json` updates—keeping $0 runtime and zero GitHub Actions dependencies.

- [ ] **P3-12 · Prototype Wave 4 *Midnight Metal & Tape-Trader FM* channel** (`Curation`)
  - **Context:** Archive.org probe confirmed deep unrestricted metal holdings across dedicated archival pools (`collection:irish-metal-archive` 266, `collection:autopsyreport` 232, `collection:airchecks` KNAC/Z-Rock 70, `radioshowarchive` 2,895, `etree`/`aadamjacobs` live metal 271, plus thousands of thrash, doom/stoner/sludge, black, and demo-tape items).
  - **Acceptance Criteria:**
    - Author balanced multi-query slices in `stations.json` combining 80s/90s metal FM airchecks & radio shows, underground demo cassettes (`irish-metal-archive`, `cassettetapes`), live/doom/stoner sets (`etree`, `aadamjacobs`, curated `netlabels`), and classic thrash/heavy/speed metal.
    - Exclude `-collection:discography-archive` (unplayable zip bundles), `-collection:tornfleshrecords`, `-collection:deemphasize`, and `-collection:podcasts`, and verify clean 29h schedule output with `build_channels.py --verify`.
