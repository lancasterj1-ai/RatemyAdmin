"""States whose directory files had to be downloaded by hand (their sites block automated downloads).
The files live in sources/manual/; replace them with newer downloads and the monthly run picks them up.

  NC  EDDIE "Custom Report - School" CSV          -> principals (with federal school ids)
  WV  WVDE County Superintendent List (xlsx)       -> superintendents
  MN  MDE-ORG "District Superintendents" page (saved as text) -> superintendents and charter directors
  FL  FDOE superintendents page + district virtual-school contacts (saved as text)
      FDOE Master School ID file, all schools (tab-separated text)  -> principals (with federal school ids)
  NY  NYSED SEDREF reports (CSV)                   -> superintendents and principals
  OH  OEDS DataExtract CSV                         -> superintendents and principals
  CO  CDE "School Districts/Buildings and Personnel" directory (PDF saved as text) -> superintendents, district leaders, principals
"""
import csv, io, re
from pathlib import Path

from adapters import person, classify, ROOT

MANUAL = ROOT / "sources" / "manual"
NC_URL = "https://apps.schools.nc.gov/public/f?p=125:1"
WV_URL = "https://wvde.us/"
CO_URL = "https://www.cde.state.co.us/cdereval/downloadablemailinglabels"


def nc(ids):
    f = MANUAL / "nc_eddie_schools.csv"
    for r in csv.DictReader(io.StringIO(f.read_text(encoding="utf-8-sig", errors="replace"))):
        if r.get("Sch Operational Status Desc", "Open") not in ("Open", "New"):
            continue
        org = ids.org(r.get("Federal School Number")) or ids.state("NC", "S", f"{r.get('PSU Number','')}{r.get('School Number','')}") \
            or ids.named("NC", "S", r.get("School Name"), r.get("City"))
        yield org, person(r.get("Principal First Name"), r.get("Principal Last Name")), "Principal", "principal"
nc.url = NC_URL


def wv(ids):
    import openpyxl
    ws = openpyxl.load_workbook(MANUAL / "wv_county_superintendents.xlsx", read_only=True).active
    rows = [[("" if c is None else str(c)).strip() for c in r] for r in ws.iter_rows(values_only=True)]
    h = next(i for i, r in enumerate(rows) if "County" in r and "Superintendent" in r)
    head = rows[h]
    for r in rows[h + 1:]:
        x = dict(zip(head, r))
        if not x.get("County") or not x.get("Superintendent"):
            continue
        org = ids.named("WV", "L", f"{x['County']} County Schools") or ids.named("WV", "L", f"{x['County']} County")
        raw = x["Superintendent"]
        interim = re.search(r"\((interim|acting)\)", raw, re.I)
        raw = re.sub(r"\s*\([^)]*\)", "", raw).replace('"', "")
        yield org, person(raw), ("Interim Superintendent" if interim else "Superintendent"), "superintendent"
wv.url = WV_URL


# ---- Colorado: a printed directory, so it is read line by line ----
TITLE_START = re.compile(r"^(SUPERINTENDENT|DEPUTY|ASSOCIATE|ASST\.?|ASSISTANT|CHIEF|DIRECTOR|DIR|EXEC|EXECUTIVE|SR|SENIOR|COORDINATOR|"
                         r"PRINCIPAL|GENERAL|PRESIDENT|SCHOOL|BOARD|BUSINESS|ICAP|GRADUATION|CHILD|PLANNING|TELECOMMUNICATIONS|"
                         r"ADMINISTRATIVE|HUMAN|SPECIAL|CURRICULUM|INTERIM|ACTING|MANAGER|SUPERVISOR|SECRETARY|TREASURER|"
                         r"FINANCE|FINANCIAL|TRANSPORTATION|FOOD|NUTRITION|TECHNOLOGY|WORK|SAFETY|HEAD|CFO|CEO|COO|HR|IT|ELL|"
                         r"GIFTED|MIGRANT|HOMELESS|TITLE|FEDERAL|ASSESSMENT|ATHLETIC|ACCOUNTING|PAYROLL|OFFICE|REGISTRAR|NURSE|"
                         r"COMMUNICATIONS|PUBLIC|LEAD|ACCOUNTANT|ADMINISTRATOR|DISTRICT)$")
