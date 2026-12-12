"""Build the map's data: one small index plus one file per state, loaded only when a visitor opens that state.

  python build_site_data.py out/admins.json site/data

Inputs (in sources/): ccd_schools.csv.gz, ccd_districts.csv.gz (NCES Common Core of Data), us.json (map shapes).
School positions come from NCES EDGE geocodes (sources/school_geo.csv.gz, made by fetch_geo.py);
schools missing from that file fall back to their ZIP code's center, spread a little where they share one.
"""
import collections, csv, gzip, json, math, re, sys
from pathlib import Path

import zipcodes

ADMINS, OUT = sys.argv[1], Path(sys.argv[2])
OUT.mkdir(parents=True, exist_ok=True)
SRC = Path(__file__).resolve().parent / "sources"
ROLE = {"superintendent": 0, "central_office": 1, "principal": 2, "assistant_principal": 3, "supervisor": 4}
SOURCE = {"state": 0, "scrape": 1, "county": 2}
CLOSED = {"Closed", "Inactive", "Future"}

us = json.load(open(SRC / "us.json"))
state_name = {g["id"]: g["properties"]["name"] for g in us["objects"]["states"]["geometries"]}


def cnorm(s):
    s = s.lower().replace("saint ", "st. ").replace("st ", "st. ")
    return re.sub(r"\s+(county|parish|borough|census area|city and borough|municipality|municipio)$", "", s).strip()


counties = collections.defaultdict(dict)
for g in us["objects"]["counties"]["geometries"]:
    counties[g["id"][:2]][cnorm(g["properties"]["name"])] = g["id"]


county_ids = {g["id"] for g in us["objects"]["counties"]["geometries"]}
geo = {}
if (SRC / "school_geo.csv.gz").exists():
    for r in csv.DictReader(gzip.open(SRC / "school_geo.csv.gz", "rt")):
        geo[r["nces"]] = (float(r["lat"]), float(r["lon"]), r["county"] if r["county"] in county_ids else "")


def county_of(fips, zrec):
    c = cnorm(zrec.get("county", ""))
    d = counties.get(fips, {})
    return d.get(c) or d.get(c.removesuffix(" city")) or ""


ACRO = {"isd", "cisd", "usd", "cusd", "ccsd", "esc", "ufsd", "csd", "sd", "msd", "rsd", "isd.", "ii", "iii", "iv", "vi", "k-8", "k-12",
        "pk", "stem", "steam", "kipp", "idea", "boces", "jjaep", "daep", "ppcd", "ib", "aec", "hs", "ms", "es", "jr", "sr", "lea", "cte", "ese"}
def tc(s):
    s = " ".join((s or "").split())
    if not (s.isupper() or s.islower()):
        return s
    t = s.title()
    t = re.sub(r"[A-Za-z0-9.\-]+", lambda m: m.group(0).upper() if m.group(0).lower() in ACRO else m.group(0), t)
    return re.sub(r"(?<=[a-z])'S\b", "'s", re.sub(r"\bMc([a-z])", lambda m: "Mc" + m.group(1).upper(), t))


SCHOOL_ABBR = [   # state files abbreviate: "Mohawk El", "Berkner H S", "Bainbridge El Sch", "Apollo J H"
    (r"\bSr\.? H\.? ?S\.?$", "Senior High School"), (r"\bJr\.? H\.? ?S\.?$", "Junior High School"),
    (r"\bH\.? ?S\.?$", "High School"), (r"\bJ\.? ?H\.? ?S\.?$", "Junior High School"), (r"\bJ\.? ?H\.?$", "Junior High"),
    (r"\bM\.? ?S\.?$", "Middle School"), (r"\bSr\.? High\b", "Senior High"), (r"\bJr\.? High\b", "Junior High"),
    (r"\bEl\b(?=\s*$|\s+Sch(ool)?\b|\s*[-/(])", "Elementary"), (r"\bElem\b\.?", "Elementary"),
    (r"\bSch\b\.?", "School"), (r"\bCtr\b\.?", "Center"), (r"\bAcad\b\.?", "Academy"), (r"\bInt\b\.?(?=\s*$)", "Intermediate"),
    (r"\bMid\b\.?(?=\s*$|\s+Sch)", "Middle"), (r"\bLrng\b\.?|\bLrn\b\.?", "Learning"), (r"\bAlt\b\.?", "Alternative"),
]
SCHOOL_ABBR += [(r"\bJ\.?H\.?S\.?$", "Junior High School"), (r"\bE\.? ?S\.?$", "Elementary School"), (r"\bH\.?S\.?$", "High School"), (r"\bM\.?S\.?$", "Middle School")]
_ABBR = [(re.compile(rx, re.I if rx.endswith("$") else 0), full) for rx, full in SCHOOL_ABBR]
def expand_school(n):
    for rx, full in _ABBR:
        n = rx.sub(full, n)
    return " ".join(n.split())


