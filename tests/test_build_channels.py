import importlib.util
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest import mock
import urllib.error
import urllib.request

REPO_ROOT = Path(__file__).resolve().parent.parent
BUILDER_PATH = REPO_ROOT / ".github" / "build_channels.py"

_spec = importlib.util.spec_from_file_location("build_channels", BUILDER_PATH)
bc = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(bc)

EMPTY_BLOCKLIST = {
    "identifiers_lower": set(),
    "title_keywords_lower": [],
    "file_patterns_lower": [],
}


def compute_sync_state(tracks, total_duration, now_ms):
    """Reference wall-clock modulo sync matching public/script.js getSyncState()."""
    if not tracks or total_duration <= 0:
        return None
    cursor = ((now_ms / 1000.0) % total_duration + total_duration) % total_duration
    for idx, track in enumerate(tracks):
        if cursor < track["duration"]:
            return idx, track, cursor
        cursor -= track["duration"]
    return 0, tracks[0], 0.0


class TestArchiveUrlAndRedirectSecurity(unittest.TestCase):
    def test_allowed_archive_urls(self):
        self.assertTrue(bc.is_allowed_archive_url("https://archive.org/metadata/item1"))
        self.assertTrue(
            bc.is_allowed_archive_url(
                "https://ia800500.us.archive.org/12/items/item1/track.mp3"
            )
        )
        self.assertTrue(
            bc.is_allowed_archive_url(
                "https://archive.org/download/item1/track.mp3",
                required_prefix="/download/",
            )
        )
        self.assertTrue(
            bc.is_allowed_archive_url(
                "https://archive.org/details/item1",
                required_prefix="/details/",
            )
        )

    def test_rejects_insecure_credentialed_offdomain_or_wrong_prefix_urls(self):
        invalid_urls = [
            "http://archive.org/download/item1/track.mp3",
            "https://evil.example.com/download/item1/track.mp3",
            "https://archive.org.evil.example.com/download/item1/track.mp3",
            "https://user:pass@archive.org/download/item1/track.mp3",
            "https://user@archive.org/download/item1/track.mp3",
            "https://archive.org/download/../details/item1",
            "https://archive.org/download/item1/%2e%2e/details/item2",
            "https://archive.org/download/item1/%252e%252e/details/item2",
            "https://archive.org/download/item1\\track.mp3",
            "javascript:alert(1)",
            "",
        ]
        for bad in invalid_urls:
            with self.subTest(url=bad):
                self.assertFalse(bc.is_allowed_archive_url(bad))

        self.assertFalse(
            bc.is_allowed_archive_url(
                "https://archive.org/details/item1",
                required_prefix="/download/",
            )
        )
        self.assertFalse(
            bc.is_allowed_archive_url(
                "https://archive.org/download/",
                required_prefix="/download/",
            )
        )

    def test_redirect_handler_permits_archive_subdomains_and_blocks_downgrades(self):
        handler = bc.ArchiveHttpsRedirectHandler()
        req = urllib.request.Request("https://archive.org/download/item1/track.mp3")

        redirected = handler.redirect_request(
            req,
            fp=None,
            code=302,
            msg="Found",
            headers={},
            newurl="https://ia601509.us.archive.org/10/items/item1/track.mp3",
        )
        self.assertIsNotNone(redirected)
        self.assertEqual(
            redirected.full_url,
            "https://ia601509.us.archive.org/10/items/item1/track.mp3",
        )

        for unsafe_target in (
            "http://ia601509.us.archive.org/10/items/item1/track.mp3",
            "https://attacker.invalid/track.mp3",
            "https://user:secret@archive.org/download/item1/track.mp3",
        ):
            with self.subTest(target=unsafe_target):
                with self.assertRaises(urllib.error.URLError):
                    handler.redirect_request(
                        req,
                        fp=None,
                        code=302,
                        msg="Found",
                        headers={},
                        newurl=unsafe_target,
                    )


class TestCacheValidation(unittest.TestCase):
    def test_valid_and_invalid_cached_payloads(self):
        now = 1_800_000_000.0
        valid = {
            "cached_at": now - 120,
            "metadata": {"creator": "Artist", "title": "Show"},
            "files": [{"name": "01_intro.mp3", "length": "120"}],
        }
        self.assertTrue(bc.is_valid_cached_item(valid, now=now))

        future_ts = {**valid, "cached_at": now + 60}
        expired_ts = {**valid, "cached_at": now - bc.CACHE_TTL_SEC - 1}
        bool_ts = {**valid, "cached_at": True}
        bad_meta = {**valid, "metadata": ["not-a-dict"]}
        bad_files = {**valid, "files": [{"name": ""}]}

        for bad in (future_ts, expired_ts, bool_ts, bad_meta, bad_files):
            self.assertFalse(bc.is_valid_cached_item(bad, now=now))

    def test_fetch_item_metadata_rejects_future_cache_and_refetches(self):
        with tempfile.TemporaryDirectory() as tmp:
            cache_dir = Path(tmp)
            cache_path = bc._cache_file_for_identifier("sample_item", cache_dir)
            bc.write_json_atomic(
                cache_path,
                {
                    "cached_at": time.time() + 86400,
                    "metadata": {"creator": "Tampered"},
                    "files": [{"name": "track.mp3"}],
                },
            )
            fresh_api_payload = {
                "metadata": {"creator": "Verified Archive Artist", "title": "Concert"},
                "files": [{"name": "01_opening.mp3", "length": "180"}],
            }
            with mock.patch.object(bc, "fetch_json", return_value=fresh_api_payload) as mocked_fetch:
                result, from_cache = bc.fetch_item_metadata("sample_item", cache_dir=cache_dir)
                self.assertFalse(from_cache)
                mocked_fetch.assert_called_once()
                self.assertEqual(result["metadata"]["creator"], "Verified Archive Artist")