TITLE_WORD = re.compile(r"^(OF|AND|&|THE|FOR|TO|ED|EDUCATION|EDUATION|SERVICES|SCHOOLS?|ELEMENTARY|SECONDARY|OFFICER|RESOURCES?|"
                        r"OPERATIONS|ACADEMIC|INSTRUCTION|LEARNING|STUDENT|STUDENTS|SUPPORT|PROGRAMS?|FACILITIES|CONSTRUCTION|"
                        r"MAINTENANCE|DATA|LEADERSHIP|EQUITY|ENGAGEMENT|COUNSEL|BUDGET|RISK|MANAGEMENT|DEVELOPMENT|PROF\.?|"
                        r"DEV|K-8|K-12|EARLY|CHILDHOOD|CHILDCARE|INTERVENTION|SECURITY|ENTERPRISE|POST|WORKFORCE|READINESS|"
                        r"CONTACT|LIAISON|WELFARE|GUIDELINES|INITIATIVES|DIVERSE|CULTURALLY|LINGUISTICALLY|CAREER|TECH|"
                        r"POSTSECONDARY|ATHLETICS|ACTIVITIES|COMPUTING|ADMINISTRATIVE|ANALYTICS|EVALUATION|EVLAUATION|"
                        r"INNOVATION|ACCOUNTABILITY|IMPROVEMENT|SPECIAL|SCHOOLS|LIBRARY|MEDIA|ASST|EXEC|BASED|CLDE|ELD|ESL|"
                        r"TRANSPORATION|COORDINATOR|DIRECTOR|ASSESSMENT|CURRICULUM|COMMUNICATIONS|PUPIL|PERSONNEL|"
                        r"OPERATING|BOARD|PRESIDENT|SECRETARY|COMMUNITY|RELATIONS|NUTRITION|FINANCE|HUMAN)$")
GRADES = re.compile(r"\b(PK|K|\d{2})-(PK|\d{2}|K)\b")
HEAD = re.compile(r"^(SCHOOL DISTRICTS/BUILDINGS|MAILING ADDRESS|DISTRICT\s*$|LEGAL NAME|CONGRESSIONAL|EMAIL:|WEB:|FAX#|TYPE$|PRINCIPAL$|"
                  r"ELEMENTARY/JUNIOR SCHOOLS|MIDDLE SCHOOLS|SENIOR SCHOOLS|OTHER SCHOOLS|\d+$)")


def split_people(line):
    """'WILL PIERCE SUPERINTENDENT STACEY YOSHIMOTO CHIEF FINANCIAL OFFICER' -> [(name, title), ...]"""
    toks, out, i = line.split(), [], 0
    while i < len(toks):
        j = i
        while j < len(toks) and not TITLE_START.match(toks[j]):
            j += 1
        name = toks[i:j]
        if j >= len(toks):
            break
        k = j + 1
        while k < len(toks) and (TITLE_WORD.match(toks[k]) or TITLE_START.match(toks[k])):
            k += 1
        title = toks[j:k]
        if 2 <= len(name) <= 4:
            out.append((" ".join(name), " ".join(title)))
        i = k
    return out


