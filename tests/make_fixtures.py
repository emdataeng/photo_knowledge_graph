"""
Generate synthetic test photos in tests/fixtures/ and write tests/fixtures/expected.json.

Run from the project root:
    .venv\\Scripts\\python tests\\make_fixtures.py

Every image is drawn by this script (gradients + shapes + a label) and carries FAKE
EXIF data. Nothing here comes from real photos.

Pillow EXIF docs: https://pillow.readthedocs.io/en/stable/reference/ExifTags.html
"""

import hashlib
import json
import shutil
from pathlib import Path

from PIL import ExifTags, Image, ImageDraw, ImageFont
from PIL.TiffImagePlugin import IFDRational
from pillow_heif import register_heif_opener

register_heif_opener()  # lets Pillow write and read the .heic fixture (ADR 0013)

FIXTURES = Path(__file__).parent / "fixtures"

# ---------------------------------------------------------------------------
# Test cases. GPS is given the way cameras store it: degrees, minutes, seconds + N/S/E/W.
# ---------------------------------------------------------------------------
ORIGINALS = [
    {
        "path": "beach_2019.jpg",
        "case": "normal: EXIF date + GPS (north/east)",
        "colors": ((255, 200, 120), (40, 120, 200)),
        "taken": "2019:07:14 10:30:00",
        "gps": ((41, 23, 2.40), "N", (2, 10, 26.40), "E"),  # Barcelona
    },
    {
        "path": "mountain_2020.jpg",
        "case": "normal: EXIF date + GPS (north/east)",
        "colors": ((230, 240, 255), (60, 90, 60)),
        "taken": "2020:02:01 09:15:00",
        "gps": ((45, 58, 35.00), "N", (7, 39, 31.00), "E"),  # Swiss Alps
    },
    {
        "path": "city_2021.jpg",
        "case": "normal: original of the re-saved copy",
        "colors": ((200, 200, 210), (90, 60, 120)),
        "taken": "2021:05:20 18:00:00",
        "gps": ((48, 51, 29.60), "N", (2, 17, 40.20), "E"),  # Paris
    },
    {
        "path": "party_2022.jpg",
        "case": "EXIF date present, GPS missing",
        "colors": ((20, 20, 60), (220, 40, 140)),
        "taken": "2022:12:31 23:45:00",
        "gps": None,
    },
    {
        "path": "family_2023.jpg",
        "case": "GPS south/west: latitude and longitude must be negative",
        "colors": ((250, 230, 150), (200, 90, 50)),
        "taken": "2023:08:10 14:00:00",
        "gps": ((34, 36, 13.00), "S", (58, 22, 54.00), "W"),  # Buenos Aires
    },
    {
        "path": "phone_2024.heic",
        "case": "HEIC (iPhone format): EXIF date + GPS read via pillow-heif",
        "colors": ((170, 220, 250), (30, 70, 110)),
        "taken": "2024:04:05 16:20:00",
        "gps": ((51, 30, 2.00), "N", (0, 7, 40.00), "W"),  # London
    },
    {
        "path": "no_exif.jpg",
        "case": "no EXIF at all: datetime_taken, latitude, longitude empty",
        "colors": ((180, 180, 180), (40, 40, 40)),
        "taken": None,
        "gps": None,
    },
]

RESAVED = {
    "path": "city_2021_resaved.jpg",
    "source": "city_2021.jpg",
    "case": "re-saved copy: same picture + EXIF, different bytes -> different Photo",
    "quality": 70,
}

DUPLICATE = {
    "path": "backup/beach_2019.jpg",
    "source": "beach_2019.jpg",
    "case": "exact duplicate in a subfolder: same sha256 -> same Photo, two Files",
}


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------
def draw_picture(label, top_color, bottom_color, size=(640, 480)):
    """Vertical colour gradient with a circle, a rectangle and a text label."""
    w, h = size
    img = Image.new("RGB", size)
    draw = ImageDraw.Draw(img)
    for y in range(h):
        t = y / (h - 1)
        color = tuple(round(a + (b - a) * t) for a, b in zip(top_color, bottom_color))
        draw.line([(0, y), (w, y)], fill=color)
    draw.ellipse([w * 0.60, h * 0.10, w * 0.85, h * 0.43], fill=bottom_color, outline="white", width=4)
    draw.rectangle([w * 0.10, h * 0.60, w * 0.40, h * 0.85], fill=top_color, outline="black", width=4)
    font = ImageFont.load_default(size=32)
    draw.text((20, 20), label, fill="white", font=font, stroke_width=2, stroke_fill="black")
    return img


def to_rational(value):
    """EXIF stores numbers as fractions; keep 2 decimals for seconds."""
    return IFDRational(round(value * 100), 100)


def build_exif(taken, gps):
    exif = Image.Exif()
    exif[ExifTags.Base.Make] = "FixtureCam"
    exif[ExifTags.Base.Model] = "FC-1 (synthetic)"
    if taken:
        exif[ExifTags.Base.DateTime] = taken
        exif.get_ifd(ExifTags.IFD.Exif)[ExifTags.Base.DateTimeOriginal] = taken
    if gps:
        lat, lat_ref, lon, lon_ref = gps
        gps_ifd = exif.get_ifd(ExifTags.IFD.GPSInfo)
        gps_ifd[ExifTags.GPS.GPSLatitudeRef] = lat_ref
        gps_ifd[ExifTags.GPS.GPSLatitude] = tuple(to_rational(v) for v in lat)
        gps_ifd[ExifTags.GPS.GPSLongitudeRef] = lon_ref
        gps_ifd[ExifTags.GPS.GPSLongitude] = tuple(to_rational(v) for v in lon)
    return exif


