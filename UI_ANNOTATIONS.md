# Archival Dial — Phase 1 UI Design Annotations (Final Draft)

**Reference Mockups:** [current-UI-dark.jpeg](current-UI-dark.jpeg) (Dark Mode) and [current-UI-light.jpeg](current-UI-light.jpeg) (Light Mode)  
**Scope:** Phase 1 Single-Page App (SPA) Frontend Specification (`P1-10`)

---

## Resolved UX & Accessibility Decisions

1. **1-Click Station Tuning + Stretched Heading Button Pattern:** Clicking any station card immediately starts live playback. Under the hood, each card is an `<article class="station-card">` whose interactive `<button>` wraps **only** the channel heading (`<h4><button>...</button></h4>`), using `.station-btn::after { inset: 0 }` to stretch the click/tap target over the whole card. Screen-reader `Tab` and heading (`H`) navigation stay concise, while static elapsed/duration text (`04:18 / 11:42`) remains readable on demand outside the button without triggering live-region interruptions.
2. **Theme Picker (`Dark` / `Light` / `System` Popover Menu):** Modeled after `developer.chrome.com`, the header `[ Theme ▾ ]` button opens a lightweight native HTML `popover="auto"` menu containing a radio group (`Dark`, `Light`, `System`), defaulting first-time visitors to **Dark** (unless changed to `Light` or `System`, persisted in `localStorage` and listening to `prefers-color-scheme` changes when set to `System`).
3. **Mobile Stacking Order (`< 900px`):** Places a compact Program Guide (Now Playing + collapsible `<details>` `Up Next` drawer) above the Broadcast Bands filter and 22-station list so active playback is immediately visible on phones without burying the dial.
4. **`Up Next` Row Count & Clock Format:** Displays up to **6 upcoming tracks** (`min(6, channel.tracks.length - 1)`) using fixed-width **24-hour `HH:MM:SS`** timestamps (with optional system locale preference deferred to a later enhancement).
5. **Transport & Mute ARIA Patterns:**
   - **Play / Stop (`#play-stop-btn`):** Dynamic action label (`Play` ↔ `Stop`), `aria-hidden="true"` on `▶`/`■` icons, **no `aria-pressed`** (styled via `data-playing="true"`).
   - **Mute (`#mute-btn`):** Static label (`Mute`) **with `aria-pressed="false|true"`** so screen readers never announce contradictory `"Unmute, pressed"` states.
6. **Symmetrical Landmarks & Zero-Gap Heading Outline (`h1` → `h4`):**
   - Visible compact uppercase `<h2>` eyebrow headings (`text-transform: uppercase` in CSS over normal Title Case HTML text) for **Broadcast Bands**, **Radio Stations**, and **Program Guide**, connected via `aria-labelledby`.
7. **Screen-Reader Notifications (`ariaNotify()` + Progressive Fallback):** Uses `document.ariaNotify(message, { priority: "normal" })` for dynamic playback/status announcements, falling back automatically to `#sr-announcer` (`aria-live="polite"`) on browsers without `ariaNotify` support.

---

## 1. Visual Tokens & Theme Architecture

- **Typography:** 100% system/native monospace stack (`ui-monospace, "SFMono-Regular", Menlo, Monaco, Consolas, "Liberation Mono", monospace`) — zero external font requests, strict CSP (`default-src 'self'`) compliant.
- **Case Styling:** All uppercase headings and labels are authored in normal Title Case in HTML/JSON and styled via CSS `text-transform: uppercase` so screen readers never spell short words (`LIVE`, `AM`, `US`) as acronyms.
- **Geometry:** Sharp `0px` square corners, `1px solid` structural borders, `1px dashed` schedule row dividers, zero drop-shadows or textures.
- **Color Tokens (`:root` Dark Mode vs. `[data-theme="light"]` Light Mode):**

| Token | Dark Mode (`default`) | Light Mode (`[data-theme="light"]`) | Usage |
| :--- | :--- | :--- | :--- |
| `--bg` | `#111111` | `#f6f6f3` | Page background |
| `--surface` | `#1e1e1e` | `#ffffff` | Station cards, buttons & theme popover |
| `--panel` | `#0d0d0d` | `#ffffff` | Recessed right-hand Program Guide panel |
| `--border` | `#3a3a3a` | `#cccccc` | Card, button, popover, and panel outlines |
| `--border-hover` | `#777777` | `#888888` | Interactive hover border |
| `--divider` | `#242424` | `#e2e2de` | Hairline rules, dashed schedule dividers & unfilled progress track |
| `--text` | `#eeeeee` | `#18181b` | Primary titles & active copy |
| `--muted` | `#a8a8a8` | `#575757` | Subtitles, catalog IDs, durations & inactive metadata (WCAG AAA >= 7.0:1 on dark surfaces, >= 5.7:1 on active card) |
| `--accent` | `#4ade80` | `#147236` | Active borders, `CH XX` prefix, timestamps, active progress bar & links (deepened in Light Mode for WCAG AA >= 5.2:1 contrast on `#e3f6ea`) |
| `--active-bg` | `#183326` | `#e3f6ea` | Active station card & selected button fill |

