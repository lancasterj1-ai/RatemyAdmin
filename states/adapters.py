"""State education department directories -> rma.sqlite admins (source='state').

  python states/adapters.py CA,IL,IN,VA,TX,PA      # or "all"

Each adapter downloads its state's official file, reads superintendents and principals,
ties each to an NCES district or school id, and replaces that state's earlier 'state' rows.
Runs in GitHub Actions (state sites are reachable there). Prints a match report per state;
a state whose file can't be read is skipped, so one broken site never blocks the others.
"""
import csv, gzip, io, re, sqlite3, sys, time, traceback
from collections import Counter
from pathlib import Path

import httpx

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from roles import classify, clean_name, looks_like_name  # noqa: E402

UA = "RateMyAdminBot/0.1 (+https://github.com/lancasterj1-ai/RatemyAdmin)"
ROOT = Path(__file__).resolve().parent.parent
BLANK = re.compile(r"^(no data|n/?a|none|tbd|vacant|open|-+|0)$", re.I)


# ---------- shared helpers ----------
class Ids:
    """NCES ids, plus lookups from each state's own ids (digits only) and from names, to NCES ids.
    A key that points at two different schools is dropped rather than guessed."""
    AMBIG = "?"

    def __init__(self):
        self.nces, self.by_state, self.by_name, self.by_suffix = set(), {}, {}, {}
        with gzip.open(ROOT / "sources/ccd_ids.csv.gz", "rt") as f:
            for r in csv.DictReader(f):
                k = "L" if r["kind"] == "district" else "S"
                org = k + r["nces_id"]
                self.nces.add(org)
                parts = r["state_id"].split("-")[1:]          # "TX-054901-054901001" -> ["054901","054901001"]
                keys = {"-".join(parts), parts[-1], "".join(parts)}
                if len(parts) > 1:
                    keys.add(parts[0] + parts[-1][-4:])       # district + 4-digit building code
                for key in keys:
                    d = re.sub(r"\D", "", key)
                    for v in {d, d.lstrip("0")}:
                        self._put(self.by_state, (r["ST"], k, v), org)
                last = re.sub(r"\D", "", parts[-1])
                for n in range(4, len(last)):                  # "001010" -> KY "001001010"
                    self._put(self.by_suffix, (r["ST"], k, last[-n:]), org)
                self._put(self.by_name, (r["ST"], k, self.norm(r["name"])), org)
                self._put(self.by_name, (r["ST"], k, self.norm(r["name"]), (r["city"] or "").lower()), org)
                self._put(self.by_name, (r["ST"], k, self.norm(r["name"]), r["leaid"]), org)

    def _put(self, d, key, org):
        if d.get(key, org) != org:
            d[key] = self.AMBIG
        else:
            d[key] = org

    @staticmethod
    def norm(n):
        n = (n or "").lower()
        n = re.sub(r"\b(elementary|elem|el)\b", "e", n)
        n = re.sub(r"\b(high school|h s|hs|high)\b", "h", n)
        n = re.sub(r"\b(middle school|middle|ms|jr high|junior high)\b", "m", n)
        n = re.sub(r"\b(school district|public schools|school|schools|district|sd|isd|usd|the|of|and)\b", "", n)
        return re.sub(r"[^a-z0-9]", "", n)

    def org(self, nces):
        """'1730990' -> 'L1730990'; '173099003226' -> 'S173099003226' (if NCES knows it)."""
        n = re.sub(r"\D", "", str(nces or ""))
        if len(n) in (6, 11):
            n = "0" + n                                   # leading zero lost in a spreadsheet
        k = "L" + n if len(n) == 7 else "S" + n if len(n) == 12 else None
        return k if k in self.nces else None

    def state(self, st, kind, sid):
        d = re.sub(r"\D", "", str(sid or ""))
        if not d:
            return None
        for v in (d, d.lstrip("0"), d.zfill(6), d.zfill(9)):
            o = self.by_state.get((st, kind, v))
            if o and o != self.AMBIG:
                return o
        o = self.by_suffix.get((st, kind, d)) if len(d) >= 5 else None   # unique trailing digits only
        return o if o and o != self.AMBIG else None

    def named(self, st, kind, name, city=None, leaid=None):
        n = self.norm(name)
        if not n:
            return None
        for key in ((st, kind, n, leaid) if leaid else None, (st, kind, n, (city or "").lower()) if city else None, (st, kind, n)):
            o = self.by_name.get(key) if key else None
            if o and o != self.AMBIG:
                return o
        return None


