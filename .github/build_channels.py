import argparse
from collections import Counter, deque
from concurrent.futures import ThreadPoolExecutor, as_completed
from datetime import datetime, timezone
import fnmatch
import hashlib
import ipaddress
import json
import math
import os
from pathlib import Path, PurePosixPath
import random
import re
import socket
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

REPO_ROOT = Path(__file__).resolve().parent.parent
STATIONS_PATH = REPO_ROOT / "stations.json"
BLOCKLIST_PATH = REPO_ROOT / "blocklist.json"
OUTPUT_PATH = REPO_ROOT / "public" / "channels.json"
CACHE_DIR = Path(
    os.environ.get(
        "ARCHIVE_DIAL_CACHE_DIR",
        str(REPO_ROOT / ".cache" / "archive_metadata"),
    )
)

USER_AGENT = "ArchivalDial/1.0 (+https://archival-waves.github.io/archival-dial/)"
REQUEST_TIMEOUT_SEC = 25
MAX_RESPONSE_BYTES = 10 * 1024 * 1024  # 10 MB safety cap per API response
MAX_WORKERS = 4
MIN_REQUEST_INTERVAL_SEC = 0.12
MAX_HTTP_RETRIES = 3
CACHE_TTL_SEC = 7 * 24 * 3600  # 7 days
DEFAULT_ROTATION_POOL_MULTIPLIER = 3
MAX_SEARCH_POOL_ROWS = 300
DEFAULT_PINNED_SAMPLE_RATIO = 0.15
DEFAULT_PINNED_MIN = 1
DEFAULT_BACKFILL_TRACKS_PER_ITEM = 10
ISO_WEEK_RE = re.compile(r"^(\d{4})-W(\d{2})$")

DERIVATIVE_SUFFIX_RE = re.compile(r"_(?:vbr|\d+kb(?:ps)?)$", re.IGNORECASE)
LEADING_TRACK_NUM_RE = re.compile(r"^\s*\d{1,3}\s*[-._)\]]+\s*(?=[A-Za-z])")
STATION_ID_RE = re.compile(r"^[a-z0-9_]+$")
STATION_CODE_RE = re.compile(r"^CH \d{2,}$")
COLLECTION_SLUG_RE = re.compile(r"^[A-Za-z0-9_.-]+$")
DISC_IN_NAME_RE = re.compile(r"(?:^|[._\-\s])(?:disc|cd|d)\s*(\d{1,2})(?=[t._\-\s]|\d)", re.IGNORECASE)
TRACK_IN_NAME_RE = re.compile(r"(?:d\d{1,2}t|track\s*|^)(\d{1,3})(?=[._\-\s)]|$)", re.IGNORECASE)
RETRYABLE_HTTP_CODES = {408, 429, 500, 502, 503, 504}
NETWORK_FETCH_ERRORS = (OSError, urllib.error.URLError, ValueError, TimeoutError, RuntimeError)
VALID_PLAYBACK_MODES = {"sequential", "shuffled"}
GENERIC_CREATOR_KEYS = {
    "",
    "unknown",
    "unknown artist",
    "various",
    "various artists",
    "anonymous",
    "none",
    "n a",
}
CREATOR_NON_ALNUM_RE = re.compile(r"[^a-z0-9]+")
CACHED_FILE_KEYS = (
    "name",
    "original",
    "format",
    "source",
    "length",
    "title",
    "creator",
    "artist",
    "track",
    "disc",
    "private",
)

MAX_CACHED_DESCRIPTION_CHARS = 600
TAG_SPAM_WARN_THRESHOLD = 12
SHORT_CYCLE_WARN_RATIO = 0.70
MAX_REFILL_ROUNDS = 2
MAX_RESERVE_PER_SLICE = 16

_rate_lock = threading.Lock()
_last_request_ts = 0.0


def get_iso_week_key(dt=None):
    """Returns canonical UTC ISO year-week string (e.g. '2026-W52')."""
    if dt is None:
        dt = datetime.now(timezone.utc)
    iso = dt.isocalendar()
    return f"{iso.year:04d}-W{iso.week:02d}"


def parse_iso_week_index(week_key):
    """Validates 'YYYY-Www' and returns a monotonic integer week index."""
    match = ISO_WEEK_RE.match(str(week_key or "").strip())
    if not match:
        raise ValueError(f"Invalid ISO week '{week_key}' (expected YYYY-Www, e.g. 2026-W52)")
    year = int(match.group(1))
    week = int(match.group(2))
    if not (1 <= week <= 53):
        raise ValueError(f"Invalid ISO week number '{week}' in '{week_key}'")
    return year * 53 + week


def _stable_offset(seed_text, modulo):
    if modulo <= 1:
        return 0
    digest = hashlib.sha256(seed_text.encode("utf-8")).digest()
    return int.from_bytes(digest[:4], "big") % modulo


def normalize_creator_key(raw_creator):
    """Returns a normalized creator key for diversity capping, or None for generic/unknown labels."""
    text = normalize_creator(raw_creator).lower()
    text = CREATOR_NON_ALNUM_RE.sub(" ", text).strip()
    if text.startswith("the "):
        text = text[4:].strip()
    if text in GENERIC_CREATOR_KEYS:
        return None
    return text


def select_rotated_slice(
    candidates,
    limit,
    week_key,
    seed_key,
    stride=DEFAULT_ROTATION_POOL_MULTIPLIER,
    creator_by_id=None,
    max_per_creator=None,
    creator_counts=None,
):
    """Selects up to `limit` unique items using a deterministic multi-week rotating stride.

    Each week takes every `stride`-th candidate starting at a week-derived offset so
    consecutive weeks have zero overlap whenever the candidate pool is large enough,
    while preserving an even mix of top-ranked and deeper-cut items every week.

    When `max_per_creator` and `creator_by_id` are provided, caps how many items share
    the same normalized creator (soft-falling back to skipped candidates if needed so
    stations never starve).
    """
    if limit <= 0 or not candidates:
        return []

    effective_stride = max(1, int(stride))
    week_idx = parse_iso_week_index(week_key)
    base_offset = (week_idx + _stable_offset(seed_key, effective_stride)) % effective_stride

    counts = creator_counts if creator_counts is not None else Counter()
    selected = []
    overflow = []
    seen = set()

    for pass_num in range(effective_stride):
        offset = (base_offset + pass_num) % effective_stride
        for item in candidates[offset::effective_stride]:
            low = item.lower()
            if low in seen:
                continue
            seen.add(low)

            creator_key = None
            if max_per_creator is not None and creator_by_id:
                creator_key = creator_by_id.get(low)
                if creator_key and counts[creator_key] >= max_per_creator:
                    overflow.append((item, creator_key))
                    continue

            selected.append(item)
            if creator_key:
                counts[creator_key] += 1
            if len(selected) >= limit:
                return selected

    for item, creator_key in overflow:
        selected.append(item)
        if creator_key:
            counts[creator_key] += 1
        if len(selected) >= limit:
            break

    return selected


def _pace_request():
    global _last_request_ts
    with _rate_lock:
        now = time.monotonic()
        wait = MIN_REQUEST_INTERVAL_SEC - (now - _last_request_ts)
        if wait > 0:
            time.sleep(wait)
        _last_request_ts = time.monotonic()


def _has_unsafe_path_segments(path_str):
    if "\\" in path_str or "\x00" in path_str:
        return True
    segments = [seg for seg in path_str.split("/") if seg]
    return ".." in segments or "." in segments


def _parse_safe_https_url(raw_url):
    if not isinstance(raw_url, str) or not raw_url.strip():
        return None
    if "\\" in raw_url or "\x00" in raw_url:
        return None
    try:
        parsed = urllib.parse.urlsplit(raw_url)
    except ValueError:
        return None
    if parsed.scheme != "https":
        return None
    if parsed.username is not None or parsed.password is not None:
        return None
    return parsed


def is_allowed_archive_url(raw_url, required_prefix=""):
    parsed = _parse_safe_https_url(raw_url)
    if parsed is None:
        return False

    host = (parsed.hostname or "").lower()
    if host != "archive.org" and not host.endswith(".archive.org"):
        return False

    unquoted_once = urllib.parse.unquote(parsed.path)
    unquoted_twice = urllib.parse.unquote(unquoted_once)
    for candidate_path in (parsed.path, unquoted_once, unquoted_twice):
        if _has_unsafe_path_segments(candidate_path):
            return False

    if required_prefix:
        for candidate_path in (parsed.path, unquoted_once):
            if not candidate_path.startswith(required_prefix) or len(candidate_path) <= len(required_prefix):
                return False

    return True


class BlockedUrlError(urllib.error.URLError):
    """Raised when an outgoing request or redirect targets a disallowed URL."""


class ArchiveHttpsRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        resolved_url = urllib.parse.urljoin(req.full_url, newurl)
        if not is_allowed_archive_url(resolved_url):
            raise BlockedUrlError(f"Blocked redirect to untrusted URL: {resolved_url}")
        return super().redirect_request(req, fp, code, msg, headers, resolved_url)


_ARCHIVE_OPENER = urllib.request.build_opener(ArchiveHttpsRedirectHandler)


def _read_bounded_json(resp, url, label="Response"):
    raw = resp.read(MAX_RESPONSE_BYTES + 1)
    if len(raw) > MAX_RESPONSE_BYTES:
        raise ValueError(f"{label} exceeded {MAX_RESPONSE_BYTES} bytes: {url}")
    return json.loads(raw.decode("utf-8"))