class TestTrackExtractionAndOrdering(unittest.TestCase):
    def test_deduplicates_mp3_derivatives_and_cleans_fallback_titles(self):
        data = {
            "metadata": {"creator": ["Grateful Dead", "Live Archive"]},
            "files": [
                {"name": "01_Dark_Star.flac", "format": "Flac", "source": "original", "length": "600"},
                {
                    "name": "01_Dark_Star_64kb.mp3",
                    "original": "01_Dark_Star.flac",
                    "format": "64Kbps MP3",
                    "source": "derivative",
                    "length": "600",
                },
                {
                    "name": "01_Dark_Star_vbr.mp3",
                    "original": "01_Dark_Star.flac",
                    "format": "VBR MP3",
                    "source": "derivative",
                    "length": "10:00",
                },
                {
                    "name": "02_Private_Bonus.mp3",
                    "format": "VBR MP3",
                    "source": "original",
                    "length": "300",
                    "private": "true",
                },
                {
                    "name": "03_Short_Tuning.mp3",
                    "format": "VBR MP3",
                    "source": "original",
                    "length": "15",
                },
            ],
        }
        tracks = bc.extract_item_tracks("gd1972-test", data, 60, 1800, EMPTY_BLOCKLIST)
        self.assertEqual(len(tracks), 1)
        self.assertEqual(tracks[0]["title"], "Dark Star")
        self.assertEqual(tracks[0]["creator"], "Grateful Dead, Live Archive")
        self.assertEqual(tracks[0]["duration"], 600.0)
        self.assertTrue(tracks[0]["url"].endswith("/01_Dark_Star_vbr.mp3"))

    def test_multidisc_natural_sequential_ordering_and_station_assembly(self):
        concert_a = {
            "metadata": {"creator": "Band A"},
            "files": [
                {"name": "showA_d2t01.mp3", "format": "VBR MP3", "length": "200", "title": "A-D2T1"},
                {"name": "showA_d1t10.mp3", "format": "VBR MP3", "length": "200", "title": "A-D1T10"},
                {"name": "showA_d1t02.mp3", "format": "VBR MP3", "length": "200", "title": "A-D1T2"},
            ],
        }
        concert_b = {
            "metadata": {"creator": "Band B"},
            "files": [
                {"name": "showB_02.mp3", "format": "VBR MP3", "length": "180", "title": "B-2", "track": "2"},
                {"name": "showB_01.mp3", "format": "VBR MP3", "length": "180", "title": "B-1", "track": "1"},
            ],
        }
        metadata_by_id = {"concert_a": concert_a, "concert_b": concert_b}
        seq_station = {
            "id": "front_row_live",
            "playback_mode": "sequential",
            "min_sec": 60.0,
            "max_sec": 1200.0,
            "max_tracks_per_item": 5,
        }
        assembled = bc.assemble_station_tracks(
            seq_station,
            ["concert_a", "concert_b"],
            metadata_by_id,
            EMPTY_BLOCKLIST,
        )
        titles = [t["title"] for t in assembled]
        self.assertEqual(len(titles), 5)

        a_positions = [titles.index(t) for t in ("A-D1T2", "A-D1T10", "A-D2T1")]
        b_positions = [titles.index(t) for t in ("B-1", "B-2")]
        self.assertEqual(a_positions, [a_positions[0], a_positions[0] + 1, a_positions[0] + 2])
        self.assertEqual(b_positions, [b_positions[0], b_positions[0] + 1])

    def test_blocklist_and_restriction_filters(self):
        blocklist = {
            "identifiers_lower": {"blocked_item"},
            "title_keywords_lower": ["commercial promo"],
            "file_patterns_lower": ["*sample*"],
        }
        restricted_data = {
            "metadata": {"access-restricted-item": "true"},
            "files": [{"name": "01.mp3", "length": "180"}],
        }
        samples_collection_data = {
            "metadata": {"collection": ["etree", "samples_only"]},
            "files": [{"name": "01.mp3", "length": "180"}],
        }
        mixed_data = {
            "metadata": {"creator": "Host"},
            "files": [
                {"name": "01_sample_clip.mp3", "length": "180", "title": "Clip"},
                {"name": "02_ad.mp3", "length": "180", "title": "Commercial Promo Spot"},
                {"name": "03_feature.mp3", "length": "180", "title": "Evening Broadcast"},
            ],
        }
        self.assertEqual(bc.extract_item_tracks("blocked_item", mixed_data, 60, 600, blocklist), [])
        self.assertEqual(bc.extract_item_tracks("ok_id", restricted_data, 60, 600, blocklist), [])
        self.assertEqual(bc.extract_item_tracks("ok_id", samples_collection_data, 60, 600, blocklist), [])

        kept = bc.extract_item_tracks("ok_id", mixed_data, 60, 600, blocklist)
        self.assertEqual([t["title"] for t in kept], ["Evening Broadcast"])


