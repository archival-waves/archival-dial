# Archival Dial — Product & Engineering Roadmap

**Vision:** Build a serverless, free, 24/7 retro internet radio network powered by the Internet Archive—doing for forgotten audio, live concert tapes, 80s/90s hip-hop mixshows, public radio vaults, global shortwave, Old Time Radio, rescued vinyl, and cultural ephemera what `spelunkr.tv` does for archival video.

**Core Architectural Principles:**
- **$0 Serverless Operations:** Separate **offline curation/scheduling** (Python manifest builder + scheduled GitHub Actions) from **deterministic client-side broadcast sync** (wall-clock modulo math + Web Audio API synthesis/processing on GitHub Pages).
- **Single-Page Uninterrupted Audio Shell:** Keep the entire listening experience (Dial, Program Guide, 7-Day Broadcast Log, About) inside a **single-page app (SPA) shell** using in-page drawers/tabs and URL hashes (`#station_id`, `#broadcast-log`, `#about`) rather than multi-page HTML reloads, so browsing schedules or past setlists never destroys the `<audio>` element or triggers autoplay blocks.
- **Mobile & Background-Safe Media Pipeline:** Reuse pre-unlocked `<audio>` elements blessed on the initial `"Tune In"` tap (satisfying iOS Safari / Android Chrome background autoplay rules), stream large archival files incrementally via HTTP `Range` offsets (`preload="none"` until pre-buffer window), and treat Web Audio API effects as progressive enhancements that never block or mute background playback.

---

## Product Decisions Log