def fetch_json(url):
    if not is_allowed_archive_url(url):
        raise ValueError(f"Blocked request to untrusted URL: {url}")

    last_exc = None
    for attempt in range(1, MAX_HTTP_RETRIES + 1):
        _pace_request()
        req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
        try:
            with _ARCHIVE_OPENER.open(req, timeout=REQUEST_TIMEOUT_SEC) as resp:
                if not is_allowed_archive_url(resp.geturl()):
                    raise BlockedUrlError(f"Blocked response from untrusted URL: {resp.geturl()}")
                return _read_bounded_json(resp, url)
        except BlockedUrlError:
            raise
        except urllib.error.HTTPError as exc:
            last_exc = exc
            if exc.code not in RETRYABLE_HTTP_CODES or attempt == MAX_HTTP_RETRIES:
                raise
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError) as exc:
            last_exc = exc
            if attempt == MAX_HTTP_RETRIES:
                raise

        backoff_sec = 0.8 * (2 ** (attempt - 1))
        time.sleep(backoff_sec)

    raise RuntimeError(f"Failed to fetch {url}: {last_exc}")


def _is_disallowed_ip(ip_obj):
    return (
        ip_obj.is_private
        or ip_obj.is_loopback
        or ip_obj.is_link_local
        or ip_obj.is_multicast
        or ip_obj.is_reserved
        or ip_obj.is_unspecified
    )


def is_allowed_fallback_url(raw_url, resolve_dns=False):
    parsed = _parse_safe_https_url(raw_url)
    if parsed is None:
        return False
    host = (parsed.hostname or "").lower().rstrip(".")
    if not host or host == "localhost" or host.endswith((".localhost", ".local", ".internal")):
        return False
    try:
        ip = ipaddress.ip_address(host)
        return not _is_disallowed_ip(ip)
    except ValueError:
        pass

    if resolve_dns:
        port = parsed.port or 443
        try:
            addr_infos = socket.getaddrinfo(host, port, type=socket.SOCK_STREAM)
        except OSError:
            return False
        if not addr_infos:
            return False
        for info in addr_infos:
            sockaddr = info[4]
            if not sockaddr:
                return False
            try:
                resolved_ip = ipaddress.ip_address(sockaddr[0])
            except ValueError:
                return False
            if _is_disallowed_ip(resolved_ip):
                return False

    return True