def co(ids):
    text = (MANUAL / "co_districts_buildings_personnel.txt").read_text(errors="replace")
    lines = [l.rstrip() for l in text.splitlines()]
    district, lea, mode, legal_next = None, None, None, False
    for n, l in enumerate(lines):
        s = l.strip()
        if not s:
            continue
        if s.startswith("SCHOOL DISTRICTS/BUILDINGS"):
            # the next lines are the county and then the district name
            nxt = [x.strip() for x in lines[n + 1:n + 5] if x.strip()]
            if len(nxt) >= 2:
                name = nxt[1]
                if name != district:
                    district, mode = name, None
                    o = ids.named("CO", "L", name)
                    lea = o
            continue
        if s == "LEGAL NAME:":
            legal_next = True
            continue
        if legal_next:
            legal_next = False
            if not lea:
                lea = ids.named("CO", "L", s)
            continue
        if s == "DISTRICT PERSONNEL":
            mode = "district"; continue
        if re.match(r"^(ELEMENTARY/JUNIOR SCHOOLS|MIDDLE SCHOOLS|SENIOR SCHOOLS|OTHER SCHOOLS|SCHOOLS)\b", s):
            mode = "school"; continue
        if HEAD.match(s):
            continue
        if mode == "district" and lea:
            for name, title in split_people(s):
                t = title.title().replace("Asst.", "Assistant").replace("Exec ", "Executive ")
                role = classify(t)
                if role:
                    yield lea, person(name), t, role
        elif mode == "school":
            m = None
            for m in GRADES.finditer(s):
                pass
            if not m:
                continue
            school = re.split(r"\s+\d", s[:m.start()], maxsplit=1)[0].strip()
            names = s[m.end():].split()
            if not names:
                continue
            principals = [" ".join(names)] if len(names) <= 3 else [" ".join(names[:len(names) // 2]), " ".join(names[len(names) // 2:])]
            org = ids.named("CO", "S", school, None, lea[1:] if lea else None) or ids.named("CO", "S", school)
            for p in principals:
                yield org, person(p), "Principal", "principal"
co.url = CO_URL


MN_URL = "https://pub.education.mn.gov/MdeOrgView/contact/contactTypeList"


def mn(ids):
    """MDE-ORG 'District Superintendents' page, saved as text: name, district number (e.g. 2396-01), district name."""
    for line in (MANUAL / "mn_superintendents.txt").read_text(errors="replace").splitlines():
        parts = line.split("\t")
        if len(parts) < 3 or not re.fullmatch(r"\d{4}-\d{2}", parts[1].strip()):
            continue
        num, typ = parts[1].strip().split("-")
        org = ids.state("MN", "L", typ + num) or ids.named("MN", "L", parts[2])
        yield org, person(parts[0]), "Superintendent" if typ in ("01", "03") else "Director", "superintendent"
mn.url = MN_URL


OH_URL = "https://oeds.education.ohio.gov/dataextract"


def oh(ids):
    """OEDS DataExtract CSVs, one row per organization with SUPERINTENDENT and PRINCIPAL columns and IRNs:
    oh_oeds_extract.csv (schools) and oh_oeds_districts.csv (districts, where the superintendent IRNs match)."""
    val = lambda v: re.sub(r'^="?|"$', "", (v or "").strip())
    rows = []
    for fn in ("oh_oeds_districts.csv", "oh_oeds_extract.csv"):
        if not (MANUAL / fn).exists():
            continue
        lines = (MANUAL / fn).read_text(encoding="utf-8-sig", errors="replace").splitlines()
        start = next(i for i, l in enumerate(lines) if l.startswith("IRN,"))
        rows += list(csv.DictReader(io.StringIO("\n".join(lines[start:]))))
    for r in rows:
        r = {k: val(v) for k, v in r.items() if k}
        if r.get("STATUS", "Open") != "Open" or "Nonpublic" in r.get("ORGANIZATION TYPE", ""):
            continue
        if r.get("ORGANIZATION TYPE") in ("Career Technical Planning District", "Tech Prep. Regional Centers"):
            continue                                     # planning bodies led by a member district's superintendent
        irn = r.get("IRN", "")
        for col, role, kind in (("SUPERINTENDENT", "superintendent", "L"), ("PRINCIPAL", "principal", "S")):
            name = r.get(col, "")
            if not name or name.upper() == "N/A":
                continue
            org = ids.state("OH", kind, irn) or ids.state("OH", "S" if kind == "L" else "L", irn) or \
                ids.named("OH", kind, r.get("ORGANIZATION NAME"))
            title = "Superintendent" if role == "superintendent" else "Principal"
            if role == "superintendent" and org and org[0] == "S":
                title = "Director"                       # community schools list a director in this column
            yield org, person(name), title, role
oh.url = OH_URL


NY_URL = "https://eservices.nysed.gov/sedreports/list?id=1"


def ny(ids):
    """NYSED SEDREF public reports (CSV): district superintendents and public school principals, keyed by SED code."""
    for fname, kind, role in (("ny_superintendents.csv", "L", "superintendent"), ("ny_principals.csv", "S", "principal")):
        for r in csv.DictReader(io.StringIO((MANUAL / fname).read_text(encoding="utf-8-sig", errors="replace"))):
            sed = (r.get("SED Code") or "").strip()
            org = ids.state("NY", kind, sed) or ids.named("NY", kind, r.get("Legal Name")) or ids.named("NY", kind, r.get("Popular Name"))
            title = " ".join((r.get("CEO Title") or "").split()).title() or role.title()
            yield org, person(r.get("CEO FName"), r.get("CEO LName")), title, classify(title) or role
ny.url = NY_URL


FL_URL = "https://www.fldoe.org/accountability/data-sys/school-dis-data/superintendents.stml"
FL_VIRTUAL_URL = "https://www.fldoe.org/schools/school-choice/virtual-edu/directories/"
FL_COUNTY = {"dade": "miami-dade"}


def fl_district(ids, county):
    c = county.strip().lstrip("*").strip()
    return ids.named("FL", "L", FL_COUNTY.get(c.lower(), c)) or ids.named("FL", "L", c + " County")


def fl(ids):
    """FDOE superintendents page and district virtual-school contacts page, both saved as text."""
    lines = [l.strip() for l in (MANUAL / "fl_superintendents.txt").read_text(errors="replace").splitlines()]
    start = lines.index("Florida Public School Superintendents")
    end = next(i for i, l in enumerate(lines) if l.startswith("Special and Lab School"))
    for i in range(start + 1, end - 1):
        m = re.match(r"^(.+?),\s*((?:Interim |Acting )?Superintendent)$", lines[i + 1])
        if m and not re.search(r"\d", lines[i]):
            yield fl_district(ids, lines[i]), person(m.group(1)), m.group(2), "superintendent"
    # district virtual schools: county / name / title / phone / email / school
    v = [l.strip() for l in (MANUAL / "fl_virtual_contacts.txt").read_text(errors="replace").splitlines() if l.strip()]
    for i, l in enumerate(v):
        if "@" in l and i >= 4 and re.match(r"^[\d(]", v[i - 1]):
            county, name, title, school = v[i - 4], v[i - 3], v[i - 2], v[i + 1] if i + 1 < len(v) else ""
            role = "principal" if re.search(r"principal", title, re.I) and not re.search(r"vice|assistant", title, re.I) else classify(title)
            if not role:
                continue
            org = (ids.named("FL", "S", school) if role == "principal" and not school.startswith("www") else None) or fl_district(ids, county)
            yield org, person(name), title, role
fl.url = FL_URL


FL_MSID_URL = "https://www.fldoe.org/accountability/data-sys/school-dis-data/"


def fl_msid(ids):
    """FDOE Master School ID (MSID) file: active schools with principal names and federal district/school numbers."""
    text = (MANUAL / "fl_msid_all_schools.tsv").read_text(encoding="latin-1")
    for r in csv.DictReader(io.StringIO(text), delimiter="\t"):
        if r.get("ACTIVITY_CODE") != "A" or not (r.get("PRINCIPAL_LAST") or "").strip():
            continue
        nces = (r.get("FEDERAL_DIST_NO") or "").strip().zfill(7) + (r.get("FEDERAL_SCHL_NO") or "").strip().zfill(5)
        org = ids.org(nces) or ids.named("FL", "S", r.get("SCHOOL_NAME_LONG"), r.get("PHYSICAL_CITY"))
        yield org, person(r.get("PRINCIPAL_FIRST"), r.get("PRINCIPAL_LAST")), "Principal", "principal"
fl_msid.url = FL_MSID_URL


LA_URL = "https://doe.louisiana.gov/data-and-reports"


def la(ids):
    """LDOE school directory workbook: principals (public and charter sheets) and district superintendents."""
    import openpyxl
    wb = openpyxl.load_workbook(MANUAL / "la_school_directory_2026_27.xlsx", read_only=True)
    def rows(name):
        it = wb[name].iter_rows(values_only=True)
        head = [str(h or "").strip().lower() for h in next(it)]
        for r in it:
            yield {head[i]: ("" if v is None else str(v).strip()) for i, v in enumerate(r) if i < len(head)}
    for sheet in ("Public Schools", "Public Charters"):
        for r in rows(sheet):
            site, sponsor = r.get("sitecd", ""), r.get("sponsorcd", "")
            org = (ids.state("LA", "S", sponsor + site) or ids.state("LA", "S", site)
                   or ids.named("LA", "S", r.get("sitename"), r.get("physicalcityaddr")))
            yield org, person(r.get("firstname"), r.get("lastname")), "Principal", "principal"
    for r in rows("District Superintendents"):
        org = ids.state("LA", "L", r.get("sponsorcd")) or ids.named("LA", "L", r.get("sponsorname"))
        yield org, person(r.get("adminfirstname"), r.get("adminlastname")), "Superintendent", "superintendent"
la.url = LA_URL

HI_URL = "https://iportal.k12.hi.us/phonedirectory"


def hi(ids):
    """HIDOE school directory (page text, newest names) plus the department's SchoolList workbook (codes, cities)."""
    import gzip
    code2nces = {}
    with gzip.open(Path(__file__).resolve().parent.parent / "sources" / "ccd_ids.csv.gz", "rt") as f:
        for r in csv.DictReader(f):
            if r["ST"] == "HI" and r["kind"] == "school":
                code2nces.setdefault(r["state_id"].rsplit("-", 1)[-1].lstrip("0"), r["nces_id"])
    lines = [l.strip() for l in (MANUAL / "hi_directory.txt").read_text(encoding="utf-8").splitlines()]
    seen = set()
    for i, l in enumerate(lines):
        # each school: code, name, "(map)", grades, phones, principal
        if re.fullmatch(r"\d{3}", l) and i + 5 < len(lines) and lines[i + 2] == "(map)":
            code, name, principal = l, lines[i + 1], lines[i + 5]
            if not principal or re.match(r"^\d{3}$", principal):
                continue
            nces = code2nces.get(code.lstrip("0"))
            org = ids.org(nces) if nces else None
            org = org or ids.named("HI", "S", name.replace("Elem", "Elementary").replace("Inter ", "Intermediate "))
            seen.add(code)
            yield org, person(principal), "Principal", "principal"
    xl = MANUAL / "hi_schoollist.xlsx"
    if xl.exists():
        import openpyxl
        wb = openpyxl.load_workbook(xl, read_only=True)
        for ws in wb.worksheets:
            it = ws.iter_rows(values_only=True)
            head = [str(h or "").strip().lower() for h in next(it)]
            for row in it:
                r = dict(zip(head, row))
                code = str(r.get("code") or "").strip()
                if not code or code in seen or not r.get("principal"):
                    continue
                nces = code2nces.get(code.lstrip("0"))
                org = (ids.org(nces) if nces else None) or ids.named("HI", "S", str(r.get("name") or "").replace(" - PCS", ""), r.get("city"))
                yield org, person(str(r["principal"])), "Principal", "principal"
hi.url = HI_URL


MANUAL_STATES = {"NC": nc, "WV": wv, "CO": co, "MN": mn, "OH": oh, "NY": ny, "FL": fl, "FL-msid": fl_msid, "LA": la, "HI": hi}