def person(first, last=None):
    first = "" if BLANK.match(str(first or "").strip()) else first
    last = None if last is None else ("" if BLANK.match(str(last).strip()) else last)
    n = " ".join(f"{first or ''} {last or ''}".split()) if last is not None else " ".join(str(first or "").split())
    if not n or BLANK.match(n):
        return ""
    n = clean_name(n)
    if n.isupper() or n.islower():
        n = n.title()
    return n if len(n) >= 4 and not re.search(r"\d|@", n) else ""


def get(url, **kw):
    with httpx.Client(headers={"User-Agent": UA}, follow_redirects=True, timeout=180) as c:
        r = c.get(url, **kw)
        r.raise_for_status()
        return r


def table(data, sheet=None, header_row=None, find=None):
    """Rows of a csv/tsv/xls/xlsx payload as dicts, header found by `find` (a column name) if given."""
    if data[:2] == b"PK":
        import openpyxl
        wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True)
        ws = wb[sheet] if sheet else wb.worksheets[0]
        rows = [[("" if c is None else str(c)) for c in r] for r in ws.iter_rows(values_only=True)]
    elif data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":
        import xlrd
        wb = xlrd.open_workbook(file_contents=data)
        sh = wb.sheet_by_name(sheet) if sheet else wb.sheet_by_index(0)
        rows = [[(str(int(v)) if isinstance(v, float) and v == int(v) else str(v)) for v in sh.row_values(i)] for i in range(sh.nrows)]
    else:
        text = data.decode("utf-8-sig", errors="replace")
        first = text.splitlines()[0] if text else ""
        delim = "\t" if first.count("\t") > first.count(",") else ","
        rows = list(csv.reader(io.StringIO(text), delimiter=delim))
    if find:
        header_row = next(i for i, r in enumerate(rows[:30]) if any(c.strip().lower() == find.lower() for c in r))
    h = [" ".join(c.split()) for c in rows[header_row or 0]]
    return [dict(zip(h, (c.strip() for c in r))) for r in rows[(header_row or 0) + 1:] if any(x.strip() for x in r)]


# ---------- adapters: each yields (org_id, name, title, role) ----------
def ca(ids):
    url = "https://www.cde.ca.gov/schooldirectory/report?rid=dl1&tp=txt"
    for r in table(get(url).content):
        if r.get("StatusType") != "Active":
            continue
        name = person(r.get("AdmFName"), r.get("AdmLName"))
        cds = r.get("CDSCode", "")
        if r.get("School") in ("No Data", ""):
            yield ids.org(r.get("NCESDist")) or ids.state("CA", "L", cds[:7]), name, "Superintendent", "superintendent"
        else:
            nces = (r.get("NCESDist") or "") + (r.get("NCESSchool") or "").zfill(5) if r.get("NCESSchool", "").isdigit() else ""
            org = ids.state("CA", "S", cds) or ids.org(nces) or ids.state("CA", "S", cds[-7:])
            yield org, name, "Principal", "principal"
    ca.url = url


def il(ids):
    url = "https://www.isbe.net/_layouts/Download.aspx?SourceUrl=/Documents/dir_ed_entities.xls"
    for r in table(get(url).content, sheet="1 Public Dist & Sch"):
        name = person(r.get("Administrator"))
        if r.get("RecType") == "Dist":
            yield ids.org(r.get("NCES ID")), name, "Superintendent", "superintendent"
        elif r.get("RecType") == "Sch":
            yield ids.org(r.get("NCES ID")), name, "Principal", "principal"
    il.url = url