class FallbackHttpsRedirectHandler(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        resolved_url = urllib.parse.urljoin(req.full_url, newurl)
        if not is_allowed_fallback_url(resolved_url, resolve_dns=True):
            raise BlockedUrlError(f"Blocked fallback redirect to untrusted URL: {resolved_url}")
        return super().redirect_request(req, fp, code, msg, headers, resolved_url)


_FALLBACK_OPENER = urllib.request.build_opener(FallbackHttpsRedirectHandler)


def fetch_fallback_manifest_json(url):
    if not is_allowed_fallback_url(url, resolve_dns=True):
        raise ValueError(f"Blocked fallback URL: {url}")

    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with _FALLBACK_OPENER.open(req, timeout=REQUEST_TIMEOUT_SEC) as resp:
        if not is_allowed_fallback_url(resp.geturl(), resolve_dns=True):
            raise BlockedUrlError(f"Blocked fallback redirect URL: {resp.geturl()}")
        return _read_bounded_json(resp, url, label="Fallback response")


def _is_finite_positive_number(val):
    return (
        not isinstance(val, bool)
        and isinstance(val, (int, float))
        and math.isfinite(val)
        and val > 0
    )


def _validate_track_entry(track, blocklist=None):
    """Validates a manifest track dict and returns a normalized copy, or raises ValueError."""
    if not isinstance(track, dict):
        raise ValueError("track must be an object")

    cleaned = {}
    for key in ("title", "creator", "identifier"):
        val = track.get(key)
        if not isinstance(val, str) or not val.strip():
            raise ValueError(f"missing '{key}'")
        cleaned[key] = val.strip()

    dur = track.get("duration")
    if not _is_finite_positive_number(dur):
        raise ValueError(f"invalid duration={dur}")

    url = track.get("url")
    source = track.get("source")
    if not is_allowed_archive_url(url, required_prefix="/download/"):
        raise ValueError(f"invalid media URL: {url}")
    if not is_allowed_archive_url(source, required_prefix="/details/"):
        raise ValueError(f"invalid source URL: {source}")

    if blocklist is not None:
        if cleaned["identifier"].lower() in blocklist["identifiers_lower"]:
            raise ValueError(f"blocked identifier: {cleaned['identifier']}")
        filename = urllib.parse.unquote(PurePosixPath(urllib.parse.urlsplit(url).path).name)
        if _is_track_blocked(filename, cleaned["title"], blocklist):
            raise ValueError(f"blocked track: {cleaned['title']}")

    return {
        "title": cleaned["title"],
        "creator": cleaned["creator"],
        "identifier": cleaned["identifier"],
        "source": source,
        "url": url,
        "duration": round(float(dur), 2),
    }


def _extract_valid_fallback_tracks(raw_channels, blocklist):
    if not isinstance(raw_channels, list):
        return {}

    fallback_by_id = {}
    for ch in raw_channels:
        if not isinstance(ch, dict):
            continue
        st_id = str(ch.get("id", "")).strip()
        tracks = ch.get("tracks")
        if not st_id or not isinstance(tracks, list):
            continue

        valid_tracks = []
        for t in tracks:
            try:
                valid_tracks.append(_validate_track_entry(t, blocklist=blocklist))
            except ValueError:
                continue

        if valid_tracks:
            fallback_by_id[st_id] = valid_tracks

    return fallback_by_id


def load_fallback_tracks(output_path, blocklist, fallback_url=None):
    """Loads last-known-good station tracks from local output_path and/or deployed fallback_url."""
    merged = {}

    if output_path and Path(output_path).exists():
        try:
            with open(output_path, encoding="utf-8") as fh:
                local_data = json.load(fh)
            merged.update(_extract_valid_fallback_tracks(local_data, blocklist))
        except (OSError, ValueError, TypeError) as exc:
            print(f"Note: could not load local fallback manifest ({output_path}): {exc}")

    if fallback_url:
        try:
            remote_data = fetch_fallback_manifest_json(fallback_url)
            remote_tracks = _extract_valid_fallback_tracks(remote_data, blocklist)
            merged.update(remote_tracks)
        except NETWORK_FETCH_ERRORS as exc:
            print(f"Note: could not fetch remote fallback manifest ({fallback_url}): {exc}")

    return merged


def check_track_url_health(url):
    """Issues a polite HTTPS HEAD request (Archive.org redirects only) to verify stream reachability."""
    if not is_allowed_archive_url(url, required_prefix="/download/"):
        return False, "disallowed URL"
    _pace_request()
    req = urllib.request.Request(url, method="HEAD", headers={"User-Agent": USER_AGENT})
    try:
        with _ARCHIVE_OPENER.open(req, timeout=REQUEST_TIMEOUT_SEC) as resp:
            if not is_allowed_archive_url(resp.geturl()):
                return False, f"untrusted redirect: {resp.geturl()}"
            status = getattr(resp, "status", 200)
            return (200 <= status < 400), f"HTTP {status}"
    except (OSError, urllib.error.URLError, ValueError, TimeoutError) as exc:
        return False, str(exc)


def check_manifest_urls(data, sample_per_station=1):
    """Spot-checks live Archive.org stream URLs across stations and returns list of failures."""
    targets = []
    for ch in data:
        for track in ch.get("tracks", [])[:sample_per_station]:
            targets.append((ch["code"], ch["id"], track["title"], track["url"]))

    failures = []
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        future_to_target = {
            pool.submit(check_track_url_health, target[3]): target
            for target in targets
        }
        for future in as_completed(future_to_target):
            code, st_id, title, url = future_to_target[future]
            ok, detail = future.result()
            if not ok:
                failures.append(f"{code} ({st_id}) '{title}': {detail} ({url})")
    return failures


def load_and_validate_blocklist(path=BLOCKLIST_PATH):
    if not path.exists():
        raise FileNotFoundError(f"Missing required blocklist config: {path}")

    with open(path, encoding="utf-8") as fh:
        raw = json.load(fh)

    if not isinstance(raw, dict):
        raise ValueError("blocklist.json must be a JSON object")

    validated = {}
    for key in ("identifiers", "title_keywords", "file_patterns"):
        val = raw.get(key, [])
        if not isinstance(val, list) or not all(isinstance(x, str) and x.strip() for x in val):
            raise ValueError(f"blocklist.json '{key}' must be a list of non-empty strings")
        validated[key] = [x.strip() for x in val]

    return {
        "identifiers_lower": {x.lower() for x in validated["identifiers"]},
        "title_keywords_lower": [x.lower() for x in validated["title_keywords"]],
        "file_patterns_lower": [x.lower() for x in validated["file_patterns"]],
    }


def _validate_int_field(val, field_name, st_id, minimum=None, maximum=None):
    if isinstance(val, bool) or not isinstance(val, int):
        raise ValueError(f"Station '{st_id}' has invalid {field_name}={val}")
    if minimum is not None and val < minimum:
        raise ValueError(f"Station '{st_id}' has invalid {field_name}={val}")
    if maximum is not None and val > maximum:
        raise ValueError(f"Station '{st_id}' has invalid {field_name}={val}")
    return val


def _validate_number_field(val, field_name, st_id, minimum=None, exclusive_min=None, maximum=None):
    if isinstance(val, bool) or not isinstance(val, (int, float)):
        raise ValueError(f"Station '{st_id}' has invalid {field_name}={val}")
    num = float(val)
    if not math.isfinite(num):
        raise ValueError(f"Station '{st_id}' has invalid {field_name}={val}")
    if minimum is not None and num < minimum:
        raise ValueError(f"Station '{st_id}' has invalid {field_name}={val}")
    if exclusive_min is not None and num <= exclusive_min:
        raise ValueError(f"Station '{st_id}' has invalid {field_name}={val}")
    if maximum is not None and num > maximum:
        raise ValueError(f"Station '{st_id}' has invalid {field_name}={val}")
    return num


def _validate_string_list_field(raw_val, field_name, st_id, disallow_quotes=False):
    if raw_val is None:
        return []
    if not isinstance(raw_val, list) or not all(
        isinstance(item, str) and item.strip() for item in raw_val
    ):
        raise ValueError(f"Station '{st_id}' field '{field_name}' must be a list of non-empty strings")
    cleaned = [item.strip() for item in raw_val]
    if disallow_quotes and any(
        '"' in item or "\\" in item or any(ord(ch) < 32 for ch in item)
        for item in cleaned
    ):
        raise ValueError(
            f"Station '{st_id}' field '{field_name}' entries must not contain quotes, backslashes, or control characters"
        )
    return cleaned


def _validate_rotation_config(raw_rotation, st_id):
    if raw_rotation is None:
        raw_rotation = {}
    if not isinstance(raw_rotation, dict):
        raise ValueError(f"Station '{st_id}' field 'rotation' must be an object")

    return {
        "pool_multiplier": _validate_int_field(
            raw_rotation.get("pool_multiplier", DEFAULT_ROTATION_POOL_MULTIPLIER),
            "rotation.pool_multiplier",
            st_id,
            minimum=1,
            maximum=10,
        ),
        "pinned_sample_ratio": _validate_number_field(
            raw_rotation.get("pinned_sample_ratio", DEFAULT_PINNED_SAMPLE_RATIO),
            "rotation.pinned_sample_ratio",
            st_id,
            exclusive_min=0.0,
            maximum=1.0,
        ),
        "pinned_min": _validate_int_field(
            raw_rotation.get("pinned_min", DEFAULT_PINNED_MIN),
            "rotation.pinned_min",
            st_id,
            minimum=0,
        ),
    }


def _validate_station_entry(st, idx, seen_ids, seen_codes):
    if not isinstance(st, dict):
        raise ValueError(f"Station entry #{idx} must be an object")

    st_id = str(st.get("id", "")).strip()
    if not STATION_ID_RE.match(st_id):
        raise ValueError(f"Station #{idx} has invalid id '{st_id}' (expected ^[a-z0-9_]+$)")
    if st_id in seen_ids:
        raise ValueError(f"Duplicate station id '{st_id}' in stations.json")
    seen_ids.add(st_id)

    code = str(st.get("code") or f"CH {idx:02d}").strip()
    if not STATION_CODE_RE.match(code):
        raise ValueError(f"Station '{st_id}' has invalid code '{code}' (expected 'CH NN')")
    if code in seen_codes:
        raise ValueError(f"Duplicate station code '{code}' in stations.json")
    seen_codes.add(code)

    for field in ("name", "category", "short_category", "tagline", "description"):
        val = st.get(field)
        if not isinstance(val, str) or not val.strip():
            raise ValueError(f"Station '{st_id}' missing non-empty string '{field}'")

    mode = st.get("playback_mode", "shuffled")
    if mode not in VALID_PLAYBACK_MODES:
        raise ValueError(
            f"Station '{st_id}' has invalid playback_mode '{mode}' "
            f"(expected one of {sorted(VALID_PLAYBACK_MODES)})"
        )

    query = st.get("query", "")
    if query is None:
        query = ""
    if not isinstance(query, str):
        raise ValueError(f"Station '{st_id}' field 'query' must be a string")
    query = query.strip()

    raw_queries = st.get("queries", [])
    if raw_queries is None:
        raw_queries = []
    if not isinstance(raw_queries, list):
        raise ValueError(f"Station '{st_id}' field 'queries' must be a list of query objects")

    queries = []
    for q_idx, q_entry in enumerate(raw_queries, start=1):
        if not isinstance(q_entry, dict):
            raise ValueError(f"Station '{st_id}' queries[{q_idx}] must be an object")
        q_str = q_entry.get("query")
        if not isinstance(q_str, str) or not q_str.strip():
            raise ValueError(f"Station '{st_id}' queries[{q_idx}] missing non-empty 'query'")
        q_max = _validate_int_field(q_entry.get("max_items", 10), f"queries[{q_idx}].max_items", st_id, minimum=1)
        queries.append({"query": q_str.strip(), "max_items": q_max})

    identifiers = _validate_string_list_field(st.get("identifiers", []), "identifiers", st_id)
    exclude_subjects = _validate_string_list_field(
        st.get("exclude_subjects"), "exclude_subjects", st_id, disallow_quotes=True
    )
    exclude_collections = _validate_string_list_field(
        st.get("exclude_collections"), "exclude_collections", st_id, disallow_quotes=True
    )
    if any(not COLLECTION_SLUG_RE.match(col) for col in exclude_collections):
        raise ValueError(
            f"Station '{st_id}' field 'exclude_collections' entries must match ^[A-Za-z0-9_.-]+$"
        )
    exclude_titles = _validate_string_list_field(
        st.get("exclude_titles"), "exclude_titles", st_id, disallow_quotes=True
    )
    exclude_identifiers = _validate_string_list_field(
        st.get("exclude_identifiers"), "exclude_identifiers", st_id, disallow_quotes=True
    )
    exclude_creators = _validate_string_list_field(
        st.get("exclude_creators"), "exclude_creators", st_id, disallow_quotes=True
    )
    max_subject_count = st.get("max_subject_count")
    if max_subject_count is not None:
        max_subject_count = _validate_int_field(
            max_subject_count, "max_subject_count", st_id, minimum=1
        )

    if query and queries:
        raise ValueError(
            f"Station '{st_id}' cannot specify both 'query' and 'queries'; use one or the other"
        )
    if not query and not queries and not identifiers:
        raise ValueError(
            f"Station '{st_id}' must specify at least one of 'query', 'queries', or 'identifiers'"
        )

    min_sec = _validate_number_field(st.get("min_sec"), "min_sec", st_id, exclusive_min=0.0)
    max_sec = _validate_number_field(st.get("max_sec"), "max_sec", st_id, minimum=min_sec)
    max_items = _validate_int_field(st.get("max_items", 20), "max_items", st_id, minimum=1)
    max_tracks_per_item = _validate_int_field(
        st.get("max_tracks_per_item", 2), "max_tracks_per_item", st_id, minimum=1
    )

    full_item_blocks = st.get("full_item_blocks", False)
    if not isinstance(full_item_blocks, bool):
        raise ValueError(f"Station '{st_id}' field 'full_item_blocks' must be a boolean")
    if full_item_blocks and mode != "sequential":
        raise ValueError(f"Station '{st_id}' cannot enable 'full_item_blocks' when playback_mode='{mode}'")

    max_block_sec = st.get("max_block_sec")
    if max_block_sec is not None:
        max_block_sec = _validate_number_field(max_block_sec, "max_block_sec", st_id, minimum=min_sec)

    target_duration_sec = st.get("target_duration_sec")
    if target_duration_sec is not None:
        target_duration_sec = _validate_number_field(
            target_duration_sec, "target_duration_sec", st_id, minimum=min_sec
        )

    max_backfill_tracks_per_item = st.get("max_backfill_tracks_per_item")
    if max_backfill_tracks_per_item is not None:
        max_backfill_tracks_per_item = _validate_int_field(
            max_backfill_tracks_per_item,
            "max_backfill_tracks_per_item",
            st_id,
            minimum=max_tracks_per_item,
        )

    max_items_per_creator = st.get("max_items_per_creator")
    if max_items_per_creator is not None:
        max_items_per_creator = _validate_int_field(
            max_items_per_creator, "max_items_per_creator", st_id, minimum=1
        )

    return {
        "id": st_id,
        "code": code,
        "name": st["name"].strip(),
        "category": st["category"].strip(),
        "short_category": st["short_category"].strip(),
        "tagline": st["tagline"].strip(),
        "description": st["description"].strip(),
        "playback_mode": mode,
        "query": query,
        "queries": queries,
        "identifiers": identifiers,
        "exclude_subjects": exclude_subjects,
        "exclude_collections": exclude_collections,
        "exclude_titles": exclude_titles,
        "exclude_identifiers": exclude_identifiers,
        "exclude_creators": exclude_creators,
        "max_subject_count": max_subject_count,
        "max_items": max_items,
        "max_tracks_per_item": max_tracks_per_item,
        "full_item_blocks": full_item_blocks,
        "max_block_sec": max_block_sec,
        "target_duration_sec": target_duration_sec,
        "max_backfill_tracks_per_item": max_backfill_tracks_per_item,
        "max_items_per_creator": max_items_per_creator,
        "min_sec": min_sec,
        "max_sec": max_sec,
        "rotation": _validate_rotation_config(st.get("rotation"), st_id),
    }


def load_and_validate_stations(path=STATIONS_PATH):
    if not path.exists():
        raise FileNotFoundError(f"Missing required stations config: {path}")

    with open(path, encoding="utf-8") as fh:
        raw = json.load(fh)

    if not isinstance(raw, list) or not raw:
        raise ValueError("stations.json must be a non-empty JSON array")

    seen_ids = set()
    seen_codes = set()
    return [
        _validate_station_entry(st, idx, seen_ids, seen_codes)
        for idx, st in enumerate(raw, start=1)
    ]


def apply_query_exclusions(query, exclude_subjects=(), exclude_collections=(), exclude_titles=()):
    """Appends structured Archive.org Lucene exclusion clauses to a base station query."""
    clauses = [query.strip()]
    for subj in exclude_subjects or ():
        clauses.append(f'-subject:"{subj}"')
    for col in exclude_collections or ():
        clauses.append(f"-collection:{col}")
    for title in exclude_titles or ():
        clauses.append(f'-title:"{title}"')
    return " AND ".join(clauses)


def build_effective_query(query):
    """Wraps a station query with audio format, sample exclusion, and DRM/lending exclusion."""
    q_clean = query.strip()
    q_lower = q_clean.lower()
    clauses = [f"({q_clean})"]
    if "mediatype:" not in q_lower:
        clauses.append("(mediatype:audio OR mediatype:etree)")
    if "format:" not in q_lower:
        clauses.append('(format:"VBR MP3" OR format:"MP3")')
    if "samples_only" not in q_lower:
        clauses.append("-collection:samples_only")
    if "access-restricted-item" not in q_lower:
        clauses.append("-access-restricted-item:true")
    return " AND ".join(clauses)


def search_archive(query, rows=20, include_creators=False):
    """Returns Archive.org identifiers (or metadata dicts when include_creators=True)."""
    effective_query = build_effective_query(query)
    fields = (
        ["identifier", "creator", "title", "subject", "collection", "date"]
        if include_creators
        else ["identifier"]
    )
    params = urllib.parse.urlencode(
        {
            "q": effective_query,
            "fl[]": fields,
            "sort[]": "downloads desc",
            "rows": rows,
            "output": "json",
        },
        doseq=True,
    )
    url = f"https://archive.org/advancedsearch.php?{params}"
    data = fetch_json(url)
    docs = data.get("response", {}).get("docs", [])
    if include_creators:
        results = []
        for doc in docs:
            ident = doc.get("identifier")
            if isinstance(ident, str) and ident.strip():
                results.append({
                    "identifier": ident.strip(),
                    "creator": doc.get("creator"),
                    "title": doc.get("title"),
                    "subject": doc.get("subject"),
                    "collection": doc.get("collection"),
                    "date": doc.get("date"),
                })
        return results
    return [
        doc["identifier"].strip()
        for doc in docs
        if isinstance(doc.get("identifier"), str) and doc["identifier"].strip()
    ]


def normalize_subjects(raw_subject):
    """Normalizes Archive.org subject metadata (str or list[str]) into a clean list of unique tags."""
    if raw_subject is None:
        return []
    raw_items = [raw_subject] if isinstance(raw_subject, str) else (raw_subject if isinstance(raw_subject, list) else [])
    cleaned = []
    seen = set()
    for entry in raw_items:
        if not isinstance(entry, str):
            continue
        parts = entry.split(";") if ";" in entry else [entry]
        for part in parts:
            tag = part.strip()
            low = tag.lower()
            if tag and low not in seen:
                seen.add(low)
                cleaned.append(tag)
    return cleaned


def _normalize_description(raw_desc):
    if isinstance(raw_desc, list):
        text = " ".join(str(x).strip() for x in raw_desc if str(x).strip())
    elif isinstance(raw_desc, str):
        text = raw_desc.strip()
    else:
        return None
    if not text:
        return None
    return text[:MAX_CACHED_DESCRIPTION_CHARS]


def _normalize_collections(raw_collections):
    if isinstance(raw_collections, str):
        val = raw_collections.strip().lower()
        return {val} if val else set()
    if isinstance(raw_collections, list):
        return {str(c).strip().lower() for c in raw_collections if str(c).strip()}
    return set()


def _matches_identifier_pattern(identifier, patterns):
    low_id = str(identifier or "").strip().lower()
    for pat in patterns or ():
        low_pat = str(pat).strip().lower()
        if not low_pat:
            continue
        if "*" in low_pat or "?" in low_pat:
            if fnmatch.fnmatch(low_id, low_pat):
                return True
        elif low_id == low_pat:
            return True
    return False


def matches_station_item_filters(identifier, metadata, station):
    """Returns (allowed: bool, reason: str | None) for post-search / post-fetch station filters."""
    if _matches_identifier_pattern(identifier, station.get("exclude_identifiers")):
        return False, "exclude_identifiers"

    meta = metadata if isinstance(metadata, dict) else {}

    exclude_creators = station.get("exclude_creators") or ()
    if exclude_creators and meta.get("creator") is not None:
        creator_str = normalize_creator(meta.get("creator")).lower()
        for banned in exclude_creators:
            if banned.lower() in creator_str:
                return False, "exclude_creators"

    exclude_collections = station.get("exclude_collections") or ()
    if exclude_collections and meta.get("collection") is not None:
        item_cols = _normalize_collections(meta.get("collection"))
        if any(col.lower() in item_cols for col in exclude_collections):
            return False, "exclude_collections"

    exclude_titles = station.get("exclude_titles") or ()
    if exclude_titles and meta.get("title"):
        raw_title = meta.get("title")
        title_str = (
            " ".join(str(x) for x in raw_title) if isinstance(raw_title, list) else str(raw_title)
        ).lower()
        for banned in exclude_titles:
            if banned.lower() in title_str:
                return False, "exclude_titles"

    subjects = normalize_subjects(meta.get("subject"))
    max_subject_count = station.get("max_subject_count")
    if max_subject_count is not None and len(subjects) > max_subject_count:
        return False, "max_subject_count"

    exclude_subjects = station.get("exclude_subjects") or ()
    if exclude_subjects and subjects:
        subj_lower = [s.lower() for s in subjects]
        for banned in exclude_subjects:
            banned_low = banned.lower()
            pattern = re.compile(rf"(?<!\w){re.escape(banned_low)}(?!\w)")
            if any(pattern.search(s) for s in subj_lower):
                return False, "exclude_subjects"

    return True, None


def _cache_file_for_identifier(identifier, cache_dir):
    digest = hashlib.sha256(identifier.encode("utf-8")).hexdigest()[:24]
    safe_prefix = re.sub(r"[^A-Za-z0-9_.-]", "_", identifier)[:48]
    return cache_dir / f"{safe_prefix}__{digest}.json"


def _slim_item_payload(data):
    raw_meta = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
    slim_meta = {
        "creator": raw_meta.get("creator"),
        "title": raw_meta.get("title"),
        "collection": raw_meta.get("collection"),
        "subject": normalize_subjects(raw_meta.get("subject")),
        "date": raw_meta.get("date") or raw_meta.get("year"),
        "language": raw_meta.get("language"),
        "description": _normalize_description(raw_meta.get("description")),
        "access-restricted-item": raw_meta.get("access-restricted-item"),
    }
    slim_files = []
    for f in data.get("files", []):
        if not isinstance(f, dict) or not f.get("name"):
            continue
        slim_files.append({k: f[k] for k in CACHED_FILE_KEYS if k in f})

    return {
        "cached_at": time.time(),
        "metadata": slim_meta,
        "files": slim_files,
    }


def prune_expired_cache(cache_dir=CACHE_DIR):
    if not cache_dir.exists():
        return
    cutoff = time.time() - CACHE_TTL_SEC
    for entry in cache_dir.glob("*.json"):
        try:
            if entry.stat().st_mtime < cutoff:
                entry.unlink()
        except OSError:
            pass


def is_valid_cached_item(cached, now=None):
    if now is None:
        now = time.time()
    if not isinstance(cached, dict):
        return False

    cached_at = cached.get("cached_at")
    if not _is_finite_positive_number(cached_at):
        return False
    if cached_at > now or (now - cached_at) >= CACHE_TTL_SEC:
        return False

    if not isinstance(cached.get("metadata"), dict):
        return False

    files = cached.get("files")
    if not isinstance(files, list):
        return False
    for entry in files:
        if not isinstance(entry, dict):
            return False
        name = entry.get("name")
        if not isinstance(name, str) or not name.strip():
            return False

    return True


def fetch_item_metadata(identifier, cache_dir=CACHE_DIR):
    cache_path = _cache_file_for_identifier(identifier, cache_dir)
    now = time.time()

    if cache_path.exists():
        try:
            with open(cache_path, encoding="utf-8") as fh:
                cached = json.load(fh)
            if is_valid_cached_item(cached, now=now):
                return cached, True
        except (OSError, ValueError, TypeError):
            pass

    safe_id = urllib.parse.quote(str(identifier).strip(), safe="")
    meta_url = f"https://archive.org/metadata/{safe_id}"
    raw_data = fetch_json(meta_url)
    slim = _slim_item_payload(raw_data)

    try:
        write_json_atomic(cache_path, slim)
    except OSError:
        pass

    return slim, False


def parse_duration(length_str):
    if not length_str:
        return 0.0
    parts = str(length_str).split(":")
    try:
        if len(parts) == 1:
            return float(parts[0])
        if len(parts) == 2:
            return int(parts[0]) * 60 + float(parts[1])
        if len(parts) == 3:
            return int(parts[0]) * 3600 + int(parts[1]) * 60 + float(parts[2])
    except ValueError:
        return 0.0
    return 0.0


def normalize_creator(raw_creator):
    if isinstance(raw_creator, list):
        parts = [str(c).strip() for c in raw_creator if str(c).strip()]
        return ", ".join(parts) if parts else "Unknown"
    if isinstance(raw_creator, str) and raw_creator.strip():
        return raw_creator.strip()
    return "Unknown"


def canonical_track_key(file_obj):
    ref = file_obj.get("original") or file_obj.get("name", "")
    path = PurePosixPath(ref)
    stem = DERIVATIVE_SUFFIX_RE.sub("", path.stem.lower())
    parent = str(path.parent).lower()
    return f"{parent}/{stem}" if parent and parent != "." else stem


def mp3_quality_rank(file_obj):
    fmt = (file_obj.get("format") or "").lower()
    name = (file_obj.get("name") or "").lower()
    source = (file_obj.get("source") or "").lower()

    if "64kb" in fmt or name.endswith("_64kb.mp3"):
        return 0
    if fmt == "vbr mp3":
        return 3 if source == "original" else 2
    if source == "original":
        return 3
    return 1


def clean_title_from_filename(filename):
    stem = PurePosixPath(filename).stem
    stem = DERIVATIVE_SUFFIX_RE.sub("", stem)
    stem = LEADING_TRACK_NUM_RE.sub("", stem)
    stem = stem.replace("_", " ")
    stem = re.sub(r"\s+", " ", stem).strip()
    return stem or PurePosixPath(filename).stem


def _parse_positive_int(raw_val):
    if raw_val is None:
        return None
    match = re.match(r"^\s*(\d+)", str(raw_val))
    return int(match.group(1)) if match else None


def _natural_tokens(text):
    return [int(tok) if tok.isdigit() else tok.lower() for tok in re.split(r"(\d+)", text)]


def _sequential_sort_key(file_obj, orig_obj):
    name = file_obj.get("name", "")
    stem = DERIVATIVE_SUFFIX_RE.sub("", PurePosixPath(name).stem)

    disc_num = _parse_positive_int(file_obj.get("disc") or orig_obj.get("disc"))
    if disc_num is None:
        disc_match = DISC_IN_NAME_RE.search(stem)
        disc_num = int(disc_match.group(1)) if disc_match else 0

    track_num = _parse_positive_int(file_obj.get("track") or orig_obj.get("track"))
    if track_num is None:
        track_match = TRACK_IN_NAME_RE.search(stem)
        track_num = int(track_match.group(1)) if track_match else None

    return (
        disc_num,
        0 if track_num is not None else 1,
        track_num if track_num is not None else 0,
        _natural_tokens(name),
    )


def _is_item_restricted_or_blocked(identifier, metadata, blocklist):
    if identifier.lower() in blocklist["identifiers_lower"]:
        return True

    if str(metadata.get("access-restricted-item", "")).strip().lower() == "true":
        return True

    if "samples_only" in _normalize_collections(metadata.get("collection")):
        return True

    return False


def _is_track_blocked(filename, title, blocklist, exclude_titles=()):
    lower_name = filename.lower()
    for pat in blocklist["file_patterns_lower"]:
        if fnmatch.fnmatch(lower_name, pat) or pat in lower_name:
            return True

    lower_title = title.lower()
    for kw in blocklist["title_keywords_lower"]:
        if kw in lower_title:
            return True

    for banned in exclude_titles or ():
        low_banned = str(banned).strip().lower()
        if low_banned and (low_banned in lower_title or low_banned in lower_name):
            return True

    return False


def extract_item_tracks(identifier, data, min_sec, max_sec, blocklist, exclude_titles=()):
    clean_id = str(identifier).strip()
    safe_id = urllib.parse.quote(clean_id, safe="")
    metadata = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}

    if _is_item_restricted_or_blocked(clean_id, metadata, blocklist):
        return []

    files = data.get("files", [])
    files_by_name = {f.get("name"): f for f in files if isinstance(f, dict) and f.get("name")}
    item_creator = normalize_creator(metadata.get("creator"))

    # Group derivative/original MP3s so each underlying recording appears once
    best_mp3_by_key = {}
    for f in files:
        if not isinstance(f, dict):
            continue
        name = f.get("name", "")
        if not name.lower().endswith(".mp3"):
            continue
        if str(f.get("private", "")).lower() == "true":
            continue

        duration = parse_duration(f.get("length"))
        if not (min_sec <= duration <= max_sec):
            continue

        key = canonical_track_key(f)
        rank = mp3_quality_rank(f)
        existing = best_mp3_by_key.get(key)
        if existing is None or rank > existing[0]:
            best_mp3_by_key[key] = (rank, duration, f)

    ordered_entries = sorted(
        best_mp3_by_key.values(),
        key=lambda entry: _sequential_sort_key(
            entry[2],
            files_by_name.get(entry[2].get("original", ""), {}),
        ),
    )

    item_tracks = []
    for _, duration, f in ordered_entries:
        name = f["name"].lstrip("/")
        orig = files_by_name.get(f.get("original", ""), {})

        raw_title = (f.get("title") or orig.get("title") or "").strip()
        title = raw_title if raw_title else clean_title_from_filename(name)

        if _is_track_blocked(name, title, blocklist, exclude_titles=exclude_titles):
            continue

        raw_creator = (
            f.get("creator")
            or f.get("artist")
            or orig.get("creator")
            or orig.get("artist")
        )
        creator = normalize_creator(raw_creator) if raw_creator else item_creator

        item_tracks.append({
            "title": title,
            "creator": creator,
            "identifier": clean_id,
            "source": f"https://archive.org/details/{safe_id}",
            "url": f"https://archive.org/download/{safe_id}/{urllib.parse.quote(name)}",
            "duration": round(duration, 2),
        })

    return item_tracks


