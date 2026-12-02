"""
Scan a folder of photos and write the CSVs that neo4j_scripts/load.cypher loads.

Scan (from the project root):
    .venv\\Scripts\\python scan_photos.py --db test|real --source <folder> --out <folder> --location-name "<name>"
                                         [--location-type "<type>"] [--source-ref "<kind:id:folder>"]
                                         [--scope <folder inside --source>]
Verify a scan before loading it (no database needed):
    .venv\\Scripts\\python scan_photos.py --verify --out <folder>

--source is always the root of the storage location. --scope limits the walk to one folder inside it
(with subfolders); paths stay relative to --source, so file_ids are the same as in a whole scan.

--db is the database the scan will be loaded into. Before scanning, the scanner reads its
StorageLocation nodes for the location-name check (ADR 0010, 0020); if it cannot be reached,
nothing is written.

Privacy: the terminal shows counts and file names of the CSVs only. Per-file details go to
<out>/scan_errors.log, with paths relative to --source. Absolute paths are never written.

Decisions: docs/adr/0004, 0006, 0010, 0011, 0012, 0019, 0020.
"""

import argparse
import csv
import hashlib
import json
import math
import os
import re
import secrets
import shutil
import sys
from datetime import datetime, timezone
from pathlib import Path

from PIL import ExifTags, Image
from pillow_heif import register_heif_opener

# Pillow can't open HEIC/HEIF (the iPhone photo format) by itself. This plugin adds that,
# so EXIF date and GPS are read from HEIC files too instead of being left empty.
register_heif_opener()

IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".tif", ".tiff", ".heic", ".heif"}
CHUNK_SIZE = 1024 * 1024  # 1 MB

# Scan-owned CSVs: rewritten on every scan, every row carries the scan_id (ADR 0012).
SCAN_CSVS = {
    "files.csv": ["file_id", "path", "file_name", "sha256", "size_bytes", "date_time_created", "scan_id"],
    "photos.csv": ["photo_id", "datetime_taken", "latitude", "longitude", "scan_id"],
    "storage_locations.csv": ["storage_id", "storage_location_name", "storage_location_type",
                              "source_ref", "scan_scope", "scan_date", "scan_id"],
    "file_of.csv": ["file_id", "photo_id", "scan_id"],
    "stored_on.csv": ["file_id", "storage_id", "last_date_verified", "scan_id"],
}

# Hand-made CSVs: created header-only if missing, never overwritten.
# Not here: persons, faces, detected_in, of_person. Persons and Faces live in the graph
# (tools/tag_photos.py) and load.cypher does not read them (ADR 0016).
HAND_MADE_CSVS = {
    "events.csv": ["event_id", "event_name", "description"],
    "alerts.csv": ["alert_id", "severity", "acknowledged", "trigger_date"],
    "suggestions.csv": ["suggestion_id", "created_date", "text", "suggestion_type", "status"],
    "shared_with.csv": ["photo_id", "person_id", "read_only", "sharing_date"],
    "part_of.csv": ["photo_id", "event_id"],
    "capacity_alert.csv": ["storage_id", "alert_id"],
    "triggered_by.csv": ["alert_id", "file_id"],
    "suggestion_for.csv": ["suggestion_id", "photo_id"],
    "referenced_in.csv": ["suggestion_id", "file_id"],
}

WHOLE = "."  # scope of a scan of the whole location (ADR 0019)
READ_LOCATIONS = Path(__file__).resolve().parent / "neo4j_scripts" / "scan_photos" / "read_locations.cypher"
MANIFEST = "scan_manifest.json"
LOG = "scan_errors.log"
TMP_DIR = ".tmp"


# ---------------------------------------------------------------------------
# IDs
# ---------------------------------------------------------------------------
def new_scan_id(now_utc):
    """'20261129T143000Z-3f9a': UTC time + 4 random hex characters."""
    return f"{now_utc:%Y%m%dT%H%M%SZ}-{secrets.token_hex(2)}"


def slugify(name):
    """'Backup Drive' -> 'backup-drive' (storage_id, ADR 0004)."""
    slug = re.sub(r"[^a-z0-9]+", "-", name.strip().lower()).strip("-")
    if not slug:
        raise ValueError("--location-name must contain at least one letter or digit")
    return slug