### Locked-In Decisions
1. **Lineup Scale:** Initially launched with **23 stations across 5 Broadcast Bands**, expanded in Waves 2 & 3A to 32 stations across 7 bands, tightened to 30 stations, expanded in Wave 3B to 38 stations, and consolidated post-Wave 3B to **32 stations across 7 Broadcast Bands**—re-merging regional Latin into *Trópico & Salsa*, merging *Sci-Fi* + *Midnight Horror*, folding *University of the Air* into *Public Radio* / *Short Fiction, Pulp & Poetics*, dropping novelty channels (*World Shortwave DX*, *Ballpark & Ringside*, *Mission Control & Numbers*—repurposing shortwave chimes/numbers/NASA clips as future `P2-01` interstitial bumpers), and upgrading *The Vapor Vault* into a curated 3-slice late-night internet-culture station (see [stations.json](stations.json) and [README.md](README.md)). `CH 06` (*The Unlocked Vault*) is slated for retirement once Wave 4's dedicated pre-1972 genre stations launch.
2. **Sequential vs. Shuffled Programming:** Use **sequential playback** (`playback_mode: "sequential"`) on channels where album/concert order matters (e.g., *Front Row Live*, *Backroom Acoustic*, multi-part radio serials) and deterministic track shuffling (`"shuffled"`) on variety/crate channels.
3. **Interstitials Timing:** Hold off on vintage commercials, PSAs, and station ID bumpers until **Phase 2**.
4. **Station Promo Copy Placement:** Show **both** a short **preview subtitle (`tagline`)** directly on each station row in the dial and the **fuller radio-ad promo (`description`)** inside the Program Guide when tuned in.
5. **Strict Live Broadcast Sync:** Always snap straight to live wall-clock broadcast time on tune-in, unmute, power-on, or device wake (no time-shifted pause/scrubbing; listeners use `[Archive]` links or history logs for on-demand listening).
6. **Single-Page Architecture & Seamless Dual-Deck Playback:** Stay single-page for uninterrupted audio, and use dual `<audio>` decks (`deckA` / `deckB`) in Phase 2 to pre-buffer upcoming tracks ~15–20s early—eliminating white-noise gaps on same-channel transitions while keeping tactile static for manual channel surfing and stalls.
7. **7-Day Rolling Broadcast Log (Past Setlist Archive):** Retain `[previous_week_manifest, current_week_manifest]` with `effectiveFrom` timestamps (auto-pruned after **7 days** on Sunday deploys) so an in-page drawer can mathematically reconstruct any station's setlist from the past week with zero backend database.
8. **Declarative Station Config (`stations.json`):** Move station definitions out of Python code into a standalone declarative `stations.json` config with fast pre-build schema validation.
9. **Historical Blocklist Governance:** Keep build-time item/keyword filtering minimal (broken/unplayable items only by default) in a transparent `blocklist.json`, with **mandatory owner review before adding any content filter rules** to avoid over-censorship.
10. **Rights Filtering & Attribution:** Enforce `-collection:samples_only` and `-access-restricted-item:true` (excluding 30-second DRM previews and `401/403` lending-locked files), stay 100% non-commercial/ad-free, and include a **"Support the Internet Archive"** footer link.
11. **Visual Direction (Extended Minimal Monospace UI — Dark & Light):** Clean, zero-asset 100% monospace 2-column broadcast interface extending the existing prototype's token system (reference mockups: `current-UI-dark.jpeg` and `current-UI-light.jpeg`), with Concept C's Archival Folio aesthetic available as a potential future CSS theme.
12. **Phase 1 Transport & Header Scope:** Replace `"Power / Tune In"` terminology with universal **`▶ Play` / `■ Stop`** controls (plus mute, volume bar, and Dark/Light theme toggle) in Phase 1 (the stateful status indicator later shipped in `P2-22` and **`Scan Dial`** was dropped; see Decision #16).
13. **Approved Phase 1 UI Specification (`P1-10`):** Stretched heading-button cards, `popover="auto"` Dark/Light/System theme picker, static `Mute` + `aria-pressed`, dynamic `Play`/`Stop`, visible `<h2>` section headings, and `ariaNotify()` with progressive `aria-live` fallback.
14. **Streamlined Dial & Sticky Bottom Player Bar (`P2-18` / `P2-22`, Option B):** Simplify station cards to 2 lines (station name + short `tagline`, removing per-channel `On Air` lines and progress bars), declutter the top header to brand + Theme picker, and dock a single-row sticky bottom `<section aria-label="Audio Player">` topped by one live `role="progressbar"` for the active track—with `Skip to Audio Player`, `scroll-padding-bottom`, `@media (max-height: 500px)` static fallback, and the `VOL` slider hidden on mobile screens (keeping `Mute` visible).
15. **Web Audio DSP Shelved for Mobile Reliability (`P2-02` / `P2-03`):** Live probing confirmed Archive.org serves `Access-Control-Allow-Origin: *` across redirects (31/31 reachable stations), but binding `<audio>` to `MediaElementAudioSourceNode` permanently detaches it from native OS media routing and risks iOS Safari lock-screen suspension, silent-switch muting, and broken AirPlay. Because mobile is a primary listening surface, Web Audio loudness leveling and AM Warmth EQ are deferred until higher-priority work is complete (and if revisited, should use a desktop-only or opt-in deck architecture).
16. **Drop `SCAN` Dial Seeker & Close Redundant Status Lamp (`P2-06`):** Drop the car-stereo **`SCAN`** auto-preview button—sticky player-bar `◄ CH` / `CH ►` controls and Media Session `Next`/`Previous` already make channel surfing fast, whereas auto-scanning across Archive.org streams spends too much time in 1–3s redirect/Range buffering, burns cellular data, and crowds the mobile dock. The stateful status lamp (`TUNER OFF` → `TUNING` → `● ON AIR`) is already delivered cohesively across `#player-bar`, `#program-guide`, and active station cards via `P2-22`, so no additional status lamp is needed.
17. **29-Hour Precessing Cycle (`target_duration_sec: 104400`):** Target **29 hours** instead of 24 hours across stations in `stations.json` so modulo sync shifts forward by 5 hours each day (`gcd(24, 29) = 1`). Daily listeners tuning in at the same hour hear non-overlapping programming Mon–Sat before Sunday's weekly rotation rebuild, with zero frontend changes and distinct daily schedules for the 7-day Broadcast Log.

### Open Decisions to Finalize (Later Phases)
1. **Weekly Rotation Strategy (Phase 4):** Finalize per-station rotation profiles so stations keep their signature identity without repeating fixed tracks week after week.
2. **Offline Open-Weight DJ Personas & Station Opt-In (Phase 5):** Audition `Kokoro-82M` voice personas, `ffmpeg` vintage broadcast EQ warmth, break frequency (`every_n_tracks`), and per-station opt-in rules before enabling synthesized DJ hosts across the dial.

---

## Original Launch Lineup (23 Stations → 30 Stations Across 7 Bands)

Every station includes its target Internet Archive sources, a short **Dial Tagline** (button subtitle), and a full **On-Air Promo** (Program Guide banner copy written in a radio announcer voice).

### Band 1: Live Stages, Mixshow Tapes & Rescued Vinyl
*Highlighting the **Live Music Archive (`etree`)**, **Hip-Hop Radio Archive (`hiphopradioarchive`)**, and **Unlocked Recordings (`unlockedrecordings`)**.*

* **Front Row Live (Live Music Archive)** · `sequential`
  * *Sources:* `collection:etree` (artist-sanctioned taper mics & soundboard concerts: rock, jam, funk, brass, jazz-fusion)
  * *Dial Tagline:* Raw soundboard concerts & crowd-roaring encores, 24/7.
  * *On-Air Promo:* *"Skip the box-office line and step right up to the taper's stand! Twenty-four hours of raw soundboard electricity, crowd-roaring encores, and lightning-in-a-bottle concerts straight from the Live Music Archive—no wristbands required!"*
* **Backroom Acoustic & Club Tapes** · `sequential`
  * *Sources:* `collection:etree` (folk, bluegrass, acoustic songwriter & small-club sets) + `collection:fmradioarchive` live studio sessions
  * *Dial Tagline:* Intimate club sets, wooden stages, and two-mic tapers.
  * *On-Air Promo:* *"Pull up a wooden chair in the back booth, folks. Clinking glasses, creaking stages, and intimate live performances captured on two microphones and a prayer."*
* **Boombox & Cipher: 80s/90s Hip-Hop Radio Archive**
  * *Sources:* `collection:hiphopradioarchive` (1980s–90s college, pirate, community, and late-night FM hip-hop mixshows from NYC, London, Toronto & beyond—Stretch & Bobbito on WKCR, Mr. Magic's *Rap Attack*, Capital Rap Show, live freestyles & 90-minute cassette dubs)
  * *Dial Tagline:* Uncut 80s/90s FM mixshows, dubs, and 2 AM freestyles.
  * *On-Air Promo:* *"Press record on your dual-deck boombox before the tape flips! Uncut 80s and 90s mixshows, legendary 2 AM studio freestyles, and white-label promos recorded straight off college, pirate, and city FM airwaves!"*
* **The Unlocked Vault (Orphaned Pre-1972 LPs & 45s)**
  * *Sources:* `collection:unlockedrecordings AND -access-restricted-item:true` (out-of-print vinyl digitized under the Music Modernization Act: forgotten lounge, space-age exotica, private-press soul, garage, and regional singles)
  * *Dial Tagline:* Out-of-print pre-1972 45s and private-press vinyl gems.
  * *On-Air Promo:* *"Locked in dusty record-store basements for half a century and rescued from oblivion! Out-of-print 45s, private-press curiosities, and forgotten vinyl treasures you won't find on any algorithm—spinning free once again!"*

### Band 2: World Band & Global Shortwave
*International shellac, regional vinyl, traditional field recordings, and off-air global broadcasts.*

* **Trópico Shellac: Havana to Buenos Aires**
  * *Sources:* `collection:78rpm`, `collection:georgeblood`, `collection:unlockedrecordings` (Cuban son, bolero, mambo, Argentine tango, Brazilian samba/choro, early cumbia)
  * *Dial Tagline:* Vintage son, mambo, tango, and samba on warm shellac.
  * *On-Air Promo:* *"Warm tropical nights, crackling shellac, and brass that cuts right through the humidity! From old Havana dancehalls to midnight cafés in Buenos Aires and Rio—keep your dial locked to Trópico!"*
* **Radio Sans Frontières: Highlife, Rumba & Sahara**
  * *Sources:* `collection:folksoundomy`, `collection:unlockedrecordings`, `collection:78rpm` (West African highlife, Congolese rumba/soukous, East & North African archival recordings)
  * *Dial Tagline:* Golden-era African highlife, Congolese rumba, and desert strings.
  * *On-Air Promo:* *"Broadcasting across continents at maximum wattage! Shimmering guitars from Kinshasa and Accra, desert strings, and unstoppable grooves from the golden era of African vinyl and reel-to-reel."*
* **Gramophone East: Raga, Kayō & Silk Road**
  * *Sources:* `collection:78rpm`, `collection:unlockedrecordings`, `collection:folksoundomy` (early Hindustani & Carnatic 78s, Shōwa-era Japanese jazz/kayōkyoku & min'yō, Middle Eastern & Southeast Asian transfers)
  * *Dial Tagline:* Classical ragas, Shōwa Tokyo swing, and Asian 78s.
  * *On-Air Promo:* *"From morning ragas pressed on vintage Calcutta shellac to neon-lit Shōwa Tokyo swing—journey across Asia's richest recorded heritage without leaving your armchair."*
* **World Shortwave DX & Global Airwaves**
  * *Sources:* `collection:shortwaveradioaudioarchive`, `collection:fmradioarchive`, `collection:radiohaiti` (off-air shortwave captures from BBC World Service, NHK Radio Japan, Radio Nederland, Radio Haiti, European FM sessions, and interval chimes)
  * *Dial Tagline:* Transoceanic shortwave captures, chimes, and global dispatches.
  * *On-Air Promo:* *"Bouncing off the ionosphere straight to your receiver! Catch real transoceanic dispatches, haunting station chimes, and international music broadcasts plucked live from the global ether."*

### Band 3: Public Radio, Old Time Drama & Spoken Airwaves

* **Public Radio Chronicles: Voices, Arts & Documentaries**
  * *Sources:* `collection:pacificaradioarchives`, `collection:studsterkel` (Studs Terkel WFMT conversations), `collection:radioprograms`, and archival public broadcasting interviews/documentaries (WNYC, CBC, KBOO, California Revealed reels)
  * *Dial Tagline:* Classic public radio interviews, arts, and audio documentaries.
  * *On-Air Promo:* *"Made possible by listeners like you—without a single tote-bag pledge break! Settle in for unhurried author interviews, street-level audio documentaries, and historic civic voices rescued from decades of public radio tape vaults."*
* **Left of the Dial: Community & Freeform Public FM**
  * *Sources:* Independent listener-sponsored & college/community radio archives (KPFA/WBAI/KPFK arts & countercultural specials, KBOO community features, `collection:radioprograms` cultural discussions)
  * *Dial Tagline:* Independent community radio, arts specials, and civic dispatch.
  * *On-Air Promo:* *"Spin your tuner below ninety-two megahertz where the corporate towers fade out! Fearless neighborhood reporting, midnight arts features, and volunteer-powered community radio broadcasting from the basement to the block."*
* **Late Night Noir & Mystery** *(Prototype CH 01)*
  * *Sources:* `collection:oldtimeradio` (Dragnet, Yours Truly Johnny Dollar, Philip Marlowe, Inner Sanctum, CBS Radio Mystery Theater)
  * *Dial Tagline:* Hardboiled gumshoes, alibis, and murder after midnight.
  * *On-Air Promo:* *"Wet pavement, a shadow in the frosted glass, and a .38 in the desk drawer. Pour yourself something strong and check the deadbolt—it's non-stop gumshoes, alibis, and murder after midnight!"*
* **Atomic Age Sci-Fi**
  * *Sources:* `collection:oldtimeradio` (X Minus One, Dimension X, 2000 Plus, Exploring Tomorrow)
  * *Dial Tagline:* Silver rockets, Martian colonies, and golden-age sci-fi drama.
  * *On-Air Promo:* *"Ten... nine... ignition! Thrill to silver rockets, Martian outposts, and tomorrow's strangest frontiers—adapted from the masters of golden-age science fiction!"*
* **Midnight Horror & The Unexplained**
  * *Sources:* `collection:oldtimeradio` (Lights Out, Suspense, Quiet Please) + archival UFO/paranormal lectures & late-night phenomena talk
  * *Dial Tagline:* Spine-chilling radio horror and late-night UFO reports.
  * *On-Air Promo:* *"Turn down the lamps—if you dare! Spine-chilling radio macabre paired with dead-of-night flying-saucer reports from witnesses who swear they saw lights over the highway."*
* **Golden Age Comedy & Variety**
  * *Sources:* `collection:oldtimeradio` (Jack Benny, Fibber McGee & Molly, Burns & Allen, Fred Allen)
  * *Dial Tagline:* Network radio gag writers, orchestra breaks, and studio laughs.
  * *On-Air Promo:* *"Recorded live before studio audience B! Fast-talking Vaudeville pros, big-band curtain calls, and classic living-room laughs from network radio's brightest stars."*

### Band 4: Archival & Underground Music

* **1920s–40s Jazz, Swing & Ballroom Shellac** *(Prototype CH 03)*
  * *Sources:* `collection:78rpm` / `collection:georgeblood` & early jazz archives
  * *Dial Tagline:* Red-hot 78rpm horns, smoky vocals, and ballroom swing.
  * *On-Air Promo:* *"Dropped onto a fresh steel needle at seventy-eight revolutions per minute! Red-hot horns, velvet vocals, and Harlem ballroom swing just the way it leaped out of a walnut console."*
* **Wax Cylinder & Ragtime Parlor (1895–1925)**
  * *Sources:* `collection:cylinder` & acoustic-era `collection:78rpm` (ragtime, Tin Pan Alley, brass bands, early opera & vaudeville)
  * *Dial Tagline:* Edison cylinders, ragtime pianos, and acoustic-horn pioneers.
  * *On-Air Promo:* *"Wind up the mainspring and travel back over a century to the dawn of recorded sound! Ragtime pianos, marching brass, and voices captured through an acoustic horn before microphones existed."*
* **Backporch Folk, Blues & Field Tapes**
  * *Sources:* `collection:folksoundomy`, `collection:78rpm` country/blues, Lomax & regional field recordings
  * *Dial Tagline:* Delta slide guitars, mountain fiddles, and open-reel folk.
  * *On-Air Promo:* *"No studio polish, no second takes—just delta slide guitars, mountain fiddles, work songs, and front-porch harmonies preserved on open-reel tape."*
* **Underground Ambient & Netlabel Drift** *(Prototype CH 02)*
  * *Sources:* `collection:netlabels` (pure ambient, drone, dark ambient, space music, and soundscapes—strictly excluding beat-driven club/IDM/dub-techno/downtempo and harsh-noise tags)
  * *Dial Tagline:* Deep-space synth washes, slow drones, and early-web ambient netlabels.
  * *On-Air Promo:* *"Turn down the noise of modern life. Deep-space synth washes, slow meditative drones, and subterranean ambient netlabel transmissions from the independent corners of the early web."*
* **Tracker.MOD // Demoscene & Chiptune FM**
  * *Sources:* `collection:netlabels` + Amiga/DOS tracker, keygen, and chiptune MP3 archives
  * *Dial Tagline:* Amiga trackers, demoscene anthems, and 8-bit silicon soul.
  * *On-Air Promo:* *"Sixteen channels of pure silicon soul! Demoscene anthems, crispy chiptunes, and late-night bedroom electronica engineered in sixty-four kilobytes or less."*

### Band 5: Ephemera, Oddities & Soundscapes *(Pure `spelunkr.tv` DNA)*

* **Attention Shoppers! (Retail & Mall Muzak)**
  * *Sources:* Kmart In-Store Tapes collection + vintage easy-listening/library music LPs (`collection:unlockedrecordings`)
  * *Dial Tagline:* Authentic 1980s store cassettes, organ lounge, and blue-light specials.
  * *On-Air Promo:* *"Cleanup on aisle seven! Float away on velvet department-store instrumentals, breezy electric organ, and authentic cassette loops rescued from 1989's finest fluorescent-lit shopping centers—blue-light specials included!"*
* **Mission Control, Numbers & The Ether**
  * *Sources:* NASA Apollo/Gemini mission comms loops, The Conet Project (shortwave numbers stations), marine weather & time-signal broadcasts
  * *Dial Tagline:* Cold War spy numbers stations and Apollo mission loops.
  * *On-Air Promo:* *"Cold War spy ciphers counting in the static and live telemetry from Tranquility Base. Tune into the mysterious utility frequencies you were never meant to overhear."*
* **Mid-Century Classroom, Industrial & Self-Help Vinyl**
  * *Sources:* Educational & dictation records, industrial musicals, corporate training LPs, vintage PSAs (`collection:unlockedrecordings` + `opensource_audio`)
  * *Dial Tagline:* Atomic-age classroom LPs, industrial pep songs, and vintage PSAs.
  * *On-Air Promo:* *"Posture check, class! Earnest narrators, atomic-age safety drills, corporate pep songs, and instructional vinyl guaranteed to build a brighter, more productive you!"*
* **Disembodied Poetics, Pulp & Night Trains**
  * *Sources:* `collection:naropa` (Beat poetry readings & lectures), `collection:librivoxaudio` weird/ghost short fiction, and archival transit/rain/National Park soundscapes
  * *Dial Tagline:* Beatnik poetry tapes, candlelight pulp tales, and night trains.
  * *On-Air Promo:* *"Beatnik poets at the microphone, pulp tales read by candlelight, and the lonesome clatter of a midnight sleeper train—steady company for night owls, writers, and insomniacs everywhere."*

---

## Planned Curation Expansion (Existing Station Upgrades & Wave 2 Channels)

### Existing Station Source Upgrades (✅ Shipped)
* **Muzak & Associated Transcriptions (`MuzakTranscriptions6331`, `MuzakBroadcastReels`) → Fold into `CH 20` (*Attention Shoppers! Retail & Mall Muzak*):**
  * *Context:* `CH 20` currently pulls 1980s/90s Kmart in-store cassettes (`collection:attentionkmartshoppers`) and `unlockedrecordings` easy-listening LPs, with `0` authentic Muzak transcription items.
  * *Plan:* Add `MuzakTranscriptions6331` and `MuzakBroadcastReels` (1930s–1970s reel-to-reel Muzak broadcast masters and mid-century environmental background music) directly to `CH 20` so it spans genuine mid-century Muzak reels alongside late-20th-century retail store tapes.
* **Recycled Records LP Collection (`collection:vinyl_recycledrecords`) → Deepen `CH 20` & `CH 22` (*Mid-Century Classroom, Industrial & Self-Help Vinyl*):**
  * *Context:* While 17 `vinyl_recycledrecords` LPs already surface organically via `collection:unlockedrecordings` on `CH 04`–`CH 06`, mainstream genre filters currently skip Recycled Records' deeper production/library music cues, industrial LPs, vanity private-press oddities, and novelty albums.
  * *Plan:* Add explicit `collection:vinyl_recycledrecords` clauses targeting library/background music on `CH 20` and industrial/novelty/private-press curiosities on `CH 22` rather than creating a redundant vinyl station that overlaps `CH 04`.

### Wave 2 New Channel Candidates (23 → 28 Stations, Bundled with 5 → 7 Band Reorg — ✅ Shipped)
* **Transatlantic Sessions: BBC & Classic FM Live** · *Target Band: Band 1 (`sequential`)*
  * *Sources:* `collection:fmradioarchive` via multi-query split: BBC Radio 1 / Paris Theatre / Peel Sessions (`subject:"BBC" OR title:"BBC" OR title:"Paris Theatre" OR title:"Peel"`) + classic US live FM rock broadcasts (`title:"King Biscuit" OR title:"WNEW" OR title:"KSAN" OR title:"WLIR" OR title:"KBFH"`).
  * *Editorial Gap Filled:* Captures historic 1960s–80s live studio and festival FM simulcasts (Pink Floyd, Bowie, Led Zeppelin, Elton John, Kinks, Joni Mitchell, Sade) without crowding `CH 01`'s funky jam-band `etree` soundboards or drowning out `CH 08`'s shortwave DX captures.
* **Empty Bottle & Basement Tape: Underground Club Live** · *Target Band: Band 1 (`sequential`)*
  * *Sources:* `collection:aadamjacobs` (nearly 10,000 secretly recorded live indie, punk, post-rock, noise-rock, and experimental club sets from Chicago venues) + live indie/rock radio studio sessions from `collection:freemusicarchive`.
  * *Editorial Gap Filled:* `CH 01` (`etree` jam/rock soundboards) and `CH 02` (`etree` acoustic/bluegrass) have `0` DIY punk, indie, or post-rock club recordings.
* **Terrestrial Time Capsule: 1960s–80s AM/FM Airchecks** · *Target Band: Band 1 or Band 3 (`shuffled`)*
  * *Sources:* `collection:airchecks` (unedited off-the-air terrestrial radio recordings, including 1960s–70s underground progressive FM rock and Top-40 boss-jock broadcasts with original DJ banter, station jingles, weather, and local commercials).
  * *Editorial Gap Filled:* Complements `CH 03` (80s/90s hip-hop mixshows) and `CH 09`–`CH 10` (non-commercial public/Pacifica talk) with classic music-radio airwaves that already carry period station breaks baked into the tape.
  * *Curation Note:* Enforce `min_sec: 900` (15+ minutes) so queries select full uncut broadcasts rather than "telescoped" aircheck clips where songs were edited out leaving only short DJ talk breaks.
* **Chrome Bias // Cassette Underground & WFMU Freeform** · *Target Band: Band 4 (`shuffled`)*
  * *Sources:* The Scab Cassette Archive (`archive.org/details/scabcassettearchive` — 89 GB of home-dubbed cassettes spanning free jazz, industrial, electrocumbia, Moog compilations, and horror soundtracks) + avant-garde, noise, outsider folk, and live freeform sessions from `collection:freemusicarchive` (originally curated by WFMU).
  * *Editorial Gap Filled:* `CH 18` covers smooth ambient/dub-techno netlabels and `CH 19` covers Amiga demoscene/chiptunes; neither captures raw home-dubbed cassette trading or outsider freeform experimentation.
  * *Builder Note:* If `scabcassettearchive` is structured as a large multi-file Archive.org item rather than a `collection:`, wire it via `"identifiers": ["scabcassettearchive"]` with a tuned `max_tracks_per_item`.
* **Dead Mall & Late-Night Signal // The Vapor Vault** · *Target Band: Band 4 or Band 5 (`shuffled`)*
  * *Sources:* `collection:the-vapor-vault` (preservation archive for deleted Bandcamp vaporwave, mallsoft, signalwave/broken-transmission, and plunderphonics releases).
  * *Editorial Gap Filled:* Signalwave, mallsoft, and retro commercial/weather-channel plunderphonics fit the virtual late-night dial aesthetic naturally, while giving them a dedicated frequency preserves the strict mid-century/1980s historical authenticity of `CH 20` (*Attention Shoppers!*).

### Existing Station Source Upgrades (Wave 3 — ✅ Shipped)
* **`CH 07` (*Trópico Shellac: Havana to Buenos Aires*) → Balanced Multi-Query Quotas:**
  * *Context:* `CH 07` currently runs a single monolithic query where popular 78rpm tango and Cuban mambo crowd out samba, bolero, and son, while leaving no room for 1950s–70s tropical dance vinyl or regional Latin genres.
  * *Plan:* Split `CH 07` into balanced `queries` focused strictly on golden-age shellac & ballroom (Cuban son, bolero, tango, samba/choro, mambo) while spinning out 1950s–70s Latin dance vinyl and regional/national genres into dedicated Wave 3 stations below.
* **`CH 09` (*Gramophone East*) → Add Southeast Asia (South, East & Southeast Asia):**
  * *Context:* `CH 09` currently splits its quota across South Asia, East Asia, and Middle East/Arabic/Turkish/Persian, leaving Southeast Asia (Indonesian gamelan/kroncong, Thai/Lao molam & luk thung, Vietnamese, Cambodian, Filipino transfers) unrepresented.
  * *Plan:* Once Arabic, Persian, Turkish, and Central Asian holdings move to their own *Maqam & Silk Road* station, reassign `CH 09`'s third sub-query quota to Southeast Asian archival recordings (`78rpm`, `unlockedrecordings`, `folksoundomy`).
* **`CH 10` (*World Shortwave DX*) & `CH 11` (*Public Radio Chronicles*) → International Public Broadcasters (Canada, Australia, UK & Beyond):**
  * *Context:* `CH 11` and `CH 12` are currently ~95% US-centric (`pacificaradioarchives`, `studsterkel`, `KPFA`/`WBAI`).
  * *Plan:* Add balanced `queries` sub-clauses to `CH 11` for **CBC Radio** (Canada — *Ideas*, *Morningside*, *As It Happens*, CBC docs), **ABC Australia** (*Radio National*, *Late Night Live*, Australian public-radio vaults), and **BBC** non-music features; add **Radio Australia** and **Radio Canada International (RCI)** to `CH 10`; and audit **CBC *Brave New Waves*** live studio sessions for `CH 03` / `CH 04`.

### Wave 3 Channel Candidates (Classic Dial & Archive Gaps)
*Further expansion candidates filling classic broadcast formats and major untapped Internet Archive collections:*

#### Classic Radio Staples
* **Symphony Hall & Gramophone Opera** *(✅ Shipped as `CH 29`)* · *Target Band: Jazz, Soul, Roots & Classical (`shuffled`)*
  * *Sources:* `collection:musopen`, `collection:78rpm` / `collection:georgeblood` (historic Caruso, Toscanini, and symphony shellac), and `collection:unlockedrecordings` (pre-1972 classical LPs).
  * *Editorial Gap Filled:* Classical, chamber, and opera programming are currently absent from the dial despite being a cornerstone of traditional FM and public radio.
* **Saddle & Frontier: OTR Westerns & Adventure** *(✅ Shipped as `CH 24`)* · *Target Band: Golden Age Radio Theater (`shuffled`)*
  * *Sources:* `collection:oldtimeradio` (*Gunsmoke*, *Have Gun – Will Travel*, *The Lone Ranger*, *The Six Shooter*, *Escape*, *Frontier Gentleman*).
  * *Editorial Gap Filled:* Completes the Golden Age Old Time Radio lineup alongside Noir (`CH 20`), Sci-Fi (`CH 21`), Horror (`CH 22`), and Comedy (`CH 23`).
* **History As It Happened: Newsreels, WWII & Presidential Tapes** *(✅ Shipped as `CH 17`)* · *Target Band: Public Radio, History & Sports (`shuffled`)*
  * *Sources:* `collection:oldtimeradio` (WWII dispatches, D-Day coverage, and complete broadcast days such as WJSV 1939) and `collection:presidential_recordings` (FDR, JFK, LBJ, and Reagan White House tapes; raw `collection:newsandpublicaffairs` excluded due to non-news sermon bleed).
  * *Editorial Gap Filled:* Adds live historical broadcast journalism, speeches, and 20th-century archival news reels.
* **Classic Ballpark & Ringside Radio** *(✅ Shipped as `CH 18`)* · *Target Band: Public Radio, History & Sports (`sequential`)*
  * *Sources:* `collection:oldtimeradio` and `collection:radioprograms` (1930s–1960s World Series games, championship boxing bouts, and vintage play-by-play reels).
  * *Editorial Gap Filled:* Captures classic AM play-by-play sports broadcasts, naturally suited to `playback_mode: "sequential"`.

#### Music & Culture Gaps
* **90s Rave, UK Pirate FM & Club Mixtapes** *(✅ Shipped as `CH 32`)* · *Target Band: Electronic, Club & Tape Underground (`shuffled`)*
  * *Sources:* `collection:ravearchive`, `collection:fmradioarchive` / `collection:airchecks` (pirate radio jungle/garage/DnB sets), and `collection:netlabels` (classic house, techno, and club mixes).
  * *Editorial Gap Filled:* Bridges `CH 05` (80s/90s hip-hop mixshows) and `CH 30` (chill ambient netlabels) with high-energy 90s warehouse rave and pirate-radio dance culture.
* **Kingston to London: Ska, Rocksteady, Dub & Sound System** *(✅ Shipped as `CH 09`)* · *Target Band: World Band & Global Shortwave (`shuffled`)*
  * *Sources:* `collection:unlockedrecordings` and `collection:78rpm` (calypso, mento, ska, rocksteady 45s) + `collection:netlabels` & `collection:folksoundomy` (deep dub/reggae catalog).
  * *Editorial Gap Filled:* Adds Caribbean and Jamaican roots/dub culture alongside the existing Latin (`CH 07`–`CH 08`), African (`CH 10`), and Asian (`CH 11`) World Band stations.
* **Salsa, Cumbia & Merengue: Vintage Latin Vinyl** *(✅ Shipped as `CH 08`)* · *Target Band: World Band & Global Shortwave (`shuffled`)*
  * *Sources:* `collection:unlockedrecordings`, `collection:vinyl_recycledrecords`, `collection:folksoundomy`, and `collection:78rpm` (1950s–70s salsa, Colombian & Peruvian cumbia, Dominican merengue, guaracha, boogaloo, and Puerto Rican plena/bomba).
  * *Editorial Gap Filled:* Captures the huge post-shellac body of classic Latin dance vinyl without causing era/vibe whiplash inside `CH 07`'s 1920s–50s *Trópico Shellac*.
* **Cantina & Cordillera: Mariachi, Ranchera, Vallenato & Regional Latin** *(✅ Shipped as `CH 09`)* · *Target Band: World Band & Global Shortwave (`shuffled`)*
  * *Sources:* `collection:78rpm`, `collection:georgeblood`, `collection:unlockedrecordings`, and `collection:folksoundomy` (Mexican mariachi, ranchera, corrido, norteño, son jarocho; Colombian vallenato; Andean huayno; Brazilian forró/regional folk).
  * *Editorial Gap Filled:* Gives regional and national Latin American traditions their own dedicated home (or, if non-Mexican regional tags like *vallenato* prove sparse on Archive.org, launches initially as a balanced sub-query inside *Vintage Latin Vinyl* until source depth warrants splitting).
* **Maqam & Silk Road: Arabic, Persian, Turkish & Central Asian Archives** *(✅ Shipped as `CH 12`)* · *Target Band: World Band & Global Shortwave (`shuffled`)*
  * *Sources:* `collection:78rpm`, `collection:georgeblood`, `collection:unlockedrecordings`, `collection:folksoundomy`, and `collection:opensource_audio` (classical Arabic *tarab*, Levantine & Maghreb/Andalusian oud, Turkish *sanat*/Anatolian folk, Persian *radif*, and Central Asian *shashmaqam*/Uzbek/Kazakh/Mongolian field tapes).
  * *Editorial Gap Filled:* Pulls Arabic, Persian, and Turkish recordings out of `CH 09` and adds Central Asia so both traditions get full schedules rather than a small slice of *Gramophone East*.
* **Continental Shellac: Chanson, Klezmer, Rebetiko & European Folk** *(✅ Shipped as `CH 13`)* · *Target Band: World Band & Global Shortwave (`shuffled`)*
  * *Sources:* `collection:mayrent` (Mayrent Collection of Yiddish/Klezmer 78s), `collection:78rpm`, `collection:georgeblood`, and `collection:unlockedrecordings` (French musette/chanson, Italian Neapolitan, Greek rebetiko, Portuguese fado, Spanish flamenco, Balkan brass, Irish/Scottish/Nordic trad).
  * *Editorial Gap Filled:* Rounds out the World Band with Continental European and Mediterranean archival recordings.
* **Barn Dance & Honky-Tonk: Vintage Country & Western Swing** *(✅ Shipped as `CH 28`)* · *Target Band: Jazz, Soul, Roots & Classical (`shuffled`)*
  * *Sources:* `collection:78rpm`, `collection:georgeblood`, `collection:unlockedrecordings`, `collection:airchecks`, `collection:fmradioarchive`, and `collection:oldtimeradio`/`radioprograms` (1920s–1980s honky-tonk, western swing, outlaw-era country FM airchecks & live broadcasts, hillbilly 78s, and *Grand Ole Opry* / *WLS Barn Dance* / *Louisiana Hayride* / *American Country Countdown* transcriptions).
  * *Editorial Gap Filled:* Splits classic country and western swing out of `CH 27` (*Crossroads*) into its own dedicated home.

#### Spoken Word & Background Soundscapes
* **Pure Field Recordings & Weather Band (No-Talk Soundscapes)** *(Deferred to Wave 4)* · *Target Band: Ephemera, Oddities & Soundscapes (`shuffled`)*
  * *Sources:* Needs follow-up Archive.org collection audit (`collection:field_recordings`, `collection:soundscapes`, and `collection:naturesounds` returned 0 items); target vintage *Environments* LPs (`unlockedrecordings`) and clean nature/rain/train soundscapes.
  * *Editorial Gap Filled:* Gives listeners a pure non-vocal ambient/focus/sleep soundscape channel without `CH 38`'s interleaved Beat poetry and ghost stories.
* **University of the Air: Classic Lectures, Philosophy & Lit** *(✅ Shipped as `CH 19`)* · *Target Band: Public Radio, History & Sports (`shuffled`)*
  * *Sources:* `collection:librivoxaudio`, `collection:naropa`, and `collection:pacificaradioarchives` (classic 20th-century lectures, Naropa seminars, and public-domain philosophy/essays/history; raw `opensource_audio` excluded due to sermon bleed).
  * *Editorial Gap Filled:* Surfaces long-form intellectual lectures and classic nonfiction/literature distinct from civic news (`CH 15`) and Beat/pulp night radio (`CH 38`).

### Wave 4 Channel Candidates (Remaining Dial & Archive Gaps)
*Further high-impact radio formats and major Archive.org holdings not yet covered by Waves 1–3. Note: `CH 06` (*The Unlocked Vault*) is planned for retirement once Wave 4's dedicated pre-1972 vinyl channels (*Midnight Soul*, *Blue Note After Hours*, *Jukebox 45s*) launch.*

#### Core Genre & Dial Staples
* **Midnight Soul, Jump Blues & Doo-Wop** · *Target Band: Roots, Shellac & Parlor Heritage (`shuffled`)*
  * *Sources:* `collection:unlockedrecordings`, `collection:vinyl_recycledrecords`, `collection:78rpm`, `collection:georgeblood`, and `collection:oldtimeradio` (AFRS *Jubilee* broadcasts, 1940s–70s jump blues, doo-wop 45s, R&B, soul, and funk).
  * *Editorial Gap Filled:* Bridges 1930s Delta blues (`CH 24`) and 1980s/90s hip-hop (`CH 05`), giving R&B, soul, funk, and doo-wop a dedicated home instead of burying `subject:"soul"` inside `CH 06`'s general pre-1972 grab bag.
* **Blue Note After Hours: Modern, Cool & Hard Bop Jazz** · *Target Band: Roots, Shellac & Parlor Heritage (`shuffled`)*
  * *Sources:* `collection:unlockedrecordings` (pre-1972 jazz LPs), `collection:fmradioarchive` (live jazz broadcasts & festivals), `collection:vinyl_recycledrecords`, and `collection:etree` jazz sets.
  * *Editorial Gap Filled:* Extends jazz beyond `CH 22`'s 1920s–40s 78rpm shellac era into the post-war LP era—bebop, cool jazz, hard bop, modal, spiritual, and late-night FM jazz.
* **Jukebox 45s: Rock 'n' Roll, Rockabilly, Surf & Garage** · *Target Band: Live Stages, Mixshow Tapes & Rescued Vinyl (`shuffled`)*
  * *Sources:* `collection:unlockedrecordings`, `collection:vinyl_recycledrecords`, and `collection:78rpm` (1950s–60s rock 'n' roll, rockabilly, surf instrumentals, garage 45s, and early psych).
  * *Editorial Gap Filled:* Provides a dedicated studio frequency for classic 1950s–60s rock 'n' roll, surf, and garage singles—distinct from `CH 03`/`CH 04`'s live concert tapes, `CH 17`'s airchecks, and `CH 06`'s eclectic pre-1972 mix.
* **90s College Radio, DIY Punk, Grunge & Emo** · *Target Band: Live Stages, Mixshow Tapes & Rescued Vinyl or Electronic, Club & Cassette Underground (`shuffled` or `sequential`)*
  * *Sources:* `collection:aadamjacobs`, `collection:etree` (90s alt/indie/punk tapers), `collection:fmradioarchive` (1990s BBC Peel Sessions & college FM live broadcasts), `collection:airchecks` (1990s college/alt-rock FM airchecks), `collection:collegeradio` (DLARC subcollections such as `wrmc-middlebury` and `auburn-university-radio`, pending audio audit), and `collection:folksoundomy` / `collection:opensource_audio` / `collection:freemusicarchive` (DIY 1990s punk, grunge, emo, and post-hardcore cassette demos & zine comps).
  * *Editorial Gap Filled:* Treats the 1990s (now 30+ years archival) as its own vintage radio era—keeping 60s–80s channels era-cohesive while capturing 90s basement shows, college-radio airchecks, and DIY tape-trade demos (and optionally widening `CH 03`/`CH 04`/`CH 15` where natural).
  * *Curation Note (DLARC `collegeradio`):* Much of `collection:collegeradio` is spoken-word interviews, oral histories, and station IDs rather than full music airchecks—inspect sample tracks, durations, and formats in `wrmc-middlebury` and `auburn-university-radio` before mixing them into music-focused stations.
* **Netlabel Electronica: Dub Techno, IDM, Downtempo & Ambient** · *Target Band: Electronic, Club & Cassette Underground (`shuffled`)*
  * *Sources:* `collection:netlabels` (dub techno, IDM, downtempo, trip-hop, electro, minimal techno, and beat-driven early-web electronica, e.g. 1Bit Wonder, Dusted Wax Kingdom, Kahvi, Section 27, Thinner—excluding harsh noise / `-collection:tornfleshrecords`).
  * *Editorial Gap Filled:* Now that `CH 23` (*Underground Ambient & Netlabel Drift*) is strictly focused on pure beatless ambient and drone, this candidate captures the rich uptempo/beat-driven early-web netlabel electronica, dub techno, IDM, and downtempo catalog that was intentionally filtered out of `CH 23`—filling the general underground electronic slot between `CH 23` (ambient) and Wave 3's *90s Rave, UK Pirate FM & Club Mixtapes*.
* **Midnight Metal & Tape-Trader FM** · *Target Band: Electronic, Club & Cassette Underground or Live Stages, Mixshow Tapes & Rescued Vinyl (`shuffled`)*
  * *Sources:* `collection:airchecks` (1980s–90s LA 105.5 KNAC & Z-Rock metal FM airchecks, 70 items), `collection:autopsyreport` (*The Autopsy Report Metal Radio Show*, 232 items), `collection:radioshowarchive` (live metal broadcasts & metal radio shows), `collection:irish-metal-archive` (1980s–2000s Irish underground metal demos & comps, 266 items), `collection:cassettetapes` metal demos, `collection:etree` / `collection:aadamjacobs` live metal sets (271 items), and curated `collection:netlabels` / `collection:folksoundomy` (doom, stoner, sludge, thrash, heavy/speed metal).
  * *Editorial Gap Filled:* Brings late-night metal radio, 80s/90s cassette tape-trading demos, and underground doom/thrash/heavy metal to the dial—a classic late-night FM format currently absent across all 30 stations.
  * *Curation Note:* Exclude `-collection:discography-archive` (raw `.zip`/`.rar` blog bundles with `0` playable MP3s), `-collection:tornfleshrecords`, `-collection:deemphasize`, and `-collection:podcasts`, and anchor on archival radio/demo/live pools rather than broad `opensource_audio` retail album rips.
* **Silver Screen & Spy Jazz: Film Scores, Stage & Library LPs** · *Target Band: Ephemera, Oddities & Soundscapes (`shuffled`)*
  * *Sources:* `collection:unlockedrecordings` and `collection:vinyl_recycledrecords` (classic Hollywood & European film scores, 1960s–70s spy-jazz & lounge soundtracks, Broadway cast albums, and vintage production library music).
  * *Editorial Gap Filled:* Adds cinema, stage, and library-music programming distinct from `CH 29`'s retail/mall Muzak cassettes.

#### Archive Strongholds & World/Cultural Heritage
* **Insert Coin // Console & Arcade VGM Radio** · *Target Band: Electronic, Club & Cassette Underground (`shuffled`)*
  * *Sources:* `collection:videogame_music`, `collection:opensource_audio`, and archival console/arcade/PC soundtrack rips (NES, SNES, Sega, PS1, DOS, and arcade audio).
  * *Editorial Gap Filled:* Complements `CH 26` (Amiga/DOS demoscene & tracker chiptunes) with classic console and arcade video game soundtracks.
* **Turn the Page! Saturday Morning, Storybooks & Kid Serials** · *Target Band: Ephemera, Oddities & Soundscapes (`shuffled`)*
  * *Sources:* `collection:unlockedrecordings` (Golden Records, Disneyland/Peter Pan storybook LPs, read-along 45s) and `collection:oldtimeradio` juvenile adventure serials (*Superman*, *Captain Midnight*, *The Green Hornet*).
  * *Editorial Gap Filled:* Captures nostalgic mid-century children's records and Saturday-morning adventure radio in pure `spelunkr.tv` spirit.
* **Pacific Shellac & First Voices: Hawaiian, Oceania & Indigenous Archives** · *Target Band: World Band & Global Shortwave (`shuffled`)*
  * *Sources:* `collection:78rpm`, `collection:georgeblood`, `collection:unlockedrecordings`, and `collection:folksoundomy` (golden-age Hawaiian steel guitar & slack-key 78s, Polynesian/Oceania recordings, and Indigenous/First Nations field tapes).
  * *Editorial Gap Filled:* Completes global World Band coverage alongside Latin, African, Asian, Middle Eastern, European, and slated Caribbean stations while tapping into one of the largest genres of the 78rpm shellac era.
* **Future Split of `CH 10` (*Radio Sans Frontières*) into Two African Channels** · *Target Band: World Band & Global Shortwave (`shuffled`)*
  * *Concept:* `CH 10` currently spans all five African musical regions in a single 5-query Pan-African channel. As the dial scales, split it into two dedicated frequencies so each tradition gets room to breathe:
    1. **West & Central African Grooves** (Highlife, Afrobeat, Jùjú, Congolese Rumba & Soukous)
    2. **Sahara, Horn & Southern Roots** (Tuareg/Gnawa/Berber desert strings, Manding kora, Ethio-jazz, Swahili taarab, Southern African kwela/mbaqanga, Zimbabwe jit & Madagascar)
* **Sunday Morning Sanctuary: Gospel Quartets, Spirituals & Choral Shellac** · *Target Band: Roots, Shellac & Parlor Heritage (`shuffled`)*
  * *Sources:* `collection:78rpm`, `collection:georgeblood`, `collection:folksoundomy`, and `collection:unlockedrecordings` (golden-age Black gospel quartets, sanctified blues, Sacred Harp / shape-note singing, and vintage choral/liturgical recordings).
  * *Editorial Gap Filled:* Honors a foundational Sunday-morning AM/FM radio format and one of the deepest historical categories in Archive.org's 78rpm and folk holdings (can launch standalone or initially as a sub-query inside *Midnight Soul, Jump Blues & Doo-Wop*).

### Discovered Archive.org Finds (Potential Future Homes)
*Notable off-genre holdings surfaced while auditing `CH 24` (`collection:folksoundomy` bleed) that merit evaluation for existing or future stations:*
* **Krautrock & German Underground:** `krautrock-maniac-full-archive` (e.g., *Changes (Germany)*, obscure 1970s krautrock/prog blog archive) — potential fit for `CH 27` (*Chrome Bias*) or a dedicated Euro-psych / kosmische underground station.
* **1960s Vintage Indian / Bollywood Film Music:** `www.VintageSense.com-Vintage-Indian-Music-*` (e.g., `-34`, `-35`; 1960–61 Hindi playback/film songs featuring Lata Mangeshkar, Asha Bhosle, Mohammad Rafi, Talat Mahmood) — potential fit for `CH 11` (*Gramophone East*) or a dedicated Vintage Bollywood / South Asian Cinema Vinyl station (note: filenames are verbose and would benefit from title cleanup).
* **Classic Electric Rock Bootlegs & Live Tapes:** `FleetwoodMac19700131`, `petergreen` (*Peter Green Splinter Group*), `byrdsinflight` (*The Byrds* alternate versions/live) — potential fit for `CH 03` (*Transatlantic Sessions*) or a dedicated Classic Rock Bootlegs & Outtakes channel.
* **Russian Outsider Pop & Post-Soviet Underground:** `proroksunboy` (*Пророк Санбой*) — potential fit for `CH 27` (*Chrome Bias // Cassette Underground & WFMU Freeform*) or an international outsider/lo-fi cassette frequency.
* **Modern Bedroom Indie & Spanish Indie/Garage Rock:** `HomeEp` (*The Orchestral Movement of 1932*), `blackink` (*Brendan Themes*), `MisayDay-belowTheGreen`, `packrat` (*Orquesta Arrecife*), `EloyYSusEspinas_597` (*Eloy Y Sus Espinas*), plus DIY/experimental archives like `die-or-d.i.y.-full-archive` — potential fit for a future DIY Netlabel / Bedroom Indie & Garage station (or selective inclusion in `CH 27`).
* **DLARC College Radio (`collection:collegeradio`):** 30 audio-bearing subcollections (~4,553 unrestricted audio items) inside the Digital Library of Amateur Radio & Communications:
  * *Immediate fit for `CH 14` (*Public Radio & Freeform FM*):* `wings-radio` (1,405 items), `kcsb-radio` (541), `outsight-radio-hours` (162), `wxdu-radio` (106), `ckut-radio` (21), and `wnyu-radio` (10) complement Pacifica, KPFA, CBC, and ABC public-radio holdings.
  * *Pending inspection for music/aircheck channels (`CH 15` & Wave 4 *90s College Radio*):* Because much of `collection:collegeradio` is spoken-word interviews, oral histories, and station IDs rather than full music airchecks, inspect sample track durations and formats in `wrmc-middlebury` (442) and `auburn-university-radio` (2,177) before adding them to music-focused stations.
* **Helen Hartness Flanders Ballad Collection (`collection:helenhartnessflanders`):** 426 unrestricted audio items (Middlebury College IRENE wax cylinders and archival cassette dubs of traditional New England folk ballads) — direct fit for `CH 22` (*Crossroads: Blues, Folk, Country & Field Tapes*).
* **Folkways Records & Ethnic Folkways Library:** No dedicated Archive.org collection, but **1,468** unrestricted Folkways items (including **293** pre-1972 LPs in `collection:unlockedrecordings`) and **74** Ethnic Folkways Library items across `unlockedrecordings` & `78rpm`/`georgeblood` — strong fit for `CH 22` (*Crossroads*), World Band (`CH 09`–`CH 12`), and `CH 29` (*Mid-Century Classroom* for educational/sound-effects LPs).
* **Audited & Skipped (Restricted / `stream_only`):** `collection:lomaxky` (Kentucky Alan Lomax Recordings, 1,394 items / 0 unrestricted), `collection:uclaethnomusicologyarchive` (768 items / 0 unrestricted), and `collection:uw-ethnomusicology-archives` (11 items / 10 restricted + 1 `stream_only`) — do not wire unless Archive.org access status changes.
* **Regional Roots & Specific Collection Audits (Add to Existing Channels, Not Standalone):**
  * *Cajun, Zydeco & Tejano / Tex-Mex:* Unrestricted non-podcast music depth is too thin for a 29-hour rotating standalone channel — fold **Cajun/Zydeco** (with `-collection:podcasts` & music filters) into `CH 22` (*Crossroads*) and **Tejano/Tex-Mex/Conjunto** into `CH 08` (*Cantina & Cordillera*) Slice 1 alongside `norteño`/`corrido`/`ranchera`.
  * *Kyle Huval and The Dixie Club Ramblers (`collection:KyleHuvalAndTheDixieClubRamblers`):* 4 live Cajun `etree` concerts (2023–2026) — fold into `CH 02` (*Backroom Acoustic & Club Tapes*).
  * *Herman-Shacklette Folk Dancer Collection (`collection:vinyl_folk-dancer_records`):* 389 unrestricted LPs (`78rpm_folk_dancer` has 0 unrestricted; ~50 78s live in `georgeblood`). Mixed catalog (world/European folk dance + comedy/pop LPs) — add selectively with genre filters to `CH 12` (*Continental Shellac*) and `CH 10` (*Gramophone East*).
  * *Louisiana Hayride (`title:"Louisiana Hayride"`, 552 unrestricted items, incl. `01-hello-world_202210` "At The Louisiana Hayride Tonight"):* Classic country/rockabilly radio broadcasts — add to `CH 22` (*Crossroads* honky-tonk/country slice) or reserve for the Wave 3 *Barn Dance & Honky-Tonk* channel.
  * *Rajasthani Folk Songs by the Manganiars (`IndiaCulture` / `dni.ncaa.*`, 94 unrestricted items):* NCAA archival cassette transfers (~30–45 min per MP3 side) — add to `CH 10` (*Gramophone East*, South Asia slice; note `CH 10`'s `max_sec: 1200` would need raising to `3000`–`3600` for full cassette sides).
  * *Audited & Skipped (Unplayable):* `jillem-full-archive` / `jillem-full-archive_2` (2 Zippyshare items with `0` MP3 derivatives).

### Planned Band Reorganization (Scaling from 5 → 7 Bands — ✅ Shipped)
As the dial expands from 23 stations toward 30+ across Waves 2 and 3, split the two broadest bands so browsing stays intuitive by era and mood:

1. **Split Band 4 (*Archival & Underground Music*) into two bands:**
   * **Roots, Shellac & Classical Heritage:** `CH 15` 1920s–40s Jazz & Swing, `CH 16` Wax Cylinder & Ragtime, `CH 17` Backporch Folk & Blues, *Symphony Hall & Gramophone Opera*, *Barn Dance & Honky-Tonk*.
   * **Electronic, Club & Cassette Underground:** `CH 18` Ambient & Netlabel Drift, `CH 19` Tracker.MOD // Demoscene, *Chrome Bias // Cassette Underground & WFMU*, *The Vapor Vault*, *90s Rave & UK Pirate FM*.
2. **Split Band 3 (*Public Radio, Old Time Drama & Spoken Airwaves*) into two bands:**
   * **Golden Age Radio Theater:** `CH 11` Noir & Mystery, `CH 12` Atomic Age Sci-Fi, `CH 13` Midnight Horror, `CH 14` Golden Age Comedy, *Saddle & Frontier: OTR Westerns & Adventure*.
   * **Public Radio, History & Sports:** `CH 09` Public Radio Chronicles, `CH 10` Left of the Dial, *Terrestrial Time Capsule (AM/FM Airchecks)*, *History As It Happened*, *Classic Ballpark & Ringside Radio*, *University of the Air*.

---

## Phased Milestones

### Phase 0 — Pipeline Repair, Security & Playback Reliability (✅ Completed)
- Aligned manifest builder output (`public/channels.json`) and SHA-pinned GitHub Actions workflow.
- Added MP3 derivative deduplication, `-collection:samples_only` filtering, atomic file writes, strict CSP, HTTPS Archive.org URL validation, semantic landmarks/ARIA fixes, and end-of-track duration-mismatch gap bridging.

---

### Phase 1 — Declarative Config, Launch Lineup & Selected Visual Design (✅ Completed)
*Goal: Launch the initial 23-station lineup across 5 bands with fast builds, sequential concert support, dual promo copy, and the chosen visual design (since expanded and consolidated to 30 stations across 7 bands).*

- **Declarative `stations.json` & Owner-Reviewed `blocklist.json`:** Separate station definitions (`id`, `name`, `category`, `tagline`, `description`, `playback_mode`, `query`, `identifiers`, `min_sec`, `max_sec`) from Python builder logic, backed by fast pre-build schema validation.
- **Fast, Polite Parallel Manifest Builder:** Use bounded concurrency (e.g., 4 workers + polite request pacing) and metadata caching (`actions/cache`) so building the full station lineup completes in under a minute without straining Archive.org.
- **Unrestricted Full-Stream Filtering:** Enforce `-access-restricted-item:true` alongside `-collection:samples_only` across all queries.
- **Sequential Playback Mode:** Preserve multi-track performance order for live concert channels (`etree`) and serialized shows while shuffling variety channels.
- **Visual Redesign + Dual Promo Copy + Attribution Footer:** Implement the 2-column Minimal Monospace Dark/Light UI (`current-UI-dark.jpeg` / `current-UI-light.jpeg`) with **`▶ Play` / `■ Stop`**, Mute + Volume controls, Theme toggle, short `tagline` subtitles + live progress previews on dial cards, full `description` radio-ad promos in the sticky Program Guide, and a "Support the Internet Archive" footer link.

---

### Phase 2 — Seamless Dual-Deck Playback, Live EPG, 7-Day Broadcast Log & Interstitials
*Goal: Eliminate inter-track static on continuous listening, light up the multi-channel guide, and let listeners look up past setlists without leaving the live stream.*

- **Dual-Deck Gapless Track Transitions:** Unlock two reusable `<audio>` decks (`deckA` / `deckB`) on the initial `"Tune In"` user gesture (preserving iOS/Android background autoplay permissions) and keep `preload="none"` until ~15–20s before `ended` (protecting cellular data on 80–150 MB archival MP3s). Pre-resolve Archive.org redirects and buffer the upcoming track on the standby deck, swapping instantaneously with **no white-noise static on same-channel transitions** (reserving tuning static strictly for manual channel changes and unexpected network stalls).
- **Streamlined Dial, Single Active Progress Bar & Stateful Tuner Status (`P2-18` / `P2-22`, ✅ Shipped):** Simplified the 30-station dial to compact cards (station name + short `tagline` only) with a single live progress bar in the sticky bottom player bar and coordinated stateful tuner status (`Tuner Off` → `Tuning` → `● On Air`) across the player bar, Program Guide, and active station card. (`SCAN` dial seeker dropped—see Decision #16.)
- **7-Day Rolling "Broadcast Log" (Past Setlist Drawer):** Retain `[previous_manifest, current_manifest]` with `effectiveFrom` timestamps (auto-pruning entries older than **7 days** on each weekly deploy) so an in-page SPA drawer can deterministically reconstruct and search any station's timestamped setlist over the past week with `[Archive]` links—zero database required.
- **Interstitials, Bumpers & Vintage Commercials:** Interleave 15–60s public-domain vintage radio ads, PSAs, and shortwave chimes between programs where appropriate.

---

### Phase 3 — Audio Consistency, Mobile Wake Sync & Listener QoL
*Goal: Make Archival Dial effortless to leave running all day on desktop, mobile lock screens, or living-room speakers.*

- **Sleep/Wake & Background Tab Wall-Clock Re-Sync:** Listen for `visibilitychange`, `pageshow`, and `online` events to detect drift (>5s) after a phone/laptop sleeps and snap cleanly back to live broadcast time.
- **Media Session API, AirPlay/Bluetooth & Social Cards:** Populate OS/lock-screen metadata and hardware Next/Previous station surfing, enable seamless AirPlay/Remote Playback (`x-webkit-airplay="allow"`), and add OpenGraph meta tags for rich link sharing (`/#boombox_cipher`).
- **Controls & Unattended Resilience:** Volume slider + mute toggle, keyboard shortcuts, session "Recently Aired" / local Bookmarks list, and unattended dead-node recovery (bridging smoothly to the next scheduled track if an Archive.org storage server drops offline mid-day).
- **Broadcast Audio Processor & Optional "AM Warmth" Mode:** Gentle Web Audio `DynamicsCompressorNode` loudness leveling + optional vintage receiver EQ toggle—implemented with automatic fallback to direct `<audio>` playback if `AudioContext` is suspended in background/iOS silent-switch states or blocked by missing CORS headers on a storage node redirect.

---

### Phase 4 — Non-Stale Weekly Rotation, Dayparting & Build Fallback
*Goal: Keep weekly programming fresh every Sunday while preserving each station's signature identity without track fatigue.*

- **Non-Stale Weekly Rotation ("Evergreen Sources, Rotating Tracks"):** Support per-station rotation profiles seeded by ISO week (`YYYY-WW`)—anchoring quality via curated *series/collections* (so different episodes/concerts air each week) and multi-week cooldown sampling from any pinned "Hall of Fame" crate rather than repeating the same fixed 30% tracks every week.
- **Last-Known-Good Station Fallback & 24-Hour Cycle Fitting:** Preserve a station's previous healthy manifest entry if an Archive.org search query temporarily errors during a Sunday build, and explore optional 24-hour / dayparted schedule alignment.
- **Offline Subagent Audio-Tagging & Verified Curation Catalog (`P3-07`, Separate Tooling Project):** Build an offline 2-stage subagent auditor (Stage 1 metadata/filename triage + Stage 2 15–30s HTTP `Range` audio spot-checks on ambiguous items) to produce a clean, verified tag catalog that replaces fragile boolean keyword heuristics on noisy Archive.org collections and can optionally be published as an open community dataset.

---

### Phase 5 — Offline Open-Weight Radio DJ Hosts (`Kokoro-82M`)
*Goal: Add optional, period-warm radio DJ back-announcements and Internet Archive support reminders at $0 serverless cost without breaking wall-clock sync or bloating git history.*

- **Offline Sunday CPU Synthesis (`Kokoro-82M` / `kokoro-onnx`):** During the weekly GitHub Actions build, synthesize ~10–15s mono MP3 DJ breaks (`"type": "dj_break"`, exact decoded duration measured at build time) that identify the station, recap the last 3–4 tracks and artists, introduce the upcoming program, and periodically (~every 3rd break) remind listeners to support the Internet Archive (`archive.org/donate`). Seamless Song → DJ → Song handoffs ride directly on Phase 2's dual-deck preloader (`P2-05`) and interstitial schema (`P2-01`).
- **Broadcast Copy Sanitizer:** Clean raw Archive.org metadata before synthesis—stripping taper/format tags (`[SBD]`, `[FLAC]`, `24bit`), disc/track codes (`d2t03`), date prefixes, `->` segue arrows, and `"Unknown"` creators, and falling back automatically to a short station ID + Archive support bumper whenever adjacent track titles look noisy or unpronounceable.
- **Per-Band Voice Personas & Vintage `ffmpeg` Mastering:** Assign distinct Kokoro voices per Broadcast Band (e.g., late-night FM baritone for Jazz/Noir/Ambient, mid-century announcer for OTR/Shortwave, laid-back college-FM host for Live/Freeform) and pass generated clips through an offline `ffmpeg` ribbon-mic chain (`100 Hz – 7 kHz` bandpass roll-off, `-16 LUFS` loudness normalization, and subtle room/tape warmth) to avoid crisp-digital vs. vintage-shellac acoustic whiplash.
- **Concert-Safe & Opt-In Placement Rules:** Configure DJ breaks per station in `stations.json`—every 4–5 tracks on `shuffled` music/crate stations, **strictly between full concert blocks** (never mid-set) on `sequential` live concert stations (`CH 01`, `CH 02`), and disabled (or shortwave chimes/vintage PSAs only) on utility/dramatic frequencies like `CH 21`.
- **Git-Clean Artifact Caching & Sync-Preserving Listener Toggle:** Keep generated `public/bumpers/*.mp3` (~20 MB) out of git history by caching them in `actions/cache` keyed to the manifest hash and uploading them solely in the GitHub Pages artifact (allowing `'self'` in `media-src` and `./bumpers/*.mp3` in URL validation). Provide a **`[ DJ: On / Chime ]`** UI preference that substitutes gentle room tone or an interval chime during `"type": "dj_break"` slots for archival purists while keeping 100% wall-clock sync.