def write_json_atomic(output_path, payload, mode=None):
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=output_path.parent,
        prefix=f".{output_path.name}.",
        suffix=".tmp",
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as tmp_file:
            json.dump(payload, tmp_file, indent=2, ensure_ascii=False)
            tmp_file.write("\n")
        if mode is not None:
            os.chmod(tmp_name, mode)
        os.replace(tmp_name, output_path)
    except Exception:
        Path(tmp_name).unlink(missing_ok=True)
        raise


def resolve_station_identifiers(
    station,
    blocklist,
    week_key=None,
    cache_dir=CACHE_DIR,
    reserve_out=None,
    slice_by_id=None,
):
    if week_key is None:
        week_key = get_iso_week_key()

    rotation = station.get("rotation") or {}
    pool_multiplier = int(rotation.get("pool_multiplier", DEFAULT_ROTATION_POOL_MULTIPLIER))
    pinned_sample_ratio = float(rotation.get("pinned_sample_ratio", DEFAULT_PINNED_SAMPLE_RATIO))
    pinned_min = int(rotation.get("pinned_min", DEFAULT_PINNED_MIN))

    seen = set()
    ordered = []
    reserve_seen = set()

    def _add_ids(candidates, limit=None, slice_label=None):
        added = 0
        for found_id in candidates:
            low = found_id.lower()
            if low in seen or low in blocklist["identifiers_lower"]:
                continue
            seen.add(low)
            ordered.append(found_id)
            if slice_by_id is not None and slice_label is not None:
                slice_by_id[low] = slice_label
            added += 1
            if limit is not None and added >= limit:
                break

    def _add_reserves(candidates, limit, slice_label=None):
        if reserve_out is None or limit <= 0:
            return
        added = 0
        for found_id in candidates:
            low = found_id.lower()
            if low in seen or low in reserve_seen or low in blocklist["identifiers_lower"]:
                continue
            reserve_seen.add(low)
            reserve_out.append(found_id)
            if slice_by_id is not None and slice_label is not None and low not in slice_by_id:
                slice_by_id[low] = slice_label
            added += 1
            if added >= limit:
                break

    # Sample pinned "Hall of Fame" identifiers with multi-week cooldown when a crate has multiple items
    pinned_candidates = [
        pid for pid in station["identifiers"]
        if pid.lower() not in blocklist["identifiers_lower"]
    ]
    if pinned_candidates:
        has_search = bool(station.get("queries") or station.get("query"))
        if has_search and len(pinned_candidates) > pinned_min:
            pinned_quota = max(pinned_min, round(len(pinned_candidates) * pinned_sample_ratio))
            pinned_stride = max(2, round(1.0 / pinned_sample_ratio)) if pinned_sample_ratio < 1.0 else 1
            chosen_pinned = select_rotated_slice(
                pinned_candidates,
                limit=pinned_quota,
                week_key=week_key,
                seed_key=f"{station['id']}:pinned",
                stride=pinned_stride,
            )
            _add_ids(chosen_pinned, slice_label="pinned")
        else:
            _add_ids(pinned_candidates, slice_label="pinned")

    query_entries = (
        station["queries"]
        if station.get("queries")
        else ([{"query": station["query"], "max_items": station["max_items"]}] if station["query"] else [])
    )
    is_multi_query = len(query_entries) > 1
    max_per_creator = station.get("max_items_per_creator")
    creator_counts = Counter()
    if max_per_creator is not None and ordered:
        for pid in ordered:
            try:
                payload, _ = fetch_item_metadata(pid, cache_dir=cache_dir)
            except NETWORK_FETCH_ERRORS:
                continue
            meta = payload.get("metadata") if isinstance(payload, dict) else None
            if isinstance(meta, dict):
                ckey = normalize_creator_key(meta.get("creator"))
                if ckey:
                    creator_counts[ckey] += 1

    exclude_subjects = station.get("exclude_subjects") or ()
    exclude_collections = station.get("exclude_collections") or ()
    exclude_titles = station.get("exclude_titles") or ()
    use_rich_search = (
        max_per_creator is not None
        or station.get("max_subject_count") is not None
        or bool(station.get("exclude_creators"))
    )

    for q_idx, q_entry in enumerate(query_entries):
        target_items = q_entry["max_items"]
        pool_rows = min(target_items * pool_multiplier, MAX_SEARCH_POOL_ROWS)
        if max_per_creator is not None or station.get("max_subject_count") is not None:
            pool_rows = min(max(pool_rows, 80), MAX_SEARCH_POOL_ROWS)
        expanded_query = apply_query_exclusions(
            q_entry["query"],
            exclude_subjects=exclude_subjects,
            exclude_collections=exclude_collections,
            exclude_titles=exclude_titles,
        )
        try:
            if use_rich_search:
                searched = search_archive(expanded_query, rows=pool_rows, include_creators=True)
            else:
                searched = search_archive(expanded_query, rows=pool_rows)
        except NETWORK_FETCH_ERRORS as exc:
            if is_multi_query:
                print(f"Sub-query failed for station {station['id']}: {exc}")
                continue
            raise

        filtered = []
        creator_by_id = {}
        for entry in searched:
            if isinstance(entry, dict):
                fid = str(entry.get("identifier", "")).strip()
                raw_creator = entry.get("creator")
                doc_meta = entry
            else:
                fid = str(entry).strip()
                raw_creator = None
                doc_meta = {}
            if not fid:
                continue
            low = fid.lower()
            if low in seen or low in blocklist["identifiers_lower"]:
                continue
            allowed, _reason = matches_station_item_filters(fid, doc_meta, station)
            if not allowed:
                continue
            filtered.append(fid)
            if max_per_creator is not None:
                ckey = normalize_creator_key(raw_creator)
                if ckey:
                    creator_by_id[low] = ckey

        slice_label = f"q{q_idx}"
        rotated = select_rotated_slice(
            filtered,
            limit=target_items,
            week_key=week_key,
            seed_key=f"{station['id']}:{slice_label}",
            stride=pool_multiplier,
            creator_by_id=creator_by_id if max_per_creator is not None else None,
            max_per_creator=max_per_creator,
            creator_counts=creator_counts if max_per_creator is not None else None,
        )
        _add_ids(rotated, limit=target_items, slice_label=slice_label)

        if reserve_out is not None:
            reserve_limit = min(target_items, MAX_RESERVE_PER_SLICE)
            remaining_candidates = [fid for fid in filtered if fid.lower() not in seen]
            if remaining_candidates:
                reserve_slice = select_rotated_slice(
                    remaining_candidates,
                    limit=reserve_limit,
                    week_key=week_key,
                    seed_key=f"{station['id']}:{slice_label}:reserve",
                    stride=pool_multiplier,
                    creator_by_id=creator_by_id if max_per_creator is not None else None,
                    max_per_creator=max_per_creator,
                    creator_counts=creator_counts.copy() if max_per_creator is not None else None,
                )
                _add_reserves(reserve_slice, limit=reserve_limit, slice_label=slice_label)

    return ordered


