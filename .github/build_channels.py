import json
import os
from pathlib import Path, PurePosixPath
import random
import re
import tempfile
import urllib.parse
import urllib.request

REPO_ROOT = Path(__file__).resolve().parent.parent
OUTPUT_PATH = REPO_ROOT / "public" / "channels.json"
USER_AGENT = "ArchiveDial/1.0 (+https://archive.org)"
REQUEST_TIMEOUT_SEC = 20
MAX_RESPONSE_BYTES = 10 * 1024 * 1024  # 10 MB safety cap per API response

DERIVATIVE_SUFFIX_RE = re.compile(r"_(?:vbr|\d+kb(?:ps)?)$", re.IGNORECASE)
LEADING_TRACK_NUM_RE = re.compile(r"^\s*\d{1,3}\s*[-._)\]]+\s*(?=[A-Za-z])")

STATIONS = [
    {
        "id": "noir_mystery",
        "name": "CH 01 — Late Night Noir & Mystery",
        "category": "Old Time Radio & Drama",
        "query": 'collection:oldtimeradio AND (subject:"mystery" OR subject:"detective")',
        "max_items": 15,
        "max_tracks_per_item": 2,
        "min_sec": 300,   # At least 5 mins (skip intros/promos)
        "max_sec": 2400,  # Under 40 mins
    },
    {
        "id": "ambient_netlabels",
        "name": "CH 02 — Underground Ambient (Netlabels)",
        "category": "Archival & Underground Music",
        "query": 'collection:netlabels AND subject:"ambient"',
        "max_items": 25,
        "max_tracks_per_item": 2,
        "min_sec": 120,
        "max_sec": 900,
    },
    {
        "id": "1930s_jazz",
        "name": "CH 03 — 1930s Jazz & Swing",
        "category": "Archival & Underground Music",
        "query": 'mediatype:audio AND subject:"jazz" AND date:[1930 TO 1939]',
        "max_items": 30,
        "max_tracks_per_item": 1,
        "min_sec": 90,
        "max_sec": 480,
    },
]


def fetch_json(url):
    req = urllib.request.Request(url, headers={"User-Agent": USER_AGENT})
    with urllib.request.urlopen(req, timeout=REQUEST_TIMEOUT_SEC) as resp:
        raw = resp.read(MAX_RESPONSE_BYTES + 1)
        if len(raw) > MAX_RESPONSE_BYTES:
            raise ValueError(f"Response exceeded {MAX_RESPONSE_BYTES} bytes: {url}")
        return json.loads(raw.decode("utf-8"))


def search_archive(query, rows=20):
    """Returns a list of Archive.org identifiers matching a Lucene query."""
    effective_query = query
    if "samples_only" not in effective_query:
        effective_query = f"({effective_query}) AND -collection:samples_only"

    params = urllib.parse.urlencode({
        "q": effective_query,
        "fl[]": "identifier",
        "sort[]": "downloads desc",  # Prioritize well-seeded, popular items
        "rows": rows,
        "output": "json",
    })
    url = f"https://archive.org/advancedsearch.php?{params}"
    data = fetch_json(url)
    return [
        doc["identifier"]
        for doc in data.get("response", {}).get("docs", [])
        if isinstance(doc.get("identifier"), str) and doc["identifier"].strip()
    ]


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


def extract_item_tracks(identifier, data, min_sec, max_sec):
    safe_id = urllib.parse.quote(str(identifier).strip(), safe="")
    files = data.get("files", [])
    files_by_name = {f.get("name"): f for f in files if f.get("name")}
    item_creator = normalize_creator(data.get("metadata", {}).get("creator"))

    # Group derivative/original MP3s so each underlying recording appears once
    best_mp3_by_key = {}
    for f in files:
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

    item_tracks = []
    for _, duration, f in best_mp3_by_key.values():
        name = f["name"].lstrip("/")
        orig = files_by_name.get(f.get("original", ""), {})

        raw_title = (f.get("title") or orig.get("title") or "").strip()
        title = raw_title if raw_title else clean_title_from_filename(name)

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
            "source": f"https://archive.org/details/{safe_id}",
            "url": f"https://archive.org/download/{safe_id}/{urllib.parse.quote(name)}",
            "duration": round(duration, 2),
        })

    return item_tracks


def write_json_atomic(output_path, payload):
    output_path.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(
        dir=output_path.parent,
        prefix=".channels.",
        suffix=".tmp",
    )
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as tmp_file:
            json.dump(payload, tmp_file, indent=2)
            tmp_file.write("\n")
        os.replace(tmp_name, output_path)
    except Exception:
        if os.path.exists(tmp_name):
            os.unlink(tmp_name)
        raise


def build_manifest(output_path=OUTPUT_PATH):
    channels = []

    for st in STATIONS:
        identifiers = search_archive(st["query"], rows=st["max_items"])
        tracks = []

        for identifier in identifiers:
            safe_id = urllib.parse.quote(str(identifier).strip(), safe="")
            meta_url = f"https://archive.org/metadata/{safe_id}"
            try:
                data = fetch_json(meta_url)
            except Exception as exc:
                print(f"Skipping {identifier}: {exc}")
                continue

            item_tracks = extract_item_tracks(
                identifier,
                data,
                min_sec=st["min_sec"],
                max_sec=st["max_sec"],
            )

            # Cap tracks per item so one massive album doesn't dominate the station
            random.Random(identifier).shuffle(item_tracks)
            tracks.extend(item_tracks[: st["max_tracks_per_item"]])

        if tracks:
            # Deterministic shuffle so every rebuild with the same items stays in sync
            random.Random(st["id"]).shuffle(tracks)
            channels.append({
                "id": st["id"],
                "name": st["name"],
                "category": st.get("category", "General"),
                "totalDuration": round(sum(t["duration"] for t in tracks), 2),
                "tracks": tracks,
            })

    write_json_atomic(output_path, channels)
    print(f"Built {len(channels)} stations -> {output_path}")


if __name__ == "__main__":
    build_manifest()