def in_(ids):
    page = get("https://www.in.gov/doe/it/data-center-and-reports/").text
    m = re.findall(r'href="([^"]*school-directory[^"]*\.xlsx)"', page, re.I)
    url = httpx.URL("https://www.in.gov/doe/it/data-center-and-reports/").join(m[0]) if m else \
        "https://www.in.gov/doe/it/data-center-and-reports/Data-Files/2026-2027-school-directory-2026-10-22.xlsx"
    data = get(str(url)).content
    for r in table(data, sheet="CORP"):
        yield ids.org(r.get("NCES_ID")), person(r.get("SUPERINTENDENT_FIRST_NAME"), r.get("SUPERINTENDENT_LAST_NAME")), "Superintendent", "superintendent"
    for r in table(data, sheet="SCHL"):
        yield ids.org(r.get("NCES_ID")), person(r.get("PRINCIPAL_FIRST_NAME"), r.get("PRINCIPAL_LAST_NAME")), "Principal", "principal"
    in_.url = str(url)


def va(ids):
    url = "https://www.va-doeapp.com/Download.aspx?n=School+Listing"
    for r in table(get(url).content, find="Principal"):
        yield ids.org(r.get("NCES School Num")), person(r.get("Principal")), "Principal", "principal"
    va.url = url


def aspnet_post(url, fields, submit):
    """Fill an ASP.NET WebForms page: keep its hidden fields, set ours, press the button."""
    from bs4 import BeautifulSoup
    with httpx.Client(headers={"User-Agent": UA}, follow_redirects=True, timeout=300) as c:
        soup = BeautifulSoup(c.get(url).text, "html.parser")
        data = {i["name"]: i.get("value", "") for i in soup.select("input[type=hidden][name]")}
        for sel in soup.select("select[name]"):
            opt = sel.find("option", selected=True) or sel.find("option")
            if opt and not sel.has_attr("multiple"):
                data[sel["name"]] = opt.get("value", opt.get_text())
        data.update(submit)
        data.update(fields)          # a list value sends the field once per item (multi-select)
        r = c.post(url, data=data)
        r.raise_for_status()
        return r, soup


def pick_col(cols, *words):
    for w in words:
        for c in cols:
            if all(x in c.lower() for x in w.split()):
                return c
    return None


def tx(ids):
    url = "https://tealprod.tea.state.tx.us/Tea.AskTed.Web/Forms/DownloadFile2.aspx"
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(get(url).text, "html.parser")
    staff = [o.get("value", o.get_text()) for o in soup.select("#lstDistrictStaff option")
             if re.search(r"superintend|director|principal|curriculum|instruction|chief", o.get_text(), re.I)
             and not re.search(r"board|secretary|clerk", o.get_text(), re.I)]
    r, _ = aspnet_post(url, {"chkPrin": "on", "chkSuper": "on", "lstDistrictStaff": staff},
                       {"btnDownloadFile": "Download File"})
    rows = table(r.content)
    cols = list(rows[0])
    print("  TX columns:", cols)
    c_first, c_last = pick_col(cols, "first name"), pick_col(cols, "last name")
    c_role = pick_col(cols, "role", "position", "title")
    c_type, c_orgnum = pick_col(cols, "organization type"), pick_col(cols, "organization number")
    c_dist = pick_col(cols, "district number")
    print("  TX organization types:", Counter(x.get(c_type) for x in rows).most_common(8))
    for x in rows:
        title = " ".join((x.get(c_role) or "").split()).title()
        low = title.lower()
        role = ("principal" if "principal" in low and "assist" not in low and "vice" not in low else
                "assistant_principal" if "principal" in low else
                classify(title) or ("central_office" if re.search(r"director|chief|coordinator of|administrator", low)
                                    and not re.search(r"board|secretary|clerk|athletic|food|transport|maint|police|security|nurse|health|safety|payroll|purchas", low) else None))
        orgnum = x.get(c_orgnum)
        is_campus = re.search(r"campus|school", x.get(c_type) or "", re.I) and len(re.sub(r"\D", "", orgnum or "")) >= 7
        org = (ids.state("TX", "S", orgnum) if is_campus else None) or ids.state("TX", "L", x.get(c_dist))
        yield org, person(x.get(c_first), x.get(c_last)), title or "Principal", role
    tx.url = url