def _slice_sequential_block(item_tracks, full_item_blocks, max_tracks_per_item, max_block_sec):
    """Returns a sequential track block, preserving full concerts when full_item_blocks is enabled."""
    if not item_tracks:
        return []
    if not full_item_blocks:
        return item_tracks[:max_tracks_per_item]
    if max_block_sec is None:
        return list(item_tracks)

    block = []
    block_dur = 0.0
    for track in item_tracks:
        dur = track["duration"]
        if block and block_dur + dur > max_block_sec:
            break
        block.append(track)
        block_dur += dur
    return block


def fit_sequential_blocks_to_target(item_blocks, target_duration_sec):
    """Selects whole sequential blocks closest to target_duration_sec without splitting a block."""
    if not item_blocks or not target_duration_sec:
        return [track for block in item_blocks for track in block]

    selected_blocks = []
    total = 0.0
    remaining = deque((block, sum(t["duration"] for t in block)) for block in item_blocks)

    while remaining:
        block, block_dur = remaining.popleft()
        if not selected_blocks:
            selected_blocks.append(block)
            total += block_dur
            if total >= target_duration_sec:
                break
            continue

        if total + block_dur <= target_duration_sec:
            selected_blocks.append(block)
            total += block_dur
            continue

        # Adding this block crosses target_duration_sec; check if this or a later whole block
        # lands strictly closer to the target than stopping here.
        candidates = [(block, block_dur), *remaining]
        best_block, best_dur = min(
            candidates,
            key=lambda item: abs((total + item[1]) - target_duration_sec),
        )
        if abs((total + best_dur) - target_duration_sec) < abs(total - target_duration_sec):
            selected_blocks.append(best_block)
        break

    return [track for block in selected_blocks for track in block]