class TestManifestVerificationAndSync(unittest.TestCase):
    def test_production_manifest_passes_verify(self):
        verified = bc.verify_manifest()
        self.assertGreaterEqual(len(verified), 22)

    def test_verify_manifest_catches_tampered_url_or_duration(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            stations_path = tmp_dir / "stations.json"
            manifest_path = tmp_dir / "channels.json"

            stations_payload = [
                {
                    "id": "test_ch",
                    "code": "CH 01",
                    "name": "Test Station",
                    "category": "Test Band",
                    "short_category": "Test",
                    "tagline": "Short tagline.",
                    "description": "Full station promo description.",
                    "playback_mode": "shuffled",
                    "query": "collection:oldtimeradio",
                    "min_sec": 30,
                    "max_sec": 600,
                }
            ]
            valid_manifest = [
                {
                    "id": "test_ch",
                    "code": "CH 01",
                    "name": "Test Station",
                    "category": "Test Band",
                    "shortCategory": "Test",
                    "tagline": "Short tagline.",
                    "description": "Full station promo description.",
                    "playbackMode": "shuffled",
                    "totalDuration": 120.0,
                    "tracks": [
                        {
                            "title": "Episode 1",
                            "creator": "OTR",
                            "identifier": "otr_ep1",
                            "source": "https://archive.org/details/otr_ep1",
                            "url": "https://archive.org/download/otr_ep1/ep1.mp3",
                            "duration": 120.0,
                        }
                    ],
                }
            ]
            bc.write_json_atomic(stations_path, stations_payload)
            bc.write_json_atomic(manifest_path, valid_manifest)
            self.assertEqual(len(bc.verify_manifest(manifest_path, stations_path)), 1)

            bad_url_manifest = json.loads(json.dumps(valid_manifest))
            bad_url_manifest[0]["tracks"][0]["url"] = "https://evil.invalid/download/otr_ep1/ep1.mp3"
            bc.write_json_atomic(manifest_path, bad_url_manifest)
            with self.assertRaises(ValueError):
                bc.verify_manifest(manifest_path, stations_path)

            bad_dur_manifest = json.loads(json.dumps(valid_manifest))
            bad_dur_manifest[0]["totalDuration"] = 999.0
            bc.write_json_atomic(manifest_path, bad_dur_manifest)
            with self.assertRaises(ValueError):
                bc.verify_manifest(manifest_path, stations_path)

    def test_wall_clock_modulo_sync_wraps_deterministically(self):
        tracks = [
            {"title": "T1", "duration": 100.0},
            {"title": "T2", "duration": 250.0},
            {"title": "T3", "duration": 150.0},
        ]
        total = 500.0
        idx, track, offset = compute_sync_state(tracks, total, now_ms=625_000)
        self.assertEqual(idx, 1)
        self.assertEqual(track["title"], "T2")
        self.assertAlmostEqual(offset, 25.0)

    def test_build_manifest_refuses_to_overwrite_on_partial_station_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            stations_path = tmp_dir / "stations.json"
            blocklist_path = tmp_dir / "blocklist.json"
            manifest_path = tmp_dir / "channels.json"
            cache_dir = tmp_dir / "cache"

            bc.write_json_atomic(
                blocklist_path,
                {"identifiers": [], "title_keywords": [], "file_patterns": []},
            )
            bc.write_json_atomic(
                stations_path,
                [
                    {
                        "id": "good_station",
                        "code": "CH 01",
                        "name": "Good Station",
                        "category": "Band",
                        "short_category": "Band",
                        "tagline": "Tagline",
                        "description": "Description",
                        "playback_mode": "shuffled",
                        "identifiers": ["good_item"],
                        "min_sec": 30,
                        "max_sec": 600,
                    },
                    {
                        "id": "failed_station",
                        "code": "CH 02",
                        "name": "Failed Station",
                        "category": "Band",
                        "short_category": "Band",
                        "tagline": "Tagline",
                        "description": "Description",
                        "playback_mode": "shuffled",
                        "identifiers": ["empty_item"],
                        "min_sec": 30,
                        "max_sec": 600,
                    },
                ],
            )
            sentinel = [{"sentinel": "keep_existing_manifest"}]
            bc.write_json_atomic(manifest_path, sentinel)

            def fake_fetch_meta(identifier, _cache_dir=None):
                if identifier == "good_item":
                    return (
                        {
                            "metadata": {"creator": "Artist"},
                            "files": [{"name": "01.mp3", "length": "120"}],
                        },
                        True,
                    )
                return ({"metadata": {}, "files": []}, True)

            with mock.patch.object(bc, "fetch_item_metadata", side_effect=fake_fetch_meta):
                with self.assertRaises(ValueError):
                    bc.build_manifest(
                        stations_path=stations_path,
                        blocklist_path=blocklist_path,
                        output_path=manifest_path,
                        cache_dir=cache_dir,
                    )

            with open(manifest_path, encoding="utf-8") as fh:
                self.assertEqual(json.load(fh), sentinel)

    def test_build_manifest_preserves_last_known_good_station_on_partial_failure(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            stations_path = tmp_dir / "stations.json"
            blocklist_path = tmp_dir / "blocklist.json"
            manifest_path = tmp_dir / "channels.json"
            cache_dir = tmp_dir / "cache"

            bc.write_json_atomic(
                blocklist_path,
                {"identifiers": ["blocked_old_item"], "title_keywords": [], "file_patterns": []},
            )
            bc.write_json_atomic(
                stations_path,
                [
                    {
                        "id": "good_station",
                        "code": "CH 01",
                        "name": "Good Station",
                        "category": "New Band A",
                        "short_category": "Band A",
                        "tagline": "Tagline",
                        "description": "Description",
                        "playback_mode": "shuffled",
                        "identifiers": ["good_item"],
                        "min_sec": 30,
                        "max_sec": 600,
                    },
                    {
                        "id": "flaky_station",
                        "code": "CH 02",
                        "name": "Flaky Station",
                        "category": "Reorganized Band B",
                        "short_category": "Band B",
                        "tagline": "Updated Tagline",
                        "description": "Updated Description",
                        "playback_mode": "shuffled",
                        "identifiers": ["timed_out_item"],
                        "min_sec": 30,
                        "max_sec": 600,
                    },
                ],
            )
            previous_manifest = [
                {
                    "id": "flaky_station",
                    "code": "CH 99",
                    "name": "Old Flaky Name",
                    "category": "Old Band",
                    "shortCategory": "Old",
                    "tagline": "Old Tagline",
                    "description": "Old Description",
                    "playbackMode": "shuffled",
                    "totalDuration": 300.0,
                    "tracks": [
                        {
                            "title": "Preserved Track",
                            "creator": "Archival Artist",
                            "identifier": "prev_item_ok",
                            "source": "https://archive.org/details/prev_item_ok",
                            "url": "https://archive.org/download/prev_item_ok/track1.mp3",
                            "duration": 180.0,
                        },
                        {
                            "title": "Newly Blocked Track",
                            "creator": "Blocked Artist",
                            "identifier": "blocked_old_item",
                            "source": "https://archive.org/details/blocked_old_item",
                            "url": "https://archive.org/download/blocked_old_item/bad.mp3",
                            "duration": 120.0,
                        },
                    ],
                }
            ]
            bc.write_json_atomic(manifest_path, previous_manifest)

            def fake_fetch_meta(identifier, _cache_dir=None):
                if identifier == "good_item":
                    return (
                        {
                            "metadata": {"creator": "Artist"},
                            "files": [{"name": "01.mp3", "length": "120"}],
                        },
                        True,
                    )
                raise TimeoutError("Archive.org timed out")

            with mock.patch.object(bc, "fetch_item_metadata", side_effect=fake_fetch_meta):
                bc.build_manifest(
                    stations_path=stations_path,
                    blocklist_path=blocklist_path,
                    output_path=manifest_path,
                    cache_dir=cache_dir,
                )

            with open(manifest_path, encoding="utf-8") as fh:
                rebuilt = json.load(fh)

            self.assertEqual(len(rebuilt), 2)
            flaky = rebuilt[1]
            self.assertEqual(flaky["id"], "flaky_station")
            self.assertEqual(flaky["code"], "CH 02")
            self.assertEqual(flaky["category"], "Reorganized Band B")
            self.assertEqual(flaky["totalDuration"], 180.0)
            self.assertEqual([t["title"] for t in flaky["tracks"]], ["Preserved Track"])

    def test_fallback_url_security_and_url_health_checker(self):
        self.assertTrue(
            bc.is_allowed_fallback_url("https://archival-waves.github.io/archival-dial/channels.json")
        )
        for bad_url in (
            "http://archival-waves.github.io/archival-dial/channels.json",
            "https://localhost/channels.json",
            "https://127.0.0.1/channels.json",
            "https://169.254.169.254/latest/meta-data/",
            "https://10.0.0.5/channels.json",
            "https://192.168.1.10/channels.json",
            "https://[::1]/channels.json",
            "https://metadata.internal/channels.json",
            "https://user:pass@archival-waves.github.io/channels.json",
        ):
            with self.subTest(bad_url=bad_url):
                self.assertFalse(bc.is_allowed_fallback_url(bad_url))

        handler = bc.FallbackHttpsRedirectHandler()
        req = urllib.request.Request("https://archival-waves.github.io/archival-dial/channels.json")
        with self.assertRaises(urllib.error.URLError):
            handler.redirect_request(
                req,
                fp=None,
                code=302,
                msg="Found",
                headers={},
                newurl="https://169.254.169.254/latest/meta-data/",
            )

        sample_data = [
            {
                "id": "ch1",
                "code": "CH 01",
                "tracks": [
                    {
                        "title": "Healthy Track",
                        "url": "https://archive.org/download/item1/ok.mp3",
                    }
                ],
            },
            {
                "id": "ch2",
                "code": "CH 02",
                "tracks": [
                    {
                        "title": "Dead Node Track",
                        "url": "https://archive.org/download/item2/dead.mp3",
                    }
                ],
            },
        ]

        def fake_health(url):
            if "dead.mp3" in url:
                return False, "HTTP 503"
            return True, "HTTP 200"

        with mock.patch.object(bc, "check_track_url_health", side_effect=fake_health):
            failures = bc.check_manifest_urls(sample_data, sample_per_station=1)

        self.assertEqual(len(failures), 1)
        self.assertIn("Dead Node Track", failures[0])

    def test_multi_query_resolution_balances_quotas_and_deduplicates(self):
        station = {
            "id": "multi_q",
            "identifiers": ["pinned_1"],
            "query": "",
            "queries": [
                {"query": "collection:first", "max_items": 2},
                {"query": "collection:flaky", "max_items": 2},
                {"query": "collection:second", "max_items": 2},
            ],
            "max_items": 10,
            "rotation": {"pool_multiplier": 1},
        }

        def fake_search(q, rows=20):
            if "first" in q:
                return ["pinned_1", "a1", "a2", "a3"]
            if "flaky" in q:
                raise TimeoutError("temporary search timeout")
            return ["a2", "b1", "b2", "b3"]

        with mock.patch.object(bc, "search_archive", side_effect=fake_search):
            resolved = bc.resolve_station_identifiers(station, EMPTY_BLOCKLIST, week_key="2026-W52")

        self.assertEqual(resolved, ["pinned_1", "a1", "a2", "b1", "b2"])

    def test_iso_week_rotation_zero_overlap_and_pinned_cooldown(self):
        search_pool = [f"item_{i:02d}" for i in range(1, 37)]
        pinned_crate = [f"hof_{i:02d}" for i in range(1, 21)]
        station = {
            "id": "rotating_station",
            "identifiers": pinned_crate,
            "query": "collection:oldtimeradio",
            "queries": [],
            "max_items": 12,
            "rotation": {
                "pool_multiplier": 3,
                "pinned_sample_ratio": 0.15,
                "pinned_min": 1,
            },
        }

        requested_rows = []

        def fake_search(_q, rows=20):
            requested_rows.append(rows)
            return search_pool[:rows]

        with mock.patch.object(bc, "search_archive", side_effect=fake_search):
            w50 = bc.resolve_station_identifiers(station, EMPTY_BLOCKLIST, week_key="2026-W50")
            w50_repeat = bc.resolve_station_identifiers(station, EMPTY_BLOCKLIST, week_key="2026-W50")
            w51 = bc.resolve_station_identifiers(station, EMPTY_BLOCKLIST, week_key="2026-W51")
            w52 = bc.resolve_station_identifiers(station, EMPTY_BLOCKLIST, week_key="2026-W52")

        self.assertEqual(w50, w50_repeat, "same ISO week must be deterministic")
        self.assertEqual(requested_rows[0], 36, "fetches 3x pool_multiplier rows")

        # 15% of 20 pinned items = 3 pinned + 12 search items = 15 total per week
        for wk in (w50, w51, w52):
            pinned_in_wk = [x for x in wk if x.startswith("hof_")]
            search_in_wk = [x for x in wk if x.startswith("item_")]
            self.assertEqual(len(pinned_in_wk), 3)
            self.assertEqual(len(search_in_wk), 12)

        # Consecutive 3 weeks have zero overlap across search items AND pinned Hall of Fame items
        self.assertTrue(set(w50).isdisjoint(set(w51)))
        self.assertTrue(set(w51).isdisjoint(set(w52)))
        self.assertTrue(set(w50).isdisjoint(set(w52)))

        # Invalid ISO week strings are rejected
        with self.assertRaises(ValueError):
            bc.parse_iso_week_index("2026-52")
        with self.assertRaises(ValueError):
            bc.parse_iso_week_index("2026-W99")

    def test_assemble_station_tracks_rotates_episodes_by_iso_week(self):
        series_item = {
            "metadata": {"creator": "OTR"},
            "files": [
                {"name": f"ep_{i:02d}.mp3", "format": "VBR MP3", "length": "1200", "title": f"Episode {i:02d}"}
                for i in range(1, 25)
            ],
        }
        station = {
            "id": "noir_mystery",
            "playback_mode": "shuffled",
            "min_sec": 600.0,
            "max_sec": 3600.0,
            "max_tracks_per_item": 3,
        }
        w50_titles = [
            t["title"]
            for t in bc.assemble_station_tracks(
                station, ["series_1"], {"series_1": series_item}, EMPTY_BLOCKLIST, week_key="2026-W50"
            )
        ]
        w51_titles = [
            t["title"]
            for t in bc.assemble_station_tracks(
                station, ["series_1"], {"series_1": series_item}, EMPTY_BLOCKLIST, week_key="2026-W51"
            )
        ]
        self.assertEqual(len(w50_titles), 3)
        self.assertEqual(len(w51_titles), 3)
        self.assertNotEqual(w50_titles, w51_titles)

    def test_verify_manifest_enforces_blocklist(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            stations_path = tmp_dir / "stations.json"
            blocklist_path = tmp_dir / "blocklist.json"
            manifest_path = tmp_dir / "channels.json"

            bc.write_json_atomic(
                stations_path,
                [
                    {
                        "id": "demo",
                        "code": "CH 01",
                        "name": "Demo Station",
                        "category": "Band",
                        "short_category": "Band",
                        "tagline": "Tag",
                        "description": "Desc",
                        "playback_mode": "shuffled",
                        "identifiers": ["blocked_id"],
                        "min_sec": 60,
                        "max_sec": 600,
                    }
                ],
            )
            bc.write_json_atomic(
                blocklist_path,
                {"identifiers": ["blocked_id"], "title_keywords": [], "file_patterns": []},
            )
            bc.write_json_atomic(
                manifest_path,
                [
                    {
                        "id": "demo",
                        "code": "CH 01",
                        "name": "Demo Station",
                        "category": "Band",
                        "shortCategory": "Band",
                        "tagline": "Tag",
                        "description": "Desc",
                        "playbackMode": "shuffled",
                        "totalDuration": 120.0,
                        "tracks": [
                            {
                                "title": "Track",
                                "creator": "Artist",
                                "identifier": "blocked_id",
                                "source": "https://archive.org/details/blocked_id",
                                "url": "https://archive.org/download/blocked_id/t.mp3",
                                "duration": 120.0,
                            }
                        ],
                    }
                ],
            )

            with self.assertRaises(ValueError):
                bc.verify_manifest(
                    manifest_path=manifest_path,
                    stations_path=stations_path,
                    blocklist_path=blocklist_path,
                )

    def test_load_and_validate_stations_rejects_booleans_for_numeric_fields(self):
        base_station = {
            "id": "demo",
            "code": "CH 01",
            "name": "Demo Station",
            "category": "Band",
            "short_category": "Band",
            "tagline": "Tag",
            "description": "Desc",
            "playback_mode": "shuffled",
            "identifiers": ["item_1"],
            "min_sec": 60,
            "max_sec": 600,
            "max_items": 10,
            "max_tracks_per_item": 2,
        }
        for field in ("min_sec", "max_sec", "max_items", "max_tracks_per_item"):
            with self.subTest(field=field), tempfile.TemporaryDirectory() as tmp:
                stations_path = Path(tmp) / "stations.json"
                bad_station = dict(base_station)
                bad_station[field] = True
                bc.write_json_atomic(stations_path, [bad_station])
                with self.assertRaises(ValueError):
                    bc.load_and_validate_stations(stations_path)

    def test_fallback_url_dns_resolution_blocks_private_ips(self):
        private_addr = [(2, 1, 6, "", ("127.0.0.1", 443))]
        public_addr = [(2, 1, 6, "", ("185.199.108.153", 443))]

        with mock.patch.object(bc.socket, "getaddrinfo", return_value=private_addr):
            self.assertFalse(
                bc.is_allowed_fallback_url("https://rebind.example.com/channels.json", resolve_dns=True)
            )

        with mock.patch.object(bc.socket, "getaddrinfo", return_value=public_addr):
            self.assertTrue(
                bc.is_allowed_fallback_url("https://archival-waves.github.io/channels.json", resolve_dns=True)
            )

    def test_full_item_blocks_preserves_complete_concerts_and_respects_max_block_sec(self):
        concert_a = {
            "metadata": {"creator": "Band A"},
            "files": [
                {"name": f"d1t{i:02d}.mp3", "format": "VBR MP3", "length": "300", "title": f"Song A{i:02d}"}
                for i in range(1, 13)
            ],
        }
        concert_b = {
            "metadata": {"creator": "Band B"},
            "files": [
                {"name": f"d1t{i:02d}.mp3", "format": "VBR MP3", "length": "600", "title": f"Song B{i:02d}"}
                for i in range(1, 9)
            ],
        }
        station = {
            "id": "front_row_live",
            "playback_mode": "sequential",
            "min_sec": 60.0,
            "max_sec": 1800.0,
            "max_tracks_per_item": 4,
            "full_item_blocks": True,
            "max_block_sec": 3600.0,
        }
        tracks = bc.assemble_station_tracks(
            station,
            ["concert_a", "concert_b"],
            {"concert_a": concert_a, "concert_b": concert_b},
            EMPTY_BLOCKLIST,
            week_key="2026-W52",
        )
        # concert_a has 12 x 300s = 3600s (all 12 kept despite max_tracks_per_item=4)
        # concert_b has 8 x 600s = 4800s -> capped at 6 tracks (3600s) by max_block_sec
        a_tracks = [t["title"] for t in tracks if t["identifier"] == "concert_a"]
        b_tracks = [t["title"] for t in tracks if t["identifier"] == "concert_b"]
        self.assertEqual(a_tracks, [f"Song A{i:02d}" for i in range(1, 13)])
        self.assertEqual(b_tracks, [f"Song B{i:02d}" for i in range(1, 7)])

    def test_fit_sequential_blocks_never_splits_concert_and_fits_target(self):
        block_1 = [{"title": "A1", "duration": 2000.0}, {"title": "A2", "duration": 2000.0}]  # 4000s
        block_2 = [{"title": "B1", "duration": 3000.0}, {"title": "B2", "duration": 3000.0}]  # 6000s
        block_3 = [{"title": "C1", "duration": 1000.0}, {"title": "C2", "duration": 1500.0}]  # 2500s

        # Target 6400s: block_1 (4000s) + block_3 (2500s) = 6500s (delta 100s) beats block_1 + block_2 (10000s)
        fitted = bc.fit_sequential_blocks_to_target([block_1, block_2, block_3], 6400.0)
        self.assertEqual([t["title"] for t in fitted], ["A1", "A2", "C1", "C2"])

    def test_shuffled_target_duration_backfills_round_robin_and_trims_to_cycle(self):
        item_1 = {
            "metadata": {"creator": "Artist 1"},
            "files": [
                {"name": f"a_{i:02d}.mp3", "format": "VBR MP3", "length": "300", "title": f"A{i:02d}"}
                for i in range(1, 9)
            ],
        }
        item_2 = {
            "metadata": {"creator": "Artist 2"},
            "files": [
                {"name": f"b_{i:02d}.mp3", "format": "VBR MP3", "length": "300", "title": f"B{i:02d}"}
                for i in range(1, 9)
            ],
        }
        station = {
            "id": "shellac_test",
            "playback_mode": "shuffled",
            "min_sec": 60.0,
            "max_sec": 600.0,
            "max_tracks_per_item": 2,
            "max_backfill_tracks_per_item": 6,
            "target_duration_sec": 3000.0,  # 10 tracks of 300s (base pass only gives 4)
        }
        tracks = bc.assemble_station_tracks(
            station,
            ["item_1", "item_2"],
            {"item_1": item_1, "item_2": item_2},
            EMPTY_BLOCKLIST,
            week_key="2026-W52",
        )
        self.assertEqual(len(tracks), 10)
        self.assertEqual(sum(t["duration"] for t in tracks), 3000.0)
        # Round-robin backfill keeps item representation balanced (5 from each item)
        self.assertEqual(sum(1 for t in tracks if t["identifier"] == "item_1"), 5)
        self.assertEqual(sum(1 for t in tracks if t["identifier"] == "item_2"), 5)

        # Oversized station trims cleanly to target_duration_sec
        trim_station = dict(station, target_duration_sec=900.0)
        trimmed = bc.assemble_station_tracks(
            trim_station,
            ["item_1", "item_2"],
            {"item_1": item_1, "item_2": item_2},
            EMPTY_BLOCKLIST,
            week_key="2026-W52",
        )
        self.assertEqual(sum(t["duration"] for t in trimmed), 900.0)

    def test_load_and_validate_stations_validates_cycle_and_block_fields(self):
        base_station = {
            "id": "demo",
            "code": "CH 01",
            "name": "Demo Station",
            "category": "Band",
            "short_category": "Band",
            "tagline": "Tag",
            "description": "Desc",
            "playback_mode": "shuffled",
            "identifiers": ["item_1"],
            "min_sec": 60,
            "max_sec": 600,
            "max_items": 10,
            "max_tracks_per_item": 2,
        }
        bad_cases = [
            {"full_item_blocks": True},  # disallowed on shuffled
            {"full_item_blocks": "yes"},
            {"max_block_sec": True},
            {"max_block_sec": 30},  # < min_sec
            {"target_duration_sec": True},
            {"target_duration_sec": 30},  # < min_sec
            {"max_backfill_tracks_per_item": True},
            {"max_backfill_tracks_per_item": 1},  # < max_tracks_per_item
            {"max_items_per_creator": True},
            {"max_items_per_creator": 0},
        ]
        for patch in bad_cases:
            with self.subTest(patch=patch), tempfile.TemporaryDirectory() as tmp:
                stations_path = Path(tmp) / "stations.json"
                bad_station = dict(base_station, **patch)
                bc.write_json_atomic(stations_path, [bad_station])
                with self.assertRaises(ValueError):
                    bc.load_and_validate_stations(stations_path)

    def test_max_items_per_creator_enforces_diversity_and_soft_fallback(self):
        station = {
            "id": "front_row_live",
            "identifiers": [],
            "query": "",
            "queries": [
                {"query": "collection:etree AND slice1", "max_items": 3},
                {"query": "collection:etree AND slice2", "max_items": 2},
            ],
            "max_items": 10,
            "max_items_per_creator": 1,
            "rotation": {"pool_multiplier": 1},
        }

        def fake_search(q, rows=20, include_creators=False):
            self.assertTrue(include_creators)
            self.assertGreaterEqual(rows, 80)
            if "slice1" in q:
                return [
                    {"identifier": "gd1", "creator": "Grateful Dead"},
                    {"identifier": "gd2", "creator": "The Grateful Dead"},
                    {"identifier": "unk1", "creator": "Unknown"},
                    {"identifier": "moe1", "creator": "moe."},
                ]
            return [
                {"identifier": "gd3", "creator": "Grateful Dead"},  # already capped from slice1
                {"identifier": "lf1", "creator": "Little Feat"},
                {"identifier": "lf2", "creator": "Little Feat"},  # soft-fallback fills slot 2
            ]

        with mock.patch.object(bc, "search_archive", side_effect=fake_search):
            resolved = bc.resolve_station_identifiers(station, EMPTY_BLOCKLIST, week_key="2026-W52")

        # Slice 1 picks gd1, unk1 (generic uncapped), moe1 (skipping gd2 normalized match)
        # Slice 2 skips gd3 (cross-query cap), picks lf1, then soft-falls back to gd3 or lf2 to reach limit=2
        self.assertEqual(resolved[:3], ["gd1", "unk1", "moe1"])
        self.assertEqual(len(resolved), 5)
        self.assertIn("lf1", resolved[3:])

    def test_max_items_per_creator_counts_pinned_identifiers(self):
        station = {
            "id": "pinned_plus_search",
            "identifiers": ["pinned_gd"],
            "query": "collection:etree",
            "queries": [],
            "max_items": 2,
            "max_items_per_creator": 1,
            "rotation": {"pool_multiplier": 1},
        }

        def fake_fetch_meta(identifier, cache_dir=None):
            self.assertEqual(identifier, "pinned_gd")
            return ({"metadata": {"creator": "The Grateful Dead"}, "files": []}, True)

        def fake_search(_q, rows=20, include_creators=False):
            self.assertTrue(include_creators)
            return [
                {"identifier": "gd_dup", "creator": "Grateful Dead"},
                {"identifier": "phish1", "creator": "Phish"},
                {"identifier": "moe1", "creator": "moe."},
            ]

        with (
            mock.patch.object(bc, "fetch_item_metadata", side_effect=fake_fetch_meta) as mocked_meta,
            mock.patch.object(bc, "search_archive", side_effect=fake_search),
        ):
            resolved = bc.resolve_station_identifiers(station, EMPTY_BLOCKLIST, week_key="2026-W52")

        mocked_meta.assert_called_once()
        # pinned_gd already used Grateful Dead's quota (1), so search skips gd_dup and selects phish1 + moe1
        self.assertEqual(resolved, ["pinned_gd", "phish1", "moe1"])

    def test_structured_query_exclusions_validation_and_expansion(self):
        expanded = bc.apply_query_exclusions(
            "collection:netlabels AND subject:\"ambient\"",
            exclude_subjects=["techno", "dub"],
            exclude_collections=["tornfleshrecords"],
            exclude_titles=["Christmas"],
        )
        self.assertIn('-subject:"techno"', expanded)
        self.assertIn('-subject:"dub"', expanded)
        self.assertIn("-collection:tornfleshrecords", expanded)
        self.assertIn('-title:"Christmas"', expanded)

        captured = []

        def fake_search(q, rows=20, include_creators=False):
            captured.append(q)
            return ["item_a"]

        station = {
            "id": "ambient_test",
            "identifiers": [],
            "query": "collection:netlabels",
            "queries": [],
            "exclude_subjects": ["techno"],
            "exclude_collections": ["dustedwax"],
            "exclude_titles": ["remix"],
            "max_items": 1,
            "rotation": {"pool_multiplier": 1},
        }
        with mock.patch.object(bc, "search_archive", side_effect=fake_search):
            resolved = bc.resolve_station_identifiers(station, EMPTY_BLOCKLIST, week_key="2026-W52")
        self.assertEqual(resolved, ["item_a"])
        self.assertIn('-subject:"techno"', captured[0])
        self.assertIn("-collection:dustedwax", captured[0])
        self.assertIn('-title:"remix"', captured[0])

        base_station = {
            "id": "demo",
            "code": "CH 01",
            "name": "Demo Station",
            "category": "Band",
            "short_category": "Band",
            "tagline": "Tag",
            "description": "Desc",
            "playback_mode": "shuffled",
            "identifiers": ["item_1"],
            "min_sec": 60,
            "max_sec": 600,
            "max_items": 10,
            "max_tracks_per_item": 2,
        }
        for bad_patch in (
            {"exclude_subjects": "techno"},
            {"exclude_subjects": ['bad"quote']},
            {"exclude_subjects": ["bad\\slash"]},
            {"exclude_titles": ["bad\ncontrol"]},
            {"exclude_collections": [""]},
            {"exclude_collections": ["bad slug OR *:*"]},
            {"exclude_titles": [123]},
        ):
            with self.subTest(patch=bad_patch), tempfile.TemporaryDirectory() as tmp:
                stations_path = Path(tmp) / "stations.json"
                bc.write_json_atomic(stations_path, [dict(base_station, **bad_patch)])
                with self.assertRaises(ValueError):
                    bc.load_and_validate_stations(stations_path)

    def test_rejects_non_finite_numbers_and_sets_manifest_mode(self):
        for bad_val in (float("nan"), float("inf"), float("-inf")):
            with self.subTest(val=bad_val):
                with self.assertRaises(ValueError):
                    bc._validate_number_field(bad_val, "min_sec", "demo", exclusive_min=0.0)
                with self.assertRaises(ValueError):
                    bc._validate_track_entry(
                        {
                            "title": "Track",
                            "creator": "Artist",
                            "identifier": "item_1",
                            "source": "https://archive.org/details/item_1",
                            "url": "https://archive.org/download/item_1/t.mp3",
                            "duration": bad_val,
                        }
                    )
                self.assertFalse(
                    bc.is_valid_cached_item({"cached_at": bad_val, "metadata": {}, "files": []})
                )

        with tempfile.TemporaryDirectory() as tmp:
            out_path = Path(tmp) / "channels.json"
            bc.write_json_atomic(out_path, [{"ok": True}], mode=0o644)
            self.assertEqual(out_path.stat().st_mode & 0o777, 0o644)

    def test_blocked_url_error_is_not_retried_in_fetch_json(self):
        with mock.patch.object(
            bc._ARCHIVE_OPENER,
            "open",
            side_effect=bc.BlockedUrlError("Blocked redirect to untrusted URL"),
        ) as mocked_open:
            with self.assertRaises(bc.BlockedUrlError):
                bc.fetch_json("https://archive.org/metadata/demo")
        mocked_open.assert_called_once()

    def test_rejects_simultaneous_query_and_queries_and_preserves_utf8(self):
        base_station = {
            "id": "demo",
            "code": "CH 01",
            "name": "Trópico Demo",
            "category": "World Band",
            "short_category": "World",
            "tagline": "Tag",
            "description": "Desc",
            "playback_mode": "shuffled",
            "query": "collection:78rpm",
            "queries": [{"query": "collection:georgeblood", "max_items": 5}],
            "identifiers": [],
            "min_sec": 60,
            "max_sec": 600,
            "max_items": 10,
            "max_tracks_per_item": 2,
        }
        with tempfile.TemporaryDirectory() as tmp:
            stations_path = Path(tmp) / "stations.json"
            bc.write_json_atomic(stations_path, [base_station])
            raw_text = stations_path.read_text(encoding="utf-8")
            self.assertIn("Trópico Demo", raw_text)
            with self.assertRaises(ValueError):
                bc.load_and_validate_stations(stations_path)

    def test_slim_item_payload_retains_normalized_subjects_date_language_and_description(self):
        raw = {
            "metadata": {
                "creator": "Artist",
                "title": "Album",
                "collection": ["vaporwave", "audio_music"],
                "subject": ["vaporwave; mallsoft", "Mallsoft", "signalwave", "  "],
                "date": "2018-05-01",
                "language": "eng",
                "description": "x" * 1000,
            },
            "files": [{"name": "01.mp3", "length": "120"}],
        }
        slim = bc._slim_item_payload(raw)
        meta = slim["metadata"]
        self.assertEqual(meta["subject"], ["vaporwave", "mallsoft", "signalwave"])
        self.assertEqual(meta["date"], "2018-05-01")
        self.assertEqual(meta["language"], "eng")
        self.assertEqual(len(meta["description"]), bc.MAX_CACHED_DESCRIPTION_CHARS)

    def test_station_item_filters_validation_pre_slice_and_track_level_exclusions(self):
        base_station = {
            "id": "vapor_test",
            "code": "CH 01",
            "name": "Vapor Test",
            "category": "Band",
            "short_category": "Band",
            "tagline": "Tag",
            "description": "Desc",
            "playback_mode": "shuffled",
            "identifiers": [],
            "query": "collection:vaporwave",
            "min_sec": 60,
            "max_sec": 600,
            "max_items": 2,
            "max_tracks_per_item": 2,
        }
        for bad_patch in (
            {"max_subject_count": True},
            {"max_subject_count": 0},
            {"exclude_identifiers": "bad_str"},
            {"exclude_identifiers": ['bad"id']},
            {"exclude_creators": ["bad\\creator"]},
        ):
            with self.subTest(patch=bad_patch), tempfile.TemporaryDirectory() as tmp:
                stations_path = Path(tmp) / "stations.json"
                bc.write_json_atomic(stations_path, [dict(base_station, **bad_patch)])
                with self.assertRaises(ValueError):
                    bc.load_and_validate_stations(stations_path)

        station = {
            "id": "vapor_test",
            "identifiers": [],
            "query": "collection:vaporwave",
            "queries": [],
            "max_items": 2,
            "max_tracks_per_item": 3,
            "min_sec": 60.0,
            "max_sec": 600.0,
            "playback_mode": "shuffled",
            "max_subject_count": 3,
            "exclude_identifiers": ["bad_prefix_*", "exact_bad"],
            "exclude_creators": ["Music Minus One"],
            "exclude_subjects": ["noise"],
            "exclude_titles": ["stems", "sample pack"],
            "rotation": {"pool_multiplier": 1},
        }

        def fake_search(_q, rows=20, include_creators=False):
            self.assertTrue(include_creators)
            return [
                {"identifier": "tag_spam", "creator": "A", "subject": ["a", "b", "c", "d"]},
                {"identifier": "bad_prefix_123", "creator": "B", "subject": ["vaporwave"]},
                {"identifier": "banned_creator", "creator": "Music Minus One Band", "subject": ["vaporwave"]},
                {"identifier": "clean_1", "creator": "Good Artist 1", "subject": ["vaporwave", "mallsoft"]},
                {"identifier": "clean_2", "creator": "Good Artist 2", "subject": ["synthwave"]},
            ]

        with mock.patch.object(bc, "search_archive", side_effect=fake_search):
            resolved = bc.resolve_station_identifiers(station, EMPTY_BLOCKLIST, week_key="2026-W52")
        self.assertEqual(resolved, ["clean_1", "clean_2"])

        metadata_by_id = {
            "clean_1": {
                "metadata": {"creator": "Good Artist 1", "subject": ["vaporwave", "mallsoft"]},
                "files": [
                    {"name": "01_sunset_mall.mp3", "length": "180", "title": "Sunset Mall"},
                    {"name": "02_drum_stems.mp3", "length": "180", "title": "Bonus Stems"},
                    {"name": "03_sample_pack_loop.mp3", "length": "180", "title": "Synth Sample Pack"},
                ],
            },
            "clean_2": {
                "metadata": {"creator": "Good Artist 2", "subject": ["a", "b", "c", "d"]},
                "files": [{"name": "01_ok.mp3", "length": "180", "title": "Too Many Tags Post-Fetch"}],
            },
        }
        stats = {}
        tracks = bc.assemble_station_tracks(
            station,
            ["clean_1", "clean_2"],
            metadata_by_id,
            EMPTY_BLOCKLIST,
            week_key="2026-W52",
            stats=stats,
        )
        self.assertEqual([t["title"] for t in tracks], ["Sunset Mall"])
        self.assertEqual(stats["filtered_items"], {"max_subject_count": 1})

        # Word-boundary subject matching avoids false positives like "dub" in "dublin" or "rap" in "therapy"
        word_boundary_station = {"exclude_subjects": ["dub", "rap"]}
        self.assertEqual(
            bc.matches_station_item_filters("ok1", {"subject": ["Dublin Folk", "Sound Therapy"]}, word_boundary_station),
            (True, None),
        )
        self.assertEqual(
            bc.matches_station_item_filters("no1", {"subject": ["Deep Dub Techno"]}, word_boundary_station),
            (False, "exclude_subjects"),
        )

    def test_format_curation_report_flags_short_dupes_and_tag_spam(self):
        stations = [
            {"id": "ch_a", "code": "CH 01", "target_duration_sec": 36000.0},
            {"id": "ch_b", "code": "CH 02", "target_duration_sec": 3600.0},
        ]
        channels = [
            {
                "id": "ch_a",
                "code": "CH 01",
                "totalDuration": 3600.0,
                "tracks": [{"identifier": "shared_item", "duration": 3600.0}],
            },
            {
                "id": "ch_b",
                "code": "CH 02",
                "totalDuration": 3600.0,
                "tracks": [
                    {"identifier": "shared_item", "duration": 1800.0},
                    {"identifier": "spam_item", "duration": 1800.0},
                ],
            },
        ]
        meta = {
            "shared_item": {"metadata": {"subject": ["jazz"]}},
            "spam_item": {"metadata": {"subject": [f"tag{i}" for i in range(15)]}},
        }
        report = bc.format_curation_report(
            channels,
            stations,
            metadata_by_id=meta,
            station_stats={
                "ch_a": {
                    "zero_track_items": 3,
                    "refilled_items": 2,
                    "filtered_items": {"max_subject_count": 2},
                }
            },
        )
        self.assertIn("SHORT", report)
        self.assertIn("0-track=3", report)
        self.assertIn("refilled=2", report)
        self.assertIn("filtered(max_subject_count:2)", report)
        self.assertIn("shared_item: CH 01, CH 02", report)
        self.assertIn("CH 02 spam_item: 15 subjects", report)

    def test_build_manifest_refills_zero_track_items_from_reserve_pool(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            stations_path = tmp_dir / "stations.json"
            blocklist_path = tmp_dir / "blocklist.json"
            manifest_path = tmp_dir / "channels.json"
            cache_dir = tmp_dir / "cache"

            bc.write_json_atomic(
                blocklist_path,
                {"identifiers": [], "title_keywords": [], "file_patterns": []},
            )
            bc.write_json_atomic(
                stations_path,
                [
                    {
                        "id": "refill_station",
                        "code": "CH 01",
                        "name": "Refill Station",
                        "category": "Band",
                        "short_category": "Band",
                        "tagline": "Tagline",
                        "description": "Description",
                        "playback_mode": "shuffled",
                        "query": "collection:test",
                        "identifiers": [],
                        "max_items": 2,
                        "max_tracks_per_item": 1,
                        "rotation": {"pool_multiplier": 1},
                        "min_sec": 60,
                        "max_sec": 600,
                    }
                ],
            )

            def fake_search(_q, rows=20, include_creators=False):
                return ["dead_item_1", "good_item_1", "good_reserve_1", "good_reserve_2"]

            def fake_fetch_meta(identifier, _cache_dir=None):
                if identifier == "dead_item_1":
                    return ({"metadata": {"creator": "Empty"}, "files": []}, True)
                return (
                    {
                        "metadata": {"creator": f"Artist {identifier}"},
                        "files": [{"name": f"{identifier}.mp3", "length": "180", "title": identifier}],
                    },
                    True,
                )

            with (
                mock.patch.object(bc, "search_archive", side_effect=fake_search),
                mock.patch.object(bc, "fetch_item_metadata", side_effect=fake_fetch_meta),
            ):
                bc.build_manifest(
                    stations_path=stations_path,
                    blocklist_path=blocklist_path,
                    output_path=manifest_path,
                    cache_dir=cache_dir,
                    week_key="2026-W53",
                )

            with open(manifest_path, encoding="utf-8") as fh:
                manifest = json.load(fh)
            identifiers = {t["identifier"] for t in manifest[0]["tracks"]}
            self.assertEqual(len(identifiers), 2)
            self.assertIn("good_item_1", identifiers)
            self.assertNotIn("dead_item_1", identifiers)
            self.assertTrue("good_reserve_1" in identifiers or "good_reserve_2" in identifiers)

    def test_cross_station_dedup_per_slice_report_and_summary_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            tmp_dir = Path(tmp)
            stations_path = tmp_dir / "stations.json"
            blocklist_path = tmp_dir / "blocklist.json"
            manifest_path = tmp_dir / "channels.json"
            summary_path = tmp_dir / "step_summary.md"
            cache_dir = tmp_dir / "cache"

            bc.write_json_atomic(
                blocklist_path,
                {"identifiers": [], "title_keywords": [], "file_patterns": []},
            )
            bc.write_json_atomic(
                stations_path,
                [
                    {
                        "id": "station_one",
                        "code": "CH 01",
                        "name": "Station One",
                        "category": "Band",
                        "short_category": "Band",
                        "tagline": "Tag",
                        "description": "Desc",
                        "playback_mode": "shuffled",
                        "queries": [
                            {"query": "slice_a", "max_items": 1},
                            {"query": "slice_b", "max_items": 1},
                        ],
                        "identifiers": [],
                        "max_tracks_per_item": 1,
                        "rotation": {"pool_multiplier": 1},
                        "min_sec": 60,
                        "max_sec": 600,
                    },
                    {
                        "id": "station_two",
                        "code": "CH 02",
                        "name": "Station Two",
                        "category": "Band",
                        "short_category": "Band",
                        "tagline": "Tag",
                        "description": "Desc",
                        "playback_mode": "shuffled",
                        "query": "slice_c",
                        "identifiers": [],
                        "max_items": 1,
                        "max_tracks_per_item": 1,
                        "rotation": {"pool_multiplier": 1},
                        "min_sec": 60,
                        "max_sec": 600,
                    },
                ],
            )

            def fake_search(q, rows=20, include_creators=False):
                if "slice_a" in q:
                    return ["shared_item"]
                if "slice_b" in q:
                    return ["unique_b"]
                return ["shared_item", "unique_c"]

            def fake_fetch_meta(identifier, _cache_dir=None):
                return (
                    {
                        "metadata": {"creator": f"Artist {identifier}", "subject": ["jazz"]},
                        "files": [{"name": f"{identifier}.mp3", "length": "360", "title": identifier}],
                    },
                    True,
                )

            with (
                mock.patch.object(bc, "search_archive", side_effect=fake_search),
                mock.patch.object(bc, "fetch_item_metadata", side_effect=fake_fetch_meta),
            ):
                bc.build_manifest(
                    stations_path=stations_path,
                    blocklist_path=blocklist_path,
                    output_path=manifest_path,
                    cache_dir=cache_dir,
                    week_key="2026-W53",
                    summary_file=summary_path,
                )

            with open(manifest_path, encoding="utf-8") as fh:
                manifest = json.load(fh)
            ch1_ids = {t["identifier"] for t in manifest[0]["tracks"]}
            ch2_ids = {t["identifier"] for t in manifest[1]["tracks"]}
            self.assertEqual(ch1_ids, {"shared_item", "unique_b"})
            # station_two loses shared_item to station_one and refills unique_c from reserves
            self.assertEqual(ch2_ids, {"unique_c"})

            summary_text = summary_path.read_text(encoding="utf-8")
            self.assertIn("### Archival Dial Curation Report", summary_text)
            self.assertIn("slices: q0=0.1h(1), q1=0.1h(1)", summary_text)
            self.assertIn("deduped=1", summary_text)
            self.assertIn("0 cross-station duplicate items", summary_text)


if __name__ == "__main__":
    unittest.main()