def pa(ids):
    url = "https://www.edna.pa.gov/Screens/Extracts/wfExtractEntitiesAdmin.aspx"
    f = {"ctl00$MainContent$chkStatusList$0": "1", "ctl00$MainContent$rbAdminTypeList": "0"}
    for i in range(0, 6):                    # all public entity categories (districts, charters, CTCs, IUs ...)
        f[f"ctl00$MainContent$chkPublicEntityCategoryList${i}"] = "on"
    r, _ = aspnet_post(url, f, {"ctl00$MainContent$cmdExport": "Export"})
    print("  PA response:", r.headers.get("content-type"), r.headers.get("content-disposition"), len(r.content))
    rows = table(r.content)
    cols = list(rows[0])
    print("  PA columns:", cols)
    c_first, c_last = pick_col(cols, "first name", "first"), pick_col(cols, "last name", "last")
    c_full = None if c_first else pick_col(cols, "administrator name", "name")
    c_title = pick_col(cols, "title", "position", "admin type")
    c_aun = pick_col(cols, "aun")
    c_sch = pick_col(cols, "school number", "branch", "schl")
    for x in rows:
        title = x.get(c_title) or ""
        role = classify(title) or ("superintendent" if re.search(r"chief|superintend|ceo|director", title, re.I) else None)
        sch = (x.get(c_sch) or "").strip() if c_sch else ""
        org = (ids.state("PA", "S", f"{x.get(c_aun)}{sch.zfill(4)}") if sch else None) or ids.state("PA", "L", x.get(c_aun))
        name = person(x.get(c_full)) if c_full else person(x.get(c_first), x.get(c_last))
        yield org, name, title.strip() or "Administrator", role
    pa.url = url



RI_DIR = "https://datacenter.ride.ri.gov/Directory"


def ri(ids):
    """RIDE Data Center: the public directory lists every school; each school's page lists its leaders by title."""
    from bs4 import BeautifulSoup
    import urllib.parse
    with httpx.Client(headers={"User-Agent": UA}, follow_redirects=True, timeout=60) as c:
        soup = BeautifulSoup(c.get(RI_DIR).text, "html.parser")
        links = {}
        for a in soup.select("a[href]"):
            h = a["href"]
            if re.search(r"/Directory/(School|LEA|District)Detail\?orgid=\d+", h, re.I):
                links[urllib.parse.urljoin(RI_DIR, h)] = " ".join(a.get_text().split())
        seen, done, queue = set(), set(), sorted(links.items())
        while queue:
            url, label = queue.pop(0)
            if url in done:
                continue
            done.add(url)
            time.sleep(0.4)                                   # polite: one page at a time
            try:
                page = BeautifulSoup(c.get(url).text, "html.parser")
            except Exception:
                continue
            for a in page.select("a[href]"):                  # each school links its district's page
                h = urllib.parse.urljoin(url, a["href"])
                if re.search(r"/Directory/(LEA|District)Detail\?orgid=\d+", h, re.I) and h not in done:
                    queue.append((h, " ".join(a.get_text().split())))
            is_school = "SchoolDetail" in url
            text = [l.strip() for l in page.get_text("\n").splitlines() if l.strip()]
            code = next((re.sub(r"\D", "", text[i + 1]) for i, l in enumerate(text[:-1])
                         if re.fullmatch(r"(School|LEA|District) ?Code:?", l, re.I)), "")
            nces = next((re.sub(r"\D", "", text[i + 1]) for i, l in enumerate(text[:-1]) if re.fullmatch(r"NCES ?(ID|Code)?:?", l, re.I)), "")
            kind = "S" if is_school else "L"
            org = ids.org(nces) or (ids.state("RI", kind, code) if code else None) or ids.named("RI", kind, label)
            for i, l in enumerate(text):
                m = re.match(r"Title:\s*(.+)", l)
                if not m or i == 0:
                    continue
                name, title = text[i - 1], m.group(1).strip()
                if name.startswith(("Title:", "Role:")):
                    name = text[i - 2] if i >= 2 else ""
                role = classify(title)
                if not role or (role in ("superintendent", "central_office") and is_school):
                    continue                                  # district staff repeat on every school page
                key = (org, name.lower(), role)
                if key in seen:
                    continue
                seen.add(key)
                yield org, person(name), title, role, url