def fit_shuffled_tracks_to_target(tracks, target_duration_sec):
    """Trims a shuffled track list to fit cleanly near target_duration_sec."""
    if not tracks or not target_duration_sec:
        return list(tracks)

    total_all = sum(t["duration"] for t in tracks)
    if total_all <= target_duration_sec:
        return list(tracks)

    selected = []
    remaining = []
    total = 0.0

    for track in tracks:
        dur = track["duration"]
        if not selected or total + dur <= target_duration_sec:
            selected.append(track)
            total += dur
        else:
            remaining.append(track)

    if total < target_duration_sec and remaining:
        best_track = min(remaining, key=lambda t: abs((total + t["duration"]) - target_duration_sec))
        if abs((total + best_track["duration"]) - target_duration_sec) < abs(total - target_duration_sec):
            selected.append(best_track)

    return selected


def assemble_station_tracks(station, ids, metadata_by_id, blocklist, week_key=None, stats=None):
    if week_key is None:
        week_key = get_iso_week_key()

    mode = station["playback_mode"]
    max_tracks_per_item = station["max_tracks_per_item"]
    full_item_blocks = bool(station.get("full_item_blocks", False))
    max_block_sec = station.get("max_block_sec")
    target_duration_sec = station.get("target_duration_sec")
    exclude_titles = station.get("exclude_titles") or ()
    backfill_cap = station.get("max_backfill_tracks_per_item")
    if backfill_cap is None:
        backfill_cap = max(max_tracks_per_item, DEFAULT_BACKFILL_TRACKS_PER_ITEM)

    item_blocks = []
    overflow_queues = []
    zero_track_items = 0
    filtered_items = Counter()

    for identifier in ids:
        data = metadata_by_id.get(identifier)
        if not data:
            zero_track_items += 1
            continue
        meta = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
        allowed, reason = matches_station_item_filters(identifier, meta, station)
        if not allowed:
            filtered_items[reason] += 1
            continue
        item_tracks = extract_item_tracks(
            identifier,
            data,
            min_sec=station["min_sec"],
            max_sec=station["max_sec"],
            blocklist=blocklist,
            exclude_titles=exclude_titles,
        )
        if not item_tracks:
            zero_track_items += 1
            continue

        if mode == "sequential":
            block = _slice_sequential_block(
                item_tracks,
                full_item_blocks=full_item_blocks,
                max_tracks_per_item=max_tracks_per_item,
                max_block_sec=max_block_sec,
            )
            if block:
                item_blocks.append(block)
            continue

        random.Random(f"{week_key}:{identifier}").shuffle(item_tracks)
        item_blocks.append(item_tracks[:max_tracks_per_item])
        if target_duration_sec and len(item_tracks) > max_tracks_per_item:
            extra = item_tracks[max_tracks_per_item:backfill_cap]
            if extra:
                overflow_queues.append(deque(extra))

    if stats is not None:
        stats["requested_items"] = len(ids)
        stats["zero_track_items"] = zero_track_items
        stats["filtered_items"] = dict(filtered_items)

    if mode == "sequential":
        # Deterministically rotate concert/show block order each week while keeping tracks inside each block sequential
        random.Random(f"{week_key}:{station['id']}").shuffle(item_blocks)
        if target_duration_sec:
            return fit_sequential_blocks_to_target(item_blocks, target_duration_sec)
        return [track for block in item_blocks for track in block]

    tracks = [track for block in item_blocks for track in block]
    if target_duration_sec:
        total = sum(t["duration"] for t in tracks)
        if total < target_duration_sec and overflow_queues:
            random.Random(f"{week_key}:{station['id']}:backfill").shuffle(overflow_queues)
            while total < target_duration_sec and overflow_queues:
                next_queues = []
                for queue in overflow_queues:
                    if total >= target_duration_sec:
                        break
                    track = queue.popleft()
                    tracks.append(track)
                    total += track["duration"]
                    if queue:
                        next_queues.append(queue)
                overflow_queues = next_queues

    random.Random(f"{week_key}:{station['id']}").shuffle(tracks)
    if target_duration_sec:
        return fit_shuffled_tracks_to_target(tracks, target_duration_sec)
    return tracks


def validate_manifest_data(data, stations, blocklist=None):
    if not isinstance(data, list) or len(data) != len(stations):
        expected_count = len(stations)
        actual_count = len(data) if isinstance(data, list) else type(data).__name__
        raise ValueError(f"Expected {expected_count} stations in manifest, got {actual_count}")

    expected_ids = [st["id"] for st in stations]
    actual_ids = [ch.get("id") if isinstance(ch, dict) else None for ch in data]
    if actual_ids != expected_ids:
        raise ValueError(f"Manifest station IDs {actual_ids} do not match stations.json {expected_ids}")

    required_str_keys = (
        "id",
        "code",
        "name",
        "category",
        "shortCategory",
        "tagline",
        "description",
        "playbackMode",
    )

    for ch in data:
        if not isinstance(ch, dict):
            raise ValueError("Manifest channel entry must be an object")
        for key in required_str_keys:
            val = ch.get(key)
            if not isinstance(val, str) or not val.strip():
                raise ValueError(f"Station '{ch.get('id')}' missing non-empty string '{key}'")

        if ch["playbackMode"] not in VALID_PLAYBACK_MODES:
            raise ValueError(f"Station '{ch['id']}' has invalid playbackMode '{ch['playbackMode']}'")

        total_duration = ch.get("totalDuration")
        if not _is_finite_positive_number(total_duration):
            raise ValueError(f"Station '{ch['id']}' has invalid totalDuration={total_duration}")

        tracks = ch.get("tracks")
        if not isinstance(tracks, list) or not tracks:
            raise ValueError(f"Station '{ch['id']}' has no tracks")

        computed_total = 0.0
        for idx, track in enumerate(tracks, start=1):
            try:
                normalized_track = _validate_track_entry(track, blocklist=blocklist)
            except ValueError as exc:
                raise ValueError(f"Station '{ch['id']}' track #{idx} {exc}") from exc
            computed_total += normalized_track["duration"]

        if abs(computed_total - float(total_duration)) > 0.5:
            raise ValueError(
                f"Station '{ch['id']}' totalDuration ({total_duration}) does not match track sum ({computed_total:.2f})"
            )

    return data


