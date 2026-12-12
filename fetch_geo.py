"""Real places for the map: school locations from NCES EDGE and school district outlines from Census TIGER.

  python fetch_geo.py            # writes sources/school_geo.csv.gz and site/geo/<ST>.json

Needs mapshaper on the PATH (npm install -g mapshaper) to turn the district shapefiles into small TopoJSON.
District ids in TIGER (GEOID) are the same 7-digit NCES LEAIDs the site already uses.
"""
import csv, gzip, io, json, shutil, subprocess, sys, tempfile, urllib.request, zipfile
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


def get(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=300) as r:
        return r.read()


def schools():
    for url in EDGE:
        try:
            z = zipfile.ZipFile(io.BytesIO(get(url)))
        except Exception as e:
            print("skip", url, e); continue
        dbf = next(n for n in z.namelist() if n.lower().endswith(".dbf"))
        rd = shapefile.Reader(dbf=io.BytesIO(z.read(dbf)))
        f = [x[0] for x in rd.fields[1:]]
        i = {k: f.index(k) for k in ("NCESSCH", "LAT", "LON", "CNTY")}
        n = 0
        with gzip.open(SRC / "school_geo.csv.gz", "wt", newline="") as out:
            w = csv.writer(out); w.writerow(["nces", "lat", "lon", "county"])
            for rec in rd.iterRecords():
                try:
                    w.writerow([rec[i["NCESSCH"]], round(float(rec[i["LAT"]]), 5), round(float(rec[i["LON"]]), 5), rec[i["CNTY"]]]); n += 1
                except (TypeError, ValueError):
                    pass
        print(f"school locations: {n} from {url}")
        return
    sys.exit("no school location file could be downloaded")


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
    what = sys.argv[1:] or ["schools", "districts"]
    if "schools" in what:
        schools()
    if "districts" in what:
        if not shutil.which("mapshaper"):
            sys.exit("mapshaper is not installed")
        districts()