ri.url = RI_DIR

ADAPTERS = {"CA": ca, "IL": il, "IN": in_, "VA": va, "TX": tx, "PA": pa, "RI": ri}


# ---------- load ----------
RETIRED_SOURCES = [   # addresses no adapter reads any more: their rows are removed on every run
    "https://educdirsrc.education.ne.gov/QuickDisplay.aspx?code=alld&sort=name",
]


def load(states, db=ROOT / "rma.sqlite"):
    con = sqlite3.connect(db, timeout=120)
    for u in RETIRED_SOURCES:
        con.execute("delete from admins where source='state' and source_url=?", (u,))
    ids = Ids()
    report = {}
    for key in states:
        fn, st = ADAPTERS[key], key[:2]
        t0, seen, c = time.time(), set(), Counter()
        try:
            rows = [r if len(r) == 5 else (*r, None) for r in fn(ids)]
        except Exception as e:
            print(f"{key}: FAILED to read the state file: {type(e).__name__}: {e}")
            traceback.print_exc(limit=2)
            report[key] = "failed"
            continue
        for u in {r[4] or fn.url for r in rows}:
            con.execute("delete from admins where source='state' and source_url=? and org_id in (select id from orgs where state=?)", (u, st))
        for org, name, title, role, url in rows:
            url = url or fn.url
            c["rows"] += 1
            if not role:
                c["no admin role"] += 1; continue
            if not name or not looks_like_name(name) and len(name.split()) < 2:
                c["no name"] += 1; continue
            if not org:
                c["no NCES match"] += 1; continue
            if (org, name, role) in seen:
                continue
            seen.add((org, name, role))
            con.execute("""insert or replace into admins(org_id,name,title,role,email_domain,source_url,found_at,source)
                           values(?,?,?,?,?,?,?,?)""", (org, name, title, role, "", url, time.time(), "state"))
            c[role] += 1
        con.commit()
        report[key] = dict(c)
        matched = sum(v for k, v in c.items() if k in ("superintendent", "principal", "assistant_principal", "supervisor", "central_office"))
        tried = matched + c["no NCES match"]
        print(f"{key}: {dict(c)} match rate {matched / tried:.0%} in {time.time() - t0:.0f}s" if tried else f"{key}: {dict(c)}")
    return report


def register_auto():
    """Add the configuration-only states from auto.py (imported late: auto.py imports this module)."""
    import auto, manual
    for st, fn in manual.MANUAL_STATES.items():
        ADAPTERS.setdefault(st, fn)
    for st, cfg in auto.STATES.items():
        ADAPTERS.setdefault(st if st not in ADAPTERS else st + "-more", auto.make(st, cfg))


if __name__ == "__main__":
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    register_auto()
    arg = sys.argv[1].upper() if len(sys.argv) > 1 else "ALL"
    want = list(ADAPTERS) if arg == "ALL" else [k for k in ADAPTERS if k[:2] in arg.split(",") or k.upper() in arg.split(",")]
    load(want)