def verify_manifest(
    manifest_path=OUTPUT_PATH,
    stations_path=STATIONS_PATH,
    blocklist_path=BLOCKLIST_PATH,
    stations=None,
):
    resolved_stations = stations if stations is not None else load_and_validate_stations(stations_path)
    blocklist = load_and_validate_blocklist(blocklist_path) if blocklist_path is not None else None
    manifest_path = Path(manifest_path)
    if not manifest_path.exists() or manifest_path.stat().st_size == 0:
        raise ValueError(f"Manifest file is missing or empty: {manifest_path}")

    with open(manifest_path, encoding="utf-8") as fh:
        data = json.load(fh)

    return validate_manifest_data(data, resolved_stations, blocklist=blocklist)


def _load_cached_metadata_map(identifiers, cache_dir=CACHE_DIR):
    """Best-effort read of cached item metadata without issuing network requests."""
    if not cache_dir or not Path(cache_dir).exists():
        return {}
    result = {}
    for ident in identifiers:
        cache_path = _cache_file_for_identifier(ident, Path(cache_dir))
        if not cache_path.exists():
            continue
        try:
            with open(cache_path, encoding="utf-8") as fh:
                payload = json.load(fh)
            if isinstance(payload, dict) and isinstance(payload.get("metadata"), dict):
                result[ident] = payload
        except (OSError, ValueError, TypeError):
            continue
    return result


def format_curation_report(
    channels,
    stations,
    metadata_by_id=None,
    station_stats=None,
    cache_dir=CACHE_DIR,
):
    """Formats a human-readable curation diagnostics report for the built or verified manifest."""
    station_by_id = {st["id"]: st for st in stations}
    all_ids = sorted({
        t["identifier"]
        for ch in channels
        for t in ch.get("tracks", [])
        if t.get("identifier")
    })
    meta_map = dict(metadata_by_id) if metadata_by_id else _load_cached_metadata_map(all_ids, cache_dir)
    stats_map = station_stats or {}

    id_to_stations = {}
    lines = [
        "",
        "=== Curation Diagnostics Report ===",
        f"{'Code':<6} {'Station ID':<26} {'Tracks':>6} {'Items':>5} {'Hours':>6} {'Target':>6} {'MaxSubj':>7}  Notes",
        "-" * 92,
    ]

    short_stations = []
    high_tag_items = []

    for ch in channels:
        st_id = ch["id"]
        st_cfg = station_by_id.get(st_id, {})
        tracks = ch.get("tracks", [])
        unique_ids = sorted({t["identifier"] for t in tracks if t.get("identifier")})
        for ident in unique_ids:
            id_to_stations.setdefault(ident, []).append(ch["code"])

        hours = float(ch.get("totalDuration", 0.0)) / 3600.0
        target_sec = st_cfg.get("target_duration_sec")
        target_str = f"{target_sec / 3600.0:5.1f}h" if target_sec else "   n/a"

        max_subj = 0
        has_subj_data = False
        for ident in unique_ids:
            payload = meta_map.get(ident)
            meta = payload.get("metadata", {}) if isinstance(payload, dict) else {}
            if "subject" in meta:
                has_subj_data = True
                scount = len(normalize_subjects(meta.get("subject")))
                if scount > max_subj:
                    max_subj = scount
                if scount >= TAG_SPAM_WARN_THRESHOLD:
                    high_tag_items.append((ch["code"], ident, scount))

        max_subj_str = str(max_subj) if has_subj_data else "-"
        notes = []
        if target_sec and hours < (target_sec / 3600.0) * SHORT_CYCLE_WARN_RATIO:
            notes.append("SHORT")
            short_stations.append((ch["code"], st_id, hours, target_sec / 3600.0))

        st_stat = stats_map.get(st_id)
        if st_stat:
            if st_stat.get("zero_track_items"):
                notes.append(f"0-track={st_stat['zero_track_items']}")
            if st_stat.get("deduped_items"):
                notes.append(f"deduped={st_stat['deduped_items']}")
            if st_stat.get("refilled_items"):
                notes.append(f"refilled={st_stat['refilled_items']}")
            if st_stat.get("filtered_items"):
                filt_desc = ",".join(f"{k}:{v}" for k, v in sorted(st_stat["filtered_items"].items()))
                notes.append(f"filtered({filt_desc})")

        if has_subj_data and max_subj >= TAG_SPAM_WARN_THRESHOLD:
            notes.append(f"tag-spam>={TAG_SPAM_WARN_THRESHOLD}")

        lines.append(
            f"{ch['code']:<6} {st_id:<26} {len(tracks):>6} {len(unique_ids):>5} "
            f"{hours:>5.1f}h {target_str:>6} {max_subj_str:>7}  {', '.join(notes)}"
        )

        slice_map = st_stat.get("slice_by_id") if st_stat else None
        if slice_map and len(st_cfg.get("queries") or ()) > 1:
            slice_dur = Counter()
            slice_tracks = Counter()
            for tr in tracks:
                lbl = slice_map.get(str(tr.get("identifier", "")).lower(), "other")
                slice_dur[lbl] += float(tr.get("duration", 0.0))
                slice_tracks[lbl] += 1
            if slice_tracks:
                parts = [
                    f"{lbl}={slice_dur[lbl] / 3600.0:.1f}h({slice_tracks[lbl]})"
                    for lbl in sorted(slice_tracks)
                ]
                lines.append(f"       slices: {', '.join(parts)}")

    dupes = sorted(
        ((ident, codes) for ident, codes in id_to_stations.items() if len(codes) > 1),
        key=lambda item: (-len(item[1]), item[0]),
    )
    lines.append("")
    lines.append(
        f"Summary: {len(channels)} stations | {len(short_stations)} short (<{int(SHORT_CYCLE_WARN_RATIO * 100)}% target) "
        f"| {len(dupes)} cross-station duplicate items | {len(high_tag_items)} high-tag items (>={TAG_SPAM_WARN_THRESHOLD} subjects)"
    )

    if dupes:
        lines.append("Cross-station duplicate identifiers:")
        for ident, codes in dupes[:25]:
            lines.append(f"  - {ident}: {', '.join(codes)}")
        if len(dupes) > 25:
            lines.append(f"  ... and {len(dupes) - 25} more")

    if high_tag_items:
        lines.append(f"High-tag items (>={TAG_SPAM_WARN_THRESHOLD} subjects):")
        for code, ident, scount in sorted(high_tag_items, key=lambda x: (-x[2], x[0]))[:20]:
            lines.append(f"  - {code} {ident}: {scount} subjects")
        if len(high_tag_items) > 20:
            lines.append(f"  ... and {len(high_tag_items) - 20} more")

    return "\n".join(lines)


def _fetch_metadata_batch(identifiers, metadata_by_id, cache_dir):
    """Fetches deduplicated metadata for any identifiers not yet in metadata_by_id."""
    to_fetch = sorted({ident for ident in identifiers if ident not in metadata_by_id})
    if not to_fetch:
        return 0, 0

    cache_hits = 0
    network_fetches = 0
    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        future_to_id = {
            pool.submit(fetch_item_metadata, identifier, cache_dir): identifier
            for identifier in to_fetch
        }
        for future in as_completed(future_to_id):
            identifier = future_to_id[future]
            try:
                payload, from_cache = future.result()
                metadata_by_id[identifier] = payload
                if from_cache:
                    cache_hits += 1
                else:
                    network_fetches += 1
            except NETWORK_FETCH_ERRORS as exc:
                print(f"Skipping metadata for {identifier} ({type(exc).__name__}): {exc}")

    return cache_hits, network_fetches


def _count_playable_station_items(station, ids, metadata_by_id, blocklist):
    """Counts how many identifiers in `ids` pass station filters and yield >=1 playable track."""
    playable = 0
    exclude_titles = station.get("exclude_titles") or ()
    for identifier in ids:
        data = metadata_by_id.get(identifier)
        if not data:
            continue
        meta = data.get("metadata") if isinstance(data.get("metadata"), dict) else {}
        allowed, _reason = matches_station_item_filters(identifier, meta, station)
        if not allowed:
            continue
        tracks = extract_item_tracks(
            identifier,
            data,
            min_sec=station["min_sec"],
            max_sec=station["max_sec"],
            blocklist=blocklist,
            exclude_titles=exclude_titles,
        )
        if tracks:
            playable += 1
    return playable


def _deduplicate_cross_station_identifiers(stations, station_identifiers, station_reserves):
    """Claims each Archive.org identifier for the first station in dial order, stripping duplicates from later stations."""
    claimed = set()
    deduped_counts = Counter()

    for st in stations:
        st_id = st["id"]
        primary = station_identifiers.get(st_id, [])
        kept_primary = []
        for ident in primary:
            low = ident.lower()
            if low in claimed:
                deduped_counts[st_id] += 1
                continue
            claimed.add(low)
            kept_primary.append(ident)
        station_identifiers[st_id] = kept_primary

        reserves = station_reserves.get(st_id)
        if reserves:
            station_reserves[st_id] = deque(
                ident for ident in reserves if ident.lower() not in claimed
            )

    return claimed, deduped_counts