def fix_chars(t):
    t = re.sub(r"(?<=[a-z])�(?=[a-z])", "ñ", t or "")
    return " ".join(t.replace("�", " ").split())


zcache = {}
def zipinfo(z):
    z = (z or "")[:5]
    if z not in zcache:
        try:
            m = zipcodes.matching(z)
        except Exception:
            m = []
        zcache[z] = m[0] if m else None
    return zcache[z]


admins = json.load(open(ADMINS))
by_state = collections.defaultdict(list)
for a in admins:
    by_state[a["state"]].append(a)
used_school = {a["schoolId"] for a in admins if a.get("schoolId")}

districts = collections.defaultdict(dict)       # st -> leaid -> row
for r in csv.DictReader(gzip.open(SRC / "ccd_districts.csv.gz", "rt")):
    districts[r["st"]][r["leaid"]] = r
schools = collections.defaultdict(list)
for r in csv.DictReader(gzip.open(SRC / "ccd_schools.csv.gz", "rt")):
    if r["status"] in CLOSED and "S" + r["nces"] not in used_school:
        continue
    schools[r["st"]].append(r)

index = {"states": {}, "asOf": max((a["scrapedAt"] for a in admins), default="")}
for st in sorted(schools):
    fips = schools[st][0]["fips"]
    if fips not in state_name:          # territories and agencies the map has no shape for
        continue
    dist, dix = [], {}

    def d_index(leaid):
        if leaid not in dix:
            d = districts[st].get(leaid, {})
            dix[leaid] = len(dist)
            dist.append([leaid, tc(d.get("name", "")) if st != "NJ" else d.get("name", ""), d.get("website", "")])
        return dix[leaid]

    out_s, six, by_zip, later = [], {}, collections.defaultdict(list), []
    for r in sorted(schools[st], key=lambda r: r["name"]):
        z = zipinfo(r["zip"])
        g = geo.get(r["nces"])
        if g:                           # the school's real location
            six["S" + r["nces"]] = len(out_s)
            out_s.append([r["nces"], expand_school(fix_chars(tc(r["name"]))), d_index(r["leaid"]), tc(r["city"]),
                          g[2] or (county_of(fips, z) if z else ""), g[0], g[1], tc(r["street"])])
            continue
        if not z:
            later.append(r); continue
        six["S" + r["nces"]] = len(out_s)
        by_zip[z["zip_code"]].append(len(out_s))
        out_s.append([r["nces"], expand_school(fix_chars(tc(r["name"]))), d_index(r["leaid"]), tc(r["city"]), county_of(fips, z),
                      float(z["lat"]), float(z["long"]), tc(r["street"])])
    for r in later:                     # no usable ZIP: place at the district's other schools
        sib = [s for s in out_s if s[2] == dix.get(r["leaid"])]
        if not sib:
            continue
        six["S" + r["nces"]] = len(out_s)
        by_zip["d" + r["leaid"]].append(len(out_s))
        out_s.append([r["nces"], expand_school(fix_chars(tc(r["name"]))), dix[r["leaid"]], tc(r["city"]),
                      collections.Counter(s[4] for s in sib).most_common(1)[0][0],
                      sum(s[5] for s in sib) / len(sib), sum(s[6] for s in sib) / len(sib), tc(r["street"])])
    for ids in by_zip.values():         # spread schools that share a ZIP on a small spiral
        if len(ids) < 2:
            continue
        for k, i in enumerate(ids):
            a, d = k * 2.39996, 0.0035 * math.sqrt(k + .5)
            out_s[i][5] = round(out_s[i][5] + d * math.sin(a), 5)
            out_s[i][6] = round(out_s[i][6] + d * math.cos(a) / max(.2, math.cos(math.radians(out_s[i][5]))), 5)

    urls, uix, out_a = [], {}, []
    for a in by_state.get(st, []):
        if a["districtId"] not in districts[st] and a["districtId"] not in dix:
            continue
        u = a["sourceUrl"]
        if u not in uix:
            uix[u] = len(urls); urls.append(u)
        out_a.append([fix_chars(a["name"]), fix_chars(a["title"]), ROLE[a["role"]], six.get(a.get("schoolId") or "", -1),
                      d_index(a["districtId"]), SOURCE.get(a["source"], 1), uix[u], a["scrapedAt"]])

    # tidy district-level people: one-school districts' staff belong to that school; a scraped principal
    # who shares a last name with a listed school principal is the same person ("Jess" / "Jessica")
    placed = collections.defaultdict(list)
    for i, s in enumerate(out_s):
        placed[s[2]].append(i)
    last = lambda n: n.split()[-1].lower() if n.split() else ""
    plast = collections.defaultdict(set)
    for a in out_a:
        if a[2] == 2 and a[3] >= 0:
            plast[a[4]].add(last(a[0]))
    # a "person" whose name is really a place (some state tables repeat the school name in the name column)
    INST = re.compile(r"\b(school|schl|sch|elementary|elem|academy|district|program|childhood|campus|preschool|"
                      r"jr-sr|k-?12|learning center|public schools?)\b", re.I)
    org_names = {re.sub(r"[^a-z0-9]", "", s[1].lower()) for s in out_s} | {re.sub(r"[^a-z0-9]", "", d[1].lower()) for d in dist}
    kept = []
    for a in out_a:
        if INST.search(a[0]) or re.sub(r"[^a-z0-9]", "", a[0].lower()) in org_names:
            continue
        if a[3] < 0 and a[2] in (2, 3, 4):
            if a[2] == 2 and last(a[0]) in plast[a[4]]:
                continue
            if len(placed[a[4]]) == 1:
                a[3] = placed[a[4]][0]
        kept.append(a)

    roles = collections.Counter(a[2] for a in kept)
    json.dump({"st": st, "fips": fips, "districts": dist, "schools": out_s, "admins": kept, "urls": urls},
              open(OUT / f"{st}.json", "w"), separators=(",", ":"))
    index["states"][fips] = {"st": st, "name": state_name.get(fips, st), "schools": len(out_s), "admins": len(kept),
                             "roles": [roles.get(i, 0) for i in range(5)],
                             "sources": sorted({k for k, v in SOURCE.items() if any(a[5] == v for a in kept)}),
                             "supDistricts": len({a[4] for a in kept if a[2] == 4}), "districts": len(dist)}
json.dump(index, open(OUT / "index.json", "w"), separators=(",", ":"))
tot = sum(v["admins"] for v in index["states"].values())
print(f"{len(index['states'])} states, {sum(v['schools'] for v in index['states'].values())} schools, {tot} administrators")
for v in sorted(index["states"].values(), key=lambda v: -v["admins"])[:10]:
    print(" ", v["st"], v["schools"], v["admins"], v["roles"])
sd, nd = sum(v["supDistricts"] for v in index["states"].values()), sum(v["districts"] for v in index["states"].values())
print(f"supervisors: {sum(v['roles'][4] for v in index['states'].values())} people in {sd} of {nd} districts ({100 * sd / max(nd, 1):.1f}%)")
print("  by state:", " ".join(f"{v['st']}:{v['supDistricts']}/{v['districts']}" for v in sorted(index["states"].values(), key=lambda v: v["st"])))
