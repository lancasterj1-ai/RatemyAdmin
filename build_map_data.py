"""Build site/data.json for the map from rma.sqlite + NCES CCD school file + out/admins.json.
Positions: ZIP-code centers (spread a little when schools share a ZIP) until NCES EDGE geocodes are loaded."""
import csv, json, math, re, sqlite3, sys, collections
import zipcodes

CCD, DB, ADMINS, US, OUT = sys.argv[1:6]
con = sqlite3.connect(DB)
ccd = {}
for r in csv.DictReader(open(CCD, encoding="latin-1")):
    if r["ST"] == "NJ":
        ccd["S" + r["NCESSCH"]] = r

us = json.load(open(US))
county_fips = {g["properties"]["name"].lower(): g["id"] for g in us["objects"]["counties"]["geometries"] if g["id"].startswith("34")}

def tc(s):
    s = " ".join((s or "").split())
    return s.title() if s.isupper() or s.islower() else s

admins = json.load(open(ADMINS))
used_school = {a["schoolId"] for a in admins if a["schoolId"]}

dist, dix = [], {}
for lid, name, web in con.execute("select district_id, name, website from orgs where kind='district' and state='NJ' order by name"):
    dix[lid] = len(dist); dist.append([lid, name, web or ""])

schools, six, missing, later = [], {}, collections.Counter(), []

def fix_chars(t):
    """the state file's broken characters: 'Mu\ufffdoz' -> 'Muñoz', 'Waretown\ufffdCenter' -> 'Waretown Center'"""
    t = re.sub(r"(?<=[a-z])\ufffd(?=[a-z])", "ñ", t)
    return " ".join(t.replace("\ufffd", " ").split())
by_zip = collections.defaultdict(list)
for oid, name, did, city in con.execute("select id, name, district_id, city from orgs where kind='school' and state='NJ' order by name"):
    r = ccd.get(oid)
    if r and r["SY_STATUS_TEXT"] in ("Closed", "Inactive", "Future") and oid not in used_school:
        missing["closed"] += 1; continue
    z = zipcodes.matching(r["LZIP"]) if r else []
    if not z:
        if did in dix and oid in used_school:
            later.append((oid, name, did, city))   # state-only school: placed near its district's other schools below
        else:
            missing["no zip"] += 1
        continue
    z = z[0]
    co = county_fips.get(z["county"].lower().removesuffix(" county")) or county_fips.get(z["county"].lower())
    if did not in dix:
        missing["no district"] += 1; continue
    six[oid] = len(schools)
    by_zip[z["zip_code"]].append(len(schools))
    schools.append([oid[1:], name, dix[did], tc(r["LCITY"] if r else city), co or "", float(z["lat"]), float(z["long"]), r["LSTREET1"].title() if r else ""])

# state-only schools (new, evening, early-college programs): put them at their district's center
for oid, name, did, city in later:
    sib = [s for s in schools if s[2] == dix[did]]
    if not sib:
        missing["no zip"] += 1; continue
    lat, lon = sum(s[5] for s in sib) / len(sib), sum(s[6] for s in sib) / len(sib)
    six[oid] = len(schools)
    by_zip["d" + did].append(len(schools))
    schools.append([oid[1:], name, dix[did], tc(city), collections.Counter(s[4] for s in sib).most_common(1)[0][0], lat, lon, ""])
for s_ in schools: s_[1] = fix_chars(s_[1])

# schools sharing a ZIP: spread on a small spiral around the ZIP center so dots don't stack
for ids in by_zip.values():
    if len(ids) < 2: continue
    for k, i in enumerate(ids):
        a, d = k * 2.39996, 0.0035 * math.sqrt(k + .5)
        schools[i][5] += d * math.sin(a); schools[i][6] += d * math.cos(a) / math.cos(math.radians(40.2))
    for i in ids: schools[i][5], schools[i][6] = round(schools[i][5], 5), round(schools[i][6], 5)

ROLE = {"superintendent": 0, "central_office": 1, "principal": 2, "assistant_principal": 3, "supervisor": 4}
urls, uix, out = [], {}, []
for a in admins:
    if a["districtId"] not in dix: missing["admin no district"] += 1; continue
    u = a["sourceUrl"]
    if u not in uix: uix[u] = len(urls); urls.append(u)
    out.append([fix_chars(a["name"]), fix_chars(a["title"]), ROLE[a["role"]], six.get(a["schoolId"], -1), dix[a["districtId"]],
                {"state": 0, "county": 2}.get(a["source"], 1), uix[u], a["scrapedAt"]])
# tidy district-level people: a one-school district's principals and supervisors belong to that school,
# and a scraped principal who shares a last name with a school's listed principal is the same person ("Jess" / "Jessica")
placed = collections.defaultdict(list)
for i, sc in enumerate(schools): placed[sc[2]].append(i)
last = lambda n: n.split()[-1].lower() if n.split() else ""
princ_last = collections.defaultdict(set)
for a in out:
    if a[2] == 2 and a[3] >= 0: princ_last[a[4]].add(last(a[0]))
kept, dup = [], 0
for a in out:
    if a[3] < 0 and a[2] in (2, 3, 4):
        if a[2] == 2 and last(a[0]) in princ_last[a[4]]:
            dup += 1; continue
        if len(placed[a[4]]) == 1:
            a[3] = placed[a[4]][0]
    kept.append(a)
print("dropped", dup, "duplicate principals")
out = kept
# drop districts with no schools and no people (closed, or out-of-state agencies)
json.dump({"asOf": max(a[7] for a in out), "districts": dist, "schools": schools, "admins": out, "urls": urls},
          open(OUT, "w"), separators=(",", ":"))
print(len(schools), "schools,", len(dist), "districts,", len(out), "admins;", dict(missing))
print("schools without county", sum(not s[4] for s in schools))