def _append_report_summary(summary_path, report_text):
    raw_path = str(summary_path).strip() if summary_path is not None else ""
    if not raw_path:
        return
    path = Path(raw_path)
    path.parent.mkdir(parents=True, exist_ok=True)
    safe_report = report_text.strip().replace("```", "` ` `")
    with open(path, "a", encoding="utf-8") as fh:
        fh.write("\n### Archival Dial Curation Report\n\n```text\n")
        fh.write(safe_report)
        fh.write("\n```\n")


def build_manifest(
    stations_path=STATIONS_PATH,
    blocklist_path=BLOCKLIST_PATH,
    output_path=OUTPUT_PATH,
    cache_dir=CACHE_DIR,
    fallback_url=None,
    week_key=None,
    report=False,
    summary_file=None,
):
    started_at = time.monotonic()
    week_key = week_key or get_iso_week_key()
    parse_iso_week_index(week_key)
    blocklist = load_and_validate_blocklist(blocklist_path)
    stations = load_and_validate_stations(stations_path)
    prune_expired_cache(cache_dir)
    fallback_tracks_by_id = load_fallback_tracks(
        output_path=output_path,
        blocklist=blocklist,
        fallback_url=fallback_url,
    )

    # Phase 1: Resolve primary + reserve Archive.org item identifiers per station in parallel
    station_identifiers = {}
    station_reserves = {}
    station_primary_targets = {}
    station_slice_maps = {}

    def _resolve_with_reserves(st):
        reserves = []
        slice_map = {}
        primary = resolve_station_identifiers(
            st,
            blocklist,
            week_key,
            cache_dir,
            reserve_out=reserves,
            slice_by_id=slice_map,
        )
        return primary, reserves, slice_map

    with ThreadPoolExecutor(max_workers=MAX_WORKERS) as pool:
        future_to_station = {
            pool.submit(_resolve_with_reserves, st): st["id"]
            for st in stations
        }
        for future in as_completed(future_to_station):
            st_id = future_to_station[future]
            try:
                primary, reserves, slice_map = future.result()
                station_identifiers[st_id] = primary
                station_reserves[st_id] = deque(reserves)
                station_primary_targets[st_id] = len(primary)
                station_slice_maps[st_id] = slice_map
            except NETWORK_FETCH_ERRORS as exc:
                print(f"Search failed for station {st_id} ({type(exc).__name__}): {exc}")
                station_identifiers[st_id] = []
                station_reserves[st_id] = deque()
                station_primary_targets[st_id] = 0
                station_slice_maps[st_id] = {}

    # Phase 1b: Claim items dial-wide so the same Archive.org item doesn't air on two stations
    claimed_ids, deduped_counts = _deduplicate_cross_station_identifiers(
        stations,
        station_identifiers,
        station_reserves,
    )

    # Phase 2: Fetch deduplicated item metadata with bounded concurrency + disk cache
    metadata_by_id = {}
    initial_ids = [
        identifier
        for ids in station_identifiers.values()
        for identifier in ids
    ]
    cache_hits, network_fetches = _fetch_metadata_batch(initial_ids, metadata_by_id, cache_dir)

    # Phase 2b: Bounded refill for stations whose primary items yielded 0 playable MP3s or were deduped
    refilled_counts = Counter()
    for _round in range(MAX_REFILL_ROUNDS):
        round_promoted = []
        for st in stations:
            st_id = st["id"]
            target_count = station_primary_targets.get(st_id, 0)
            reserves = station_reserves.get(st_id)
            if target_count <= 0 or not reserves:
                continue
            playable_now = _count_playable_station_items(
                st,
                station_identifiers[st_id],
                metadata_by_id,
                blocklist,
            )
            deficit = target_count - playable_now
            if deficit <= 0:
                continue
            promoted_here = 0
            while reserves and promoted_here < deficit:
                cand = reserves.popleft()
                low = cand.lower()
                if low in claimed_ids:
                    continue
                claimed_ids.add(low)
                station_identifiers[st_id].append(cand)
                round_promoted.append(cand)
                promoted_here += 1
            if promoted_here:
                refilled_counts[st_id] += promoted_here

        if not round_promoted:
            break
        r_hits, r_fetches = _fetch_metadata_batch(round_promoted, metadata_by_id, cache_dir)
        cache_hits += r_hits
        network_fetches += r_fetches

    # Phase 3: Assemble deterministic station schedules in configured order
    channels = []
    fallback_count = 0
    station_stats = {}
    for st in stations:
        ids = station_identifiers.get(st["id"], [])
        st_stat = {"slice_by_id": station_slice_maps.get(st["id"], {})}
        tracks = assemble_station_tracks(
            st,
            ids,
            metadata_by_id,
            blocklist,
            week_key=week_key,
            stats=st_stat,
        )
        if deduped_counts.get(st["id"]):
            st_stat["deduped_items"] = deduped_counts[st["id"]]
        if refilled_counts.get(st["id"]):
            st_stat["refilled_items"] = refilled_counts[st["id"]]
        station_stats[st["id"]] = st_stat

        if not tracks:
            prior_tracks = fallback_tracks_by_id.get(st["id"])
            if prior_tracks:
                tracks = prior_tracks
                fallback_count += 1
                print(
                    f"Fallback: preserved {len(tracks)} last-known-good tracks "
                    f"for {st['code']} ({st['id']})"
                )
            else:
                print(f"Warning: station {st['code']} ({st['id']}) produced 0 playable tracks")
                continue

        total_duration = round(sum(t["duration"] for t in tracks), 2)
        channels.append({
            "id": st["id"],
            "code": st["code"],
            "name": st["name"],
            "category": st["category"],
            "shortCategory": st["short_category"],
            "tagline": st["tagline"],
            "description": st["description"],
            "playbackMode": st["playback_mode"],
            "totalDuration": total_duration,
            "tracks": tracks,
        })

    if not channels:
        raise RuntimeError("No stations produced playable tracks; refusing to overwrite manifest.")

    validate_manifest_data(channels, stations, blocklist=blocklist)
    write_json_atomic(output_path, channels, mode=0o644)
    elapsed = time.monotonic() - started_at
    fallback_note = f", {fallback_count} fallback" if fallback_count else ""
    print(
        f"Built {len(channels)}/{len(stations)} stations (week={week_key}) -> {output_path} "
        f"in {elapsed:.1f}s (metadata: {cache_hits} cached, {network_fetches} fetched{fallback_note})"
    )
    if report or summary_file:
        report_text = format_curation_report(
            channels,
            stations,
            metadata_by_id=metadata_by_id,
            station_stats=station_stats,
            cache_dir=cache_dir,
        )
        if report:
            print(report_text)
        if summary_file:
            _append_report_summary(summary_file, report_text)


def main(argv=None):
    parser = argparse.ArgumentParser(description="Build or verify Archival Dial station manifest.")
    parser.add_argument(
        "--verify",
        action="store_true",
        help="Verify existing manifest schema and Archive.org URLs without crawling.",
    )
    parser.add_argument(
        "--report",
        action="store_true",
        help="Print curation diagnostics (cycle lengths, 0-track drops, tag-spam, cross-station duplicates).",
    )
    parser.add_argument(
        "--summary-file",
        default=None,
        help="Optional Markdown file path (e.g. $GITHUB_STEP_SUMMARY) to append the curation report.",
    )
    parser.add_argument(
        "--check-urls",
        action="store_true",
        help="With --verify, spot-check live Archive.org stream URLs via HTTPS HEAD.",
    )
    parser.add_argument(
        "--fallback-url",
        default=None,
        help="Optional deployed channels.json HTTPS URL to preserve last-known-good stations on API failure.",
    )
    parser.add_argument(
        "--week",
        default=None,
        help="Optional ISO year-week seed (YYYY-Www, e.g. 2026-W52) for deterministic weekly rotation.",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=OUTPUT_PATH,
        help="Path to channels.json manifest.",
    )
    parser.add_argument(
        "--stations",
        type=Path,
        default=STATIONS_PATH,
        help="Path to declarative stations.json.",
    )
    parser.add_argument(
        "--blocklist",
        type=Path,
        default=BLOCKLIST_PATH,
        help="Path to owner-reviewed blocklist.json.",
    )
    args = parser.parse_args(argv)

    if args.verify:
        stations = load_and_validate_stations(args.stations)
        data = verify_manifest(
            manifest_path=args.output,
            stations_path=args.stations,
            blocklist_path=args.blocklist,
            stations=stations,
        )
        total_tracks = sum(len(ch["tracks"]) for ch in data)
        print(f"Verified {len(data)} stations ({total_tracks} tracks) in {args.output}")
        if args.report or args.summary_file:
            report_text = format_curation_report(data, stations)
            if args.report:
                print(report_text)
            if args.summary_file:
                _append_report_summary(args.summary_file, report_text)
        if args.check_urls:
            failures = check_manifest_urls(data, sample_per_station=1)
            if failures:
                raise RuntimeError("URL health check failed:\n  " + "\n  ".join(failures))
            print(f"URL health check passed for {len(data)} sampled station streams.")
        return

    build_manifest(
        stations_path=args.stations,
        blocklist_path=args.blocklist,
        output_path=args.output,
        fallback_url=args.fallback_url,
        week_key=args.week,
        report=args.report,
        summary_file=args.summary_file,
    )


if __name__ == "__main__":
    main()