def dms_to_decimal(dms, ref):
    d, m, s = (float(v) for v in dms)
    value = d + m / 60 + s / 3600
    return round(-value if ref in ("S", "W") else value, 6)


def exif_to_iso(taken):
    """'2019:07:14 10:30:00' -> '2019-07-14T10:30:00' (ISO 8601)."""
    if not taken:
        return None
    date, time = taken.split(" ")
    return date.replace(":", "-") + "T" + time


def sha256_of(path):
    return hashlib.sha256(path.read_bytes()).hexdigest()


def read_back(path):
    """Read EXIF from the written file (independent of the data above)."""
    with Image.open(path) as img:
        exif = img.getexif()
    taken = exif.get_ifd(ExifTags.IFD.Exif).get(ExifTags.Base.DateTimeOriginal)
    gps = exif.get_ifd(ExifTags.IFD.GPSInfo)
    lat = lon = None
    if ExifTags.GPS.GPSLatitude in gps:
        lat = dms_to_decimal(gps[ExifTags.GPS.GPSLatitude], gps[ExifTags.GPS.GPSLatitudeRef])
        lon = dms_to_decimal(gps[ExifTags.GPS.GPSLongitude], gps[ExifTags.GPS.GPSLongitudeRef])
    return exif_to_iso(taken), lat, lon


# ---------------------------------------------------------------------------
# Main
# ---------------------------------------------------------------------------
def main():
    FIXTURES.mkdir(exist_ok=True)
    expected = []

    for c in ORIGINALS:
        out = FIXTURES / c["path"]
        img = draw_picture(Path(c["path"]).stem, *c["colors"])
        if out.suffix == ".heic":
            img.save(out, "HEIF", quality=90, exif=build_exif(c["taken"], c["gps"]).tobytes())
        elif c["taken"] or c["gps"]:
            img.save(out, "JPEG", quality=90, exif=build_exif(c["taken"], c["gps"]))
        else:
            img.save(out, "JPEG", quality=90)  # no exif= -> file has no EXIF block
        lat = lon = None
        if c["gps"]:
            lat = dms_to_decimal(c["gps"][0], c["gps"][1])
            lon = dms_to_decimal(c["gps"][2], c["gps"][3])
        expected.append({"path": c["path"], "case": c["case"],
                         "datetime_taken": exif_to_iso(c["taken"]),
                         "latitude": lat, "longitude": lon, "same_photo_as": None})

    # Re-saved copy: decode the original and encode again at another quality, keeping EXIF.
    src = next(e for e in expected if e["path"] == RESAVED["source"])
    with Image.open(FIXTURES / RESAVED["source"]) as img:
        img.save(FIXTURES / RESAVED["path"], "JPEG", quality=RESAVED["quality"], exif=img.info["exif"])
    expected.append({**src, "path": RESAVED["path"], "case": RESAVED["case"], "same_photo_as": None})

    # Exact duplicate: byte-for-byte copy into a subfolder.
    dup_out = FIXTURES / DUPLICATE["path"]
    dup_out.parent.mkdir(exist_ok=True)
    shutil.copyfile(FIXTURES / DUPLICATE["source"], dup_out)
    src = next(e for e in expected if e["path"] == DUPLICATE["source"])
    expected.append({**src, "path": DUPLICATE["path"], "case": DUPLICATE["case"],
                     "same_photo_as": DUPLICATE["source"]})

    # Add file facts and check every file by reading it back.
    print(f"{'file':26} {'bytes':>6}  {'datetime_taken':19}  {'lat':>10} {'lon':>10}  sha256")
    ok = True
    for e in expected:
        path = FIXTURES / e["path"]
        e["file_name"] = path.name
        e["size_bytes"] = path.stat().st_size
        e["sha256"] = sha256_of(path)
        got = read_back(path)
        if got != (e["datetime_taken"], e["latitude"], e["longitude"]):
            ok = False
            print(f"  MISMATCH in {e['path']}: read back {got}")
        print(f"{e['path']:26} {e['size_bytes']:>6}  {e['datetime_taken'] or '-':19}  "
              f"{e['latitude'] if e['latitude'] is not None else '-':>10} "
              f"{e['longitude'] if e['longitude'] is not None else '-':>10}  {e['sha256'][:12]}")

    summary = {
        "files": len(expected),
        "photos": len({e["sha256"] for e in expected}),
    }
    order = ["path", "file_name", "case", "size_bytes", "sha256",
             "datetime_taken", "latitude", "longitude", "same_photo_as"]
    doc = {
        "generated_by": "tests/make_fixtures.py",
        "note": "sha256/size_bytes describe the committed images; regenerating with another "
                "Pillow version may change them.",
        "expected_counts": summary,
        "files": [{k: e[k] for k in order} for e in expected],
    }
    (FIXTURES / "expected.json").write_text(json.dumps(doc, indent=2) + "\n", encoding="utf-8")

    print(f"\nexpected counts: {summary}")
    print("read-back check:", "OK" if ok else "FAILED")


if __name__ == "__main__":
    main()