- **Decorative Brackets (`[ ... ]`):** Rendered visually via CSS pseudo-elements with empty-string alt text and a 1-line legacy fallback so modern screen readers skip the punctuation while older browsers still render the brackets:
  ```css
  .bracket-btn::before {
    content: "[ ";
    content: "[ " / "";
  }
  .bracket-btn::after {
    content: " ]";
    content: " ]" / "";
  }
  ```

---

## 2. Document Landmarks, Heading Outline & Region Breakdown

### Semantic Landmark & Heading Tree

- `<header class="site-header">` *(ARIA `banner` landmark)*
  - `<h1>Archival Dial</h1>`
- `<main id="main-content">` *(ARIA `main` landmark — wraps Regions 2, 3, and 4)*
  - **Region 2 — Band Filter Container:**
    - `<h2 id="bands-heading">Broadcast Bands</h2>` *(visible compact eyebrow)*
    - `<div id="category-bar" role="group" aria-labelledby="bands-heading">`
  - **Region 3 — Station Dial (`<section id="channel-list" aria-labelledby="stations-heading">` — ARIA `region` landmark):**
    - `<h2 id="stations-heading">Radio Stations</h2>` *(visible compact eyebrow)*
    - `<div class="category-group">` *(plain `<div>` per band so Landmarks rotor isn't spammed with 5 extra regions)*
      - `<h3>Live Stages, Mixshow Tapes &amp; Rescued Vinyl</h3>`
      - `<article class="station-card">` → `<h4><button class="station-btn">CH 01 — Front Row Live</button></h4>`
  - **Region 4 — Program Guide (`<section class="screen" aria-labelledby="guide-heading">` — ARIA `region` landmark):**
    - `<h2 id="guide-heading">Program Guide</h2>` *(visible compact eyebrow)*
    - `<h3>CH 01 — Front Row Live</h3>`
    - `<h4 id="playback-state-label">Now Playing</h4>`
    - `<h4>Up Next</h4>`
- `<footer class="site-footer">` *(ARIA `contentinfo` landmark)*

---

### Region 1: Top Header & Transport Bar (`<header class="site-header">`)

- **Element 1A — Brand Block (`.brand`):**
  - `<h1>Archival Dial</h1>` (`text-transform: uppercase`, bold `1.25rem`).
  - `<p class="brand-subtitle">24/7 Virtual Radio • Internet Archive</p>` (`0.82rem`, `var(--muted)`).
- **Element 1B — Transport & Preferences Controls (`.controls`):**
  1. **Play / Stop Button (`#play-stop-btn`):**
     - **Stopped state:** `[ ▶ Play ]` (`<span aria-hidden="true">▶</span> Play`). Clicking unlocks audio and syncs to live wall-clock offset on `currentChannel`.
     - **Playing / Tuning state:** `[ ■ Stop ]` (`<span aria-hidden="true">■</span> Stop`, `data-playing="true"` styled in `--active-bg` + `var(--accent)`). Remains `[ ■ Stop ]` while buffering so playback can always be cancelled immediately.
  2. **Mute Toggle Button (`#mute-btn`):**
     - `type="button"`, static text `Mute`, `aria-pressed="false|true"`.
     - Styled in `--active-bg` + `var(--accent)` when `aria-pressed="true"`. Mutes both `<audio>` and Web Audio tuning static bursts.
  3. **Volume Control (`#volume-box`):**
     - `VOL` label + interactive 10-segment visual meter backed by native `<input type="range" id="volume-slider" min="0" max="100" step="5" aria-label="Volume">` + fixed-width `3ch` percentage readout (`80%`).
     - Persisted in `localStorage` (`archivalDial.volume`); raising above `0%` while muted automatically unmutes.
  4. **Theme Picker Button & Popover (`#theme-btn` + `#theme-menu`):**
     - Trigger button (`popovertarget="theme-menu"`): `[ Theme: Dark ▾ ]` (reflects current selection: `Dark`, `Light`, or `System`).
     - Anchored native `<div id="theme-menu" popover="auto" role="dialog" aria-label="Appearance theme">` containing a `<fieldset>` / radio group with three options:
       - `Dark` *(initial default)*
       - `Light`
       - `System` *(follows OS `prefers-color-scheme` dynamically)*
     - Native `popover="auto"` provides built-in `Escape` dismissal, outside-click light dismiss, and focus return; arrow keys move cleanly between options.

---

### Region 2: Broadcast Band Filter Bar

- **Heading:** Visible `<h2 id="bands-heading" class="eyebrow-heading">Broadcast Bands</h2>`.
- **Group:** `<div class="category-bar" id="category-bar" role="group" aria-labelledby="bands-heading">` with 6 bracketed filter buttons:
  - `All`, `Live Stages & Vinyl`, `World Shortwave`, `Public & OTR`, `Archival Music`, `Ephemera`.
- **State:** Active filter sets `aria-current="true"`. Filtering updates Region 3 without interrupting playback in Region 4.

---

### Region 3: Left Column — Station Dial (`<section id="channel-list" aria-labelledby="stations-heading">`)

- **Heading:** Visible `<h2 id="stations-heading" class="eyebrow-heading">Radio Stations</h2>`.
- **Band Group (`<div class="category-group">`):**
  - `<h3>` band title (`text-transform: uppercase`, bottom `1px solid var(--border)`).
- **Station Card (`<article class="station-card">`):**
  - `position: relative`, `--active-bg` + `1px solid var(--accent)` when `data-active="true"`; `--surface` + `1px solid var(--border)` when inactive.
  - Whole-card keyboard focus ring via `.station-card:has(.station-btn:focus-visible) { outline: 2px solid var(--accent); outline-offset: 2px; }`.
  - **Internal Card Structure:**
    1. **Heading + Stretched Button:** `<h4 class="station-heading"><button type="button" class="station-btn" aria-current="true"><span class="ch-code">CH 01</span> — Front Row Live (Live Music Archive)</button></h4>` with `.station-btn::after { content: ""; position: absolute; inset: 0; }`.
    2. **Dial Tagline:** `<p class="station-tagline">Raw soundboard concerts &amp; crowd-roaring encores, 24/7.</p>`
    3. **Live `On Air` & Elapsed/Duration Row:**
       - `<span class="station-on-air">On Air: Dark Star — Grateful Dead</span>` (ellipsis overflow)
       - `<span class="station-time">04:18 / 11:42</span>` (plain non-live text outside `<button>`, readable on demand by screen readers without alert spam)
    4. **Decorative Progress Bar (`aria-hidden="true"`):** `3px` bar filled to `(offset / duration) * 100%` (`var(--accent)` on active station, `var(--muted)` on inactive stations).
  - **URL Hash Sync:** Selecting a station updates `location.hash` (`#front_row_live`) via `history.replaceState`, and initial load honors any valid `#station_id` hash.

---

### Region 4: Right Column — Sticky Program Guide (`<section class="screen" aria-labelledby="guide-heading">`)

- **Heading:** Visible `<h2 id="guide-heading" class="eyebrow-heading">Program Guide</h2>`.
- **Element 4A — Tuned Station Banner & Promo:**
  - `<h3>CH 01 — Front Row Live</h3>` (`text-transform: uppercase`)
  - `<p class="station-promo">`: Quoted full radio-ad promo (`channel.description`), separated below by a `1px solid var(--divider)` rule.
- **Element 4B — Playback Status & Active Track:**
  - `<h4 id="playback-state-label">` (`text-transform: uppercase`): `Now Playing` | `On Air Now (Audio Stopped)` | `Tuning Stream...` | `Standing By For Next Program...` | `Signal Lost — Re-Acquiring (1/3)...`.
  - Bold track + creator line (`Dark Star (Live Soundboard) — Grateful Dead`).
  - Attribution row: `ID: <identifier>` on left + `[Archive]` link on right (`aria-label="View <Title> on Internet Archive (opens in new tab)"`).
- **Element 4C — `Up Next` Schedule List (Collapsible `<details open>` on Desktop, Compact Toggleable on `< 900px` Mobile):**
  - `<h4>Up Next</h4>` (`text-transform: uppercase`).
  - `<ol id="schedule-list">` with up to **6** upcoming items (`01`..`06`, 24-hour `<time>` in `var(--accent)`, `Title — Creator [MM:SS]`, and right-aligned `[Archive]` link).

---

### Region 5: Bottom Attribution Footer (`<footer class="site-footer">`)

- `100% non-commercial archival broadcast • Audio courtesy of archive.org • ` + `<a href="https://archive.org/donate" target="_blank" rel="noopener noreferrer">[Support the Internet Archive]</a>`.

---

## 3. Data Schema Mapping (`stations.json` → `public/channels.json`)

```json
{
  "id": "front_row_live",
  "code": "CH 01",
  "name": "Front Row Live (Live Music Archive)",
  "category": "Live Stages, Mixshow Tapes & Rescued Vinyl",
  "shortCategory": "Live Stages & Vinyl",
  "tagline": "Raw soundboard concerts & crowd-roaring encores, 24/7.",
  "description": "Skip the box-office line and step right up to the taper's stand! Twenty-four hours of raw soundboard electricity, crowd-roaring encores, and lightning-in-a-bottle concerts straight from the Live Music Archive—no wristbands required!",
  "playbackMode": "sequential",
  "totalDuration": 24810.5,
  "tracks": [
    {
      "title": "Dark Star (Live Soundboard)",
      "creator": "Grateful Dead",
      "identifier": "gd1972-08-27.sbd.hollister.2199",
      "source": "https://archive.org/details/gd1972-08-27.sbd.hollister.2199",
      "url": "https://archive.org/download/gd1972-08-27.sbd.hollister.2199/gd72-08-27d3t01.mp3",
      "duration": 702.0
    }
  ]
}
```