def sha256_text(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


def sha256_of(path):
    """SHA-256 of a file's content, read in 1 MB chunks."""
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(CHUNK_SIZE):
            h.update(chunk)
    return h.hexdigest()


def make_file_id(storage_id, rel_path):
    """ADR 0006: SHA-256 of 'storage_id/relative/path'."""
    return sha256_text(f"{storage_id}/{rel_path}")


# ---------------------------------------------------------------------------
# source_ref (ADR 0010)
# ---------------------------------------------------------------------------
def detect_source_ref(source):
    """'vol:<volume serial>:<folder>' for a Windows drive, or '' if it can't be detected."""
    if os.name != "nt":
        return ""
    import ctypes

    drive, rest = os.path.splitdrive(str(source.resolve()))
    if not drive:
        return ""
    serial = ctypes.c_uint32()
    ok = ctypes.windll.kernel32.GetVolumeInformationW(
        ctypes.c_wchar_p(drive + "\\"), None, 0, ctypes.byref(serial), None, None, None, 0)
    if not ok:
        return ""
    value = serial.value
    folder = rest.replace("\\", "/") or "/"
    return f"vol:{value >> 16:04X}-{value & 0xFFFF:04X}:{folder}"


def read_graph_locations(db):
    """All StorageLocations in the graph of --db: [{storage_id, name, source_ref}] (ADR 0020).
    Raises ConnectionError (or ValueError for .env problems) with a message without paths."""
    from graph_db import connect, run_read  # here, so --verify works without the driver or a database

    query = READ_LOCATIONS.read_text(encoding="utf-8")
    driver = connect(db)
    try:
        return run_read(driver, query)
    finally:
        driver.close()


def check_source_ref(locations, storage_id, name, source_ref):
    """Compare with the StorageLocations in the graph. Return warning texts (location names only, never paths)."""
    warnings = []
    if not source_ref:
        warnings.append("source_ref could not be detected; pass --source-ref to enable the "
                        "location-name check (ADR 0010).")
        return warnings
    for loc in locations:
        known_ref = loc.get("source_ref") or ""
        if loc["storage_id"] == storage_id:
            if known_ref and known_ref != source_ref:
                warnings.append(f"location '{name}' is in the graph with a different source "
                                f"(source_ref changed). Is this really the same drive/folder?")
        elif known_ref == source_ref:
            warnings.append(f"this source is in the graph as '{loc['name']}'. "
                            f"Using a new name creates a second set of Files.")
    return warnings


# ---------------------------------------------------------------------------
# Scope (ADR 0019)
# ---------------------------------------------------------------------------
def resolve_scope(source, scope):
    """--scope -> its path relative to --source ('2021/summer'), or WHOLE ('.') for no --scope or
    --scope = --source. Raises ValueError (message without paths) if it is not a folder inside --source.
    Both are resolved first (real case, no '..', links followed), so a scope typed with other capitals works:
    https://docs.python.org/3/library/pathlib.html#pathlib.Path.resolve"""
    if scope is None:
        return WHOLE
    scope_path = Path(scope)
    if not scope_path.is_dir():
        raise ValueError("--scope is not a folder.")
    try:
        rel = scope_path.resolve().relative_to(source.resolve())
    except ValueError:
        raise ValueError("--scope is not inside --source.") from None
    return rel.as_posix() if rel.parts else WHOLE


def scope_is_valid(scope):
    """For --verify: WHOLE, or a relative path with '/' and no empty, '.' or '..' parts."""
    if scope == WHOLE:
        return True
    if not isinstance(scope, str) or not scope or "\\" in scope or scope.startswith("/") or ":" in scope:
        return False
    return all(part not in ("", ".", "..") for part in scope.split("/"))


def scope_label(scope):
    """Terminal text for a scope: never the path itself (privacy)."""
    return "whole location" if scope == WHOLE else "one folder"


# ---------------------------------------------------------------------------
# Files and EXIF
# ---------------------------------------------------------------------------
def find_images(source, scope=WHOLE):
    """All image files under source/scope (any extension case), sorted by path relative to source."""
    found = []
    start = source if scope == WHOLE else source / scope
    for dirpath, _dirnames, filenames in os.walk(start):
        for fn in filenames:
            if Path(fn).suffix.lower() in IMAGE_EXTENSIONS:
                found.append(Path(dirpath) / fn)
    return sorted(found, key=lambda p: p.relative_to(source).as_posix().lower())


def created_time(path):
    """File system creation time, ISO 8601 with local offset (st_birthtime: Python 3.12+ on Windows)."""
    st = path.stat()
    ts = getattr(st, "st_birthtime", st.st_ctime)
    return datetime.fromtimestamp(ts).astimezone().isoformat(timespec="seconds")


def _clean(value):
    if isinstance(value, bytes):
        value = value.decode("ascii", errors="ignore")
    return str(value).strip().strip("\x00").strip() if value is not None else ""


def exif_datetime_to_iso(value, offset=""):
    """'2019:07:14 10:30:00' (+ '+02:00') -> '2019-07-14T10:30:00+02:00'. '' if missing/invalid."""
    value = _clean(value)
    if not value:
        return ""
    try:
        dt = datetime.strptime(value, "%Y:%m:%d %H:%M:%S")
    except ValueError:
        return ""
    iso = dt.isoformat()
    offset = _clean(offset)
    if re.fullmatch(r"[+-]\d{2}:\d{2}", offset):
        iso += offset
    return iso


def gps_to_decimal(dms, ref, limit):
    """(deg, min, sec) + 'N'/'S'/'E'/'W' -> decimal degrees (6 places), negative for S/W.
    Returns None if missing or invalid."""
    try:
        d, m, s = (float(v) for v in dms)
    except (TypeError, ValueError, ZeroDivisionError):
        return None
    if not all(math.isfinite(v) for v in (d, m, s)):
        return None
    value = d + m / 60 + s / 3600
    if _clean(ref).upper() in ("S", "W"):
        value = -value
    if abs(value) > limit:
        return None
    return round(value, 6)


def read_exif(path):
    """Return (datetime_taken, latitude, longitude, problem). Missing values are ''.
    'problem' is a short text if the file could not be read as an image, else ''."""
    try:
        with Image.open(path) as img:
            exif = img.getexif()
    except Exception as e:  # unreadable image (e.g. HEIC without a plugin): keep File + Photo rows
        return "", "", "", f"cannot read image ({type(e).__name__})"

    exif_ifd = exif.get_ifd(ExifTags.IFD.Exif)
    taken = exif_datetime_to_iso(exif_ifd.get(ExifTags.Base.DateTimeOriginal),
                                 exif_ifd.get(ExifTags.Base.OffsetTimeOriginal))
    if not taken:
        taken = exif_datetime_to_iso(exif_ifd.get(ExifTags.Base.DateTimeDigitized),
                                     exif_ifd.get(ExifTags.Base.OffsetTimeDigitized))

    gps = exif.get_ifd(ExifTags.IFD.GPSInfo)
    lat = lon = None
    if ExifTags.GPS.GPSLatitude in gps and ExifTags.GPS.GPSLongitude in gps:
        lat = gps_to_decimal(gps[ExifTags.GPS.GPSLatitude], gps.get(ExifTags.GPS.GPSLatitudeRef), 90)
        lon = gps_to_decimal(gps[ExifTags.GPS.GPSLongitude], gps.get(ExifTags.GPS.GPSLongitudeRef), 180)
        if lat is None or lon is None:
            lat = lon = None
    return taken, "" if lat is None else lat, "" if lon is None else lon, ""


# ---------------------------------------------------------------------------
# Output
# ---------------------------------------------------------------------------
def write_csv(path, header, rows):
    with open(path, "w", newline="", encoding="utf-8") as f:
        writer = csv.DictWriter(f, fieldnames=header)
        writer.writeheader()
        writer.writerows(rows)


def ensure_header_only(path, header):
    """Create a header-only CSV if missing. Never touches an existing file. Returns True if created."""
    if path.exists():
        return False
    write_csv(path, header, [])
    return True


def count_rows(path):
    with open(path, newline="", encoding="utf-8") as f:
        return sum(1 for _ in csv.DictReader(f))


# ---------------------------------------------------------------------------
# Scan
# ---------------------------------------------------------------------------
def scan(args):
    source = Path(args.source)
    out = Path(args.out)
    if not source.is_dir():
        print("ERROR: --source is not a folder.", file=sys.stderr)
        return 2
    try:
        storage_id = slugify(args.location_name)
        scope = resolve_scope(source, args.scope)
    except ValueError as e:
        print(f"ERROR: {e}", file=sys.stderr)
        return 2
    try:  # before anything is written: no graph, no scan (ADR 0020)
        graph_locations = read_graph_locations(args.db)
    except (ConnectionError, ValueError) as e:
        print(f"ERROR: {e}. Nothing was scanned or written.", file=sys.stderr)
        return 2
    out.mkdir(parents=True, exist_ok=True)

    started_utc = datetime.now(timezone.utc)
    scan_id = new_scan_id(started_utc)
    scan_time = started_utc.astimezone().isoformat(timespec="seconds")
    source_ref = args.source_ref if args.source_ref is not None else detect_source_ref(source)

    warnings = check_source_ref(graph_locations, storage_id, args.location_name, source_ref)
    log_lines = [f"scan_id {scan_id}  location {storage_id}  scope {scope}  started {scan_time}"]
    log_lines += [f"WARNING {w}" for w in warnings]

    files, photos, file_of, stored_on = [], {}, [], []
    errors = unreadable = 0
    for path in find_images(source, scope):
        rel = path.relative_to(source).as_posix()
        try:
            digest = sha256_of(path)
            size = path.stat().st_size
            created = created_time(path)
        except OSError as e:
            errors += 1
            log_lines.append(f"ERROR {rel}: cannot read file ({type(e).__name__})")
            continue
        file_id = make_file_id(storage_id, rel)
        files.append({"file_id": file_id, "path": rel, "file_name": path.name, "sha256": digest,
                      "size_bytes": size, "date_time_created": created, "scan_id": scan_id})
        file_of.append({"file_id": file_id, "photo_id": digest, "scan_id": scan_id})
        stored_on.append({"file_id": file_id, "storage_id": storage_id,
                          "last_date_verified": scan_time, "scan_id": scan_id})
        if digest not in photos:  # each Photo once; exact copies share the same EXIF
            taken, lat, lon, problem = read_exif(path)
            if problem:
                unreadable += 1
                log_lines.append(f"NOTE {rel}: {problem}; EXIF fields left empty")
            photos[digest] = {"photo_id": digest, "datetime_taken": taken, "latitude": lat,
                              "longitude": lon, "scan_id": scan_id}

    locations = [{"storage_id": storage_id, "storage_location_name": args.location_name,
                  "storage_location_type": args.location_type, "source_ref": source_ref,
                  "scan_scope": scope, "scan_date": scan_time, "scan_id": scan_id}]
    rows = {"files.csv": files, "photos.csv": list(photos.values()),
            "storage_locations.csv": locations, "file_of.csv": file_of, "stored_on.csv": stored_on}

    # Safe write order (ADR 0012): everything to .tmp/, then move into place, manifest last.
    tmp = out / TMP_DIR
    if tmp.exists():
        shutil.rmtree(tmp)
    tmp.mkdir()
    for name, header in SCAN_CSVS.items():
        write_csv(tmp / name, header, rows[name])
    manifest = {
        "scan_id": scan_id,
        "storage_id": storage_id,
        "scope": scope,
        "started": scan_time,
        "finished": datetime.now(timezone.utc).astimezone().isoformat(timespec="seconds"),
        "csv": {name: {"rows": len(rows[name]), "sha256": sha256_of(tmp / name)} for name in SCAN_CSVS},
    }
    (tmp / MANIFEST).write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")

    (out / MANIFEST).unlink(missing_ok=True)  # no manifest = run not complete
    for name in SCAN_CSVS:
        os.replace(tmp / name, out / name)
    os.replace(tmp / MANIFEST, out / MANIFEST)
    shutil.rmtree(tmp)

    created = [n for n, h in HAND_MADE_CSVS.items() if ensure_header_only(out / n, h)]

    log_lines.append(f"files {len(files)}  photos {len(photos)}  errors {errors}  "
                     f"unreadable images {unreadable}  warnings {len(warnings)}")
    (out / LOG).write_text("\n".join(log_lines) + "\n", encoding="utf-8")

    for w in warnings:
        print(f"WARNING: {w}")
    print(f"Scan {scan_id} ({scope_label(scope)}): {len(files)} files, {len(photos)} photos, {errors} errors, "
          f"{unreadable} unreadable images, {len(warnings)} warnings.")
    if created:
        print(f"Created {len(created)} empty hand-made CSV(s).")
    print(f"Details: {out / LOG}")
    return 1 if errors else 0


# ---------------------------------------------------------------------------
# Verify (ADR 0012)
# ---------------------------------------------------------------------------
def verify(out):
    """Check that the scan-owned CSVs belong to one complete run. Prints file names and counts only."""
    problems = []
    manifest_path = out / MANIFEST
    if not manifest_path.exists():
        print(f"FAILED: {MANIFEST} missing (scan not complete or never run).")
        return 1
    manifest = json.loads(manifest_path.read_text(encoding="utf-8"))
    scan_id = manifest.get("scan_id")
    scope = manifest.get("scope", WHOLE)  # manifests written before ADR 0019 have no scope
    if not scope_is_valid(scope):
        problems.append(f"{MANIFEST}: scope is not '.' or a relative folder path")

    for name in SCAN_CSVS:
        path = out / name
        expected = manifest.get("csv", {}).get(name)
        if not path.exists():
            problems.append(f"{name}: missing")
            continue
        if expected is None:
            problems.append(f"{name}: not listed in manifest")
            continue
        if sha256_of(path) != expected["sha256"]:
            problems.append(f"{name}: content differs from manifest (edited or from another run)")
        with open(path, newline="", encoding="utf-8") as f:
            reader = csv.DictReader(f)
            if reader.fieldnames != SCAN_CSVS[name]:
                problems.append(f"{name}: unexpected columns")
                continue
            ids = [row["scan_id"] for row in reader]
        if len(ids) != expected["rows"]:
            problems.append(f"{name}: {len(ids)} rows, manifest says {expected['rows']}")
        other = sum(1 for i in ids if i != scan_id)
        if other:
            problems.append(f"{name}: {other} row(s) with a different scan_id")

    for name in HAND_MADE_CSVS:
        if not (out / name).exists():
            problems.append(f"{name}: missing (the load needs it, even header-only)")
    if (out / TMP_DIR).exists():
        problems.append(f"{TMP_DIR}/ exists: a previous scan did not finish")

    if problems:
        print(f"FAILED for scan {scan_id}:")
        for p in problems:
            print(f"  - {p}")
        return 1
    counts = ", ".join(f"{n} {manifest['csv'][n]['rows']}" for n in SCAN_CSVS)
    print(f"OK: scan {scan_id} ({manifest.get('storage_id')}, {scope_label(scope)}) is complete. "
          f"Rows: {counts}.")
    return 0


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def parse_args(argv):
    p = argparse.ArgumentParser(description="Scan photos into CSVs for load.cypher, or verify a scan.")
    p.add_argument("--out", required=True, help="output folder for the CSVs (e.g. data\\test)")
    p.add_argument("--verify", action="store_true", help="only verify the scan in --out")
    p.add_argument("--source", help="folder to scan")
    p.add_argument("--location-name", help="name of this storage location (gives storage_id)")
    p.add_argument("--location-type", default="", help='e.g. "local disk", "external drive"')
    p.add_argument("--source-ref", default=None,
                   help='override the detected source_ref, e.g. "test:fixtures" (ADR 0010)')
    p.add_argument("--db", choices=["test", "real"],
                   help="database this scan will be loaded into; its StorageLocations are read for the "
                        "location-name check (ADR 0020)")
    p.add_argument("--scope", default=None,
                   help="scan only this folder inside --source (with subfolders); paths stay "
                        "relative to --source (ADR 0019)")
    args = p.parse_args(argv)
    if not args.verify and (not args.db or not args.source or not args.location_name):
        p.error("--db, --source and --location-name are required (unless --verify)")
    return args


def main(argv=None):
    args = parse_args(argv)
    if args.verify:
        return verify(Path(args.out))
    return scan(args)


if __name__ == "__main__":
    sys.exit(main())
