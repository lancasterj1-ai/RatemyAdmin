"""Real places for the map: school locations from NCES EDGE and school district outlines from Census TIGER.

  python fetch_geo.py            # writes sources/school_geo.csv.gz and site/geo/<ST>.json

Needs mapshaper on the PATH (npm install -g mapshaper) to turn the district shapefiles into small TopoJSON.
District ids in TIGER (GEOID) are the same 7-digit NCES LEAIDs the site already uses.
"""
import csv, gzip, urllib.error, io, json, shutil, subprocess, sys, tempfile, urllib.request, zipfile
from pathlib import Path

import shapefile  # pyshp

ROOT = Path(__file__).resolve().parent
SRC, GEO = ROOT / "sources", ROOT / "site" / "geo"
GEO.mkdir(parents=True, exist_ok=True)
UA = {"User-Agent": "RateMySchoolAdmin data build (github.com/lancasterj1-ai/RatemyAdmin)"}
EDGE = ["https://nces.ed.gov/programs/edge/data/EDGE_GEOCODE_PUBLICSCH_2425.zip",
        "https://nces.ed.gov/programs/edge/data/EDGE_GEOCODE_PUBLICSCH_2324.zip"]
TIGER = "https://www2.census.gov/geo/tiger/TIGER{y}/{kind}/tl_{y}_{fips}_{kind_l}.zip"
YEARS = [2025, 2024]


def get(url, tries=4):
    import time
    for k in range(tries):   # the Census site drops some requests under load: wait and try again
        try:
            req = urllib.request.Request(url, headers=UA)
            with urllib.request.urlopen(req, timeout=300) as r:
                return r.read()
        except urllib.error.HTTPError as e:
            if e.code == 404 or k == tries - 1:
                raise
        except Exception:
            if k == tries - 1:
                raise
        time.sleep(10 * (k + 1))


def members(z):
    """Every file in a zip, opening zips inside zips: [(name, bytes)]."""
    out = []
    for n in z.namelist():
        b = z.read(n)
        if n.lower().endswith(".zip"):
            out += members(zipfile.ZipFile(io.BytesIO(b)))
        else:
            out.append((n, b))
    return out


def rows_from(files):
    """Rows as dicts from whatever the EDGE zip holds: a shapefile's .dbf, a CSV/TXT, or an .xlsx."""
    by = {n.lower(): b for n, b in files}
    for n, b in by.items():
        if n.endswith(".dbf"):
            rd = shapefile.Reader(dbf=io.BytesIO(b))
            f = [x[0] for x in rd.fields[1:]]
            return (dict(zip(f, rec)) for rec in rd.iterRecords())
    for n, b in by.items():
        if n.endswith((".csv", ".txt")) and b"NCESSCH" in b[:4000].upper():
            text = b.decode("utf-8-sig", "replace")
            dial = csv.Sniffer().sniff(text[:4000], delimiters=",|\t")
            return csv.DictReader(io.StringIO(text), dialect=dial)
    for n, b in by.items():
        if n.endswith(".xlsx"):
            import openpyxl
            ws = openpyxl.load_workbook(io.BytesIO(b), read_only=True).active
            it = ws.iter_rows(values_only=True)
            head = [str(h or "") for h in next(it)]
            return (dict(zip(head, r)) for r in it)
    return None


def schools():
    for url in EDGE:
        try:
            files = members(zipfile.ZipFile(io.BytesIO(get(url))))
        except Exception as e:
            print("skip", url, e); continue
        print("files in", url, [n for n, _ in files])
        rows = rows_from(files)
        if rows is None:
            print("no table found in", url); continue
        n = 0
        with gzip.open(SRC / "school_geo.csv.gz", "wt", newline="") as out:
            w = csv.writer(out); w.writerow(["nces", "lat", "lon", "county"])
            for r in rows:
                r = {str(k).upper(): v for k, v in r.items()}
                try:
                    w.writerow([str(r["NCESSCH"]).strip(), round(float(r["LAT"]), 5), round(float(r["LON"]), 5), str(r.get("CNTY") or "").strip()]); n += 1
                except (KeyError, TypeError, ValueError):
                    pass
        print(f"school locations: {n} from {url}")
        if n:
            return
    print("WARNING: no school location file could be read; keeping ZIP-code positions")


def districts():
    us = json.load(open(SRC / "us.json"))
    fipss = sorted({g["id"] for g in us["objects"]["states"]["geometries"]})
    stabbr = {}
    for r in csv.DictReader(gzip.open(SRC / "ccd_districts.csv.gz", "rt")):
        stabbr.setdefault(r["leaid"][:2], r["st"])
    for fips in fipss:
        st = stabbr.get(fips)
        if not st:
            continue
        if (GEO / f"{st}.json").exists() and (GEO / f"{st}.json").stat().st_size > 10_000 and "--all" not in sys.argv:
            continue   # already have it; --all redoes every state
        with tempfile.TemporaryDirectory() as tmp:
            shps = []
            for kind in ("UNSD", "ELSD", "SCSD"):
                for y in YEARS:
                    url = TIGER.format(y=y, kind=kind, kind_l=kind.lower(), fips=fips)
                    try:
                        data = get(url)
                    except Exception:
                        continue
                    zipfile.ZipFile(io.BytesIO(data)).extractall(Path(tmp) / kind)
                    shps += [str(p) for p in (Path(tmp) / kind).glob("*.shp")]
                    break
            if not shps:
                print(st, "no district shapes"); continue
            out = GEO / f"{st}.json"
            # one layer: id = GEOID, outlines simplified to stay small, coordinates rounded
            subprocess.run(["mapshaper", "-i", *shps, "combine-files", "-merge-layers", "force",
                            "-filter-fields", "GEOID", "-rename-fields", "id=GEOID",
                            "-simplify", "weighted", "7%", "keep-shapes",
                            "-rename-layers", "d",
                            "-o", str(out), "format=topojson", "quantization=100000", "id-field=id"], check=True)
            print(st, len(shps), "files ->", out.stat().st_size // 1024, "KB")


if __name__ == "__main__":
    what = [x for x in sys.argv[1:] if not x.startswith("--")] or ["schools", "districts"]
    if "schools" in what:
        schools()
    if "districts" in what:
        if not shutil.which("mapshaper"):
            sys.exit("mapshaper is not installed")
        districts()
