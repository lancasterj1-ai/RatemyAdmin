#!/usr/bin/env python3
"""Rate My Admin scraper.

  python rma.py ccd  --schools ccd_sch.csv --districts ccd_lea.csv   # step 1: national school/district list
  python rma.py crawl --states NJ,NY --limit 500                       # step 2: find admins on district/school sites
  python rma.py export                                                 # step 3: admins.json + domains.json for the site

Step 1 input: the NCES Common Core of Data "Directory" files (school + LEA), CSV,
from https://nces.ed.gov/ccd/files.asp (pick the newest year). They list every
public school and district with its website, but not administrator names.
Step 2 visits each district/school website, finds the staff / administration /
leadership pages and pulls name + title pairs, keeping only admin roles.
"""
import argparse, asyncio, csv, json, re, sqlite3, sys, time, urllib.parse, urllib.robotparser
from collections import defaultdict
from pathlib import Path

from roles import classify, looks_like_name, clean_name, clean_title, fix_split_name, name_key

DB = Path(__file__).with_name("rma.sqlite")
UA = "RateMyAdminBot/0.1 (+contact: claudelanks@gmail.com)"
STAFF_LINK = re.compile(r"\b(administration|administrators|leadership|our team|staff directory|"
                        r"staff|directory|central office|superintendent|principal'?s? (page|message|corner)|"
                        r"about us|departments|offices|contact)\b", re.I)
STAFF_HREF = re.compile(r"(admin|leadership|staff|directory|central-office|superintendent|principal|about|departments|contact)", re.I)

def db():
    con = sqlite3.connect(DB, timeout=120)   # wait instead of failing if another run is writing
    con.execute("pragma journal_mode=wal")    # lets a crawl and an import/export run side by side
    con.executescript("""
    create table if not exists orgs(id text primary key, kind text, name text, district_id text,
        district text, city text, state text, website text, crawled_at real, status text);
    create table if not exists admins(id integer primary key, org_id text, name text, title text,
        role text, email_domain text, source_url text, found_at real,
        unique(org_id, name, role));
    create table if not exists pages(url text primary key, org_id text, fetched_at real, status int);
    create index if not exists orgs_district on orgs(district_id, kind);
    """)
    for sql in ("alter table admins add column source text default 'scrape'",
                "alter table orgs add column sup_at real"):   # when the supervisor pass last visited a district
        try:
            con.execute(sql)
        except sqlite3.OperationalError:
            pass
    return con

# ---------- step 1: NCES CCD ----------
def pick(row, *names):
    for n in names:
        if n in row and row[n] and row[n] not in ("M", "N", "-1", "†"):
            return row[n].strip()
    return ""

def norm_url(u):
    u = (u or "").strip()
    if not u or u.lower() in ("m", "n", "none"):
        return ""
    if not u.startswith("http"):
        u = "https://" + u.lstrip("/")
    return u

def find_ccd():
    """Find the NCES school and district directory CSVs (unzipping if needed)
    in this folder, its subfolders, or ~/Downloads, by their column headers."""
    import zipfile
    here = Path(__file__).parent
    places = [here, Path.home() / "Downloads"]
    for base in places:
        for z in list(base.glob("ccd*.zip")) + list(base.glob("*/ccd*.zip")):
            try:
                with zipfile.ZipFile(z) as zf:
                    for m in zf.namelist():
                        if m.lower().endswith(".csv") and not (here / Path(m).name).exists():
                            (here / Path(m).name).write_bytes(zf.read(m))
                            print("unzipped", Path(m).name, "from", z.name)
            except zipfile.BadZipFile:
                pass
    sch = lea = None
    for base in places:
        for p in sorted(list(base.glob("*.csv")) + list(base.glob("*/*.csv")), key=lambda p: -p.stat().st_mtime):
            try:
                head = p.open(encoding="latin-1").readline().upper()
            except OSError:
                continue
            cols = [c.strip().strip('"') for c in head.split(",")]
            if "NCESSCH" in cols and "WEBSITE" in cols and not sch:
                sch = p
            elif "LEAID" in cols and "NCESSCH" not in cols and "WEBSITE" in cols and not lea:
                lea = p
    return sch, lea

def cmd_ccd(a):
    con = db()
    n = 0
    if not (a.schools and Path(a.schools).exists() and a.districts and Path(a.districts).exists()):
        s, l = find_ccd()
        a.schools = a.schools if a.schools and Path(a.schools).exists() else s
        a.districts = a.districts if a.districts and Path(a.districts).exists() else l
    if not a.schools or not a.districts:
        print("Couldn't find the NCES directory files.\n"
              f"  School file:   {a.schools or 'MISSING'}\n  District file: {a.districts or 'MISSING'}\n"
              "Download the newest 'Directory' files for School and for Local Education Agency (CSV)\n"
              "from https://nces.ed.gov/ccd/files.asp into Downloads or this folder, then run again.")
        sys.exit(1)
    print("schools:", a.schools, "\ndistricts:", a.districts)
    with open(a.districts, newline="", encoding="latin-1") as f:
        for r in csv.DictReader(f):
            if pick(r, "SY_STATUS_TEXT", "SY_STATUS") in ("Closed", "2"):
                continue
            lid = pick(r, "LEAID")
            con.execute("insert or replace into orgs(id,kind,name,district_id,district,city,state,website,status) values(?,?,?,?,?,?,?,?,coalesce((select status from orgs where id=?),'new'))",
                        (f"L{lid}", "district", pick(r, "LEA_NAME"), lid, pick(r, "LEA_NAME"),
                         pick(r, "LCITY", "MCITY"), pick(r, "ST", "STABR"), norm_url(pick(r, "WEBSITE")), f"L{lid}"))
            n += 1
    with open(a.schools, newline="", encoding="latin-1") as f:
        for r in csv.DictReader(f):
            if pick(r, "SY_STATUS_TEXT", "SY_STATUS") in ("Closed", "2"):
                continue
            sid = pick(r, "NCESSCH")
            con.execute("insert or replace into orgs(id,kind,name,district_id,district,city,state,website,status) values(?,?,?,?,?,?,?,?,coalesce((select status from orgs where id=?),'new'))",
                        (f"S{sid}", "school", pick(r, "SCH_NAME"), pick(r, "LEAID"), pick(r, "LEA_NAME"),
                         pick(r, "LCITY", "MCITY"), pick(r, "ST", "STABR"), norm_url(pick(r, "WEBSITE")), f"S{sid}"))
            n += 1
    con.commit()
    print(f"loaded {n} orgs;", con.execute("select count(*) from orgs where website!=''").fetchone()[0], "have websites")

# ---------- step 2: crawl ----------
def extract_people(html, base_url):
    """Return [(name, title, email_domain)] from a staff-ish page."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, "html.parser")
    for t in soup(["script", "style", "noscript", "nav", "footer"]):
        t.decompose()
    out = []
    # A. table rows / cards: look at small blocks of text lines
    blocks = soup.select("tr, li, .staff, .card, .profile, .person, [class*=staff], [class*=directory], [class*=member], div, p")
    # smallest blocks first, so each person gets the title from their own card, not a neighbor's
    texts = [(b, b.get_text("\n")) for b in blocks]
    texts.sort(key=lambda bt: len(bt[1]))
    seen, named = set(), set()
    for b, text in texts:
        raw = [" ".join(l.split()).strip(" :|\u2013") for l in text.split("\n")]
        lines = []
        for l in raw:
            if lines and lines[-1].endswith("-") and l:
                lines[-1] += l          # rejoin "Horan-" + "Smith"
            elif l:
                lines.append(l)
        lines = [l.strip(" -") for l in lines][:8]
        if not (2 <= len(lines) <= 8) or sum(len(l) for l in lines) > 400:
            continue
        mail = b.select_one("a[href^=mailto]")
        dom = mail["href"].split("@")[-1].split("?")[0].lower() if mail and "@" in mail.get("href", "") else ""
        for i, l in enumerate(lines):
            if not looks_like_name(l) or clean_name(l) in named:
                continue
            near = [j for j in (i + 1, i - 1, i + 2, i - 2) if 0 <= j < len(lines)]
            for j in near:
                if looks_like_name(lines[j]):
                    break               # hit another person before finding a title
                role = classify(lines[j])
                if role:
                    nm = clean_name(l)
                    named.add(nm); seen.add((nm, role))
                    out.append((nm, clean_title(lines[j]), role, dom))
                    break
    # B. "Jane Doe, Principal" / "Principal: Jane Doe" on one line
    for line in soup.get_text("\n").split("\n"):
        line = " ".join(line.split())
        m = re.match(r"^(.{4,60}?)\s*[,–\-|]\s*(.{4,80})$", line) or re.match(r"^(.{4,80}?):\s*(.{4,60})$", line)
        if not m:
            continue
        x, y = m.groups()
        for name, title in ((x, y), (y, x)):
            role = classify(title)
            if role and looks_like_name(name):
                key = (clean_name(name), role)
                if key not in seen:
                    seen.add(key); out.append((clean_name(name), clean_title(title), role, ""))
    return out

def site_key(host):
    """Registered site: 'www.ramsey.k12.nj.us' -> 'ramsey.k12.nj.us', 'bcts.bergen.org' -> 'bergen.org'."""
    parts = host.lower().split(":")[0].removeprefix("www.").split(".")
    n = 4 if len(parts) >= 4 and parts[-3] == "k12" else 2
    return ".".join(parts[-n:])

GUESS_PATHS = ["/administration", "/staff", "/staff-directory", "/district/administration",
               "/about/administration", "/our-district/administration", "/departments/administration",
               "/leadership", "/about-us/administration", "/apps/staff/"]

# the supervisor pass looks for department and curriculum pages instead of the front office
SUP_LINK = re.compile(r"\b(departments?|curriculum|instruction|academics|programs|fine arts|performing arts|athletics|"
                      r"guidance|counseling|special services|student services|pupil services|bilingual|esl|ell|"
                      r"gifted|world languages|stem|administration|administrators|central office|staff directory|directory)\b", re.I)
SUP_HREF = re.compile(r"(department|curriculum|instruction|academic|program|arts|athletic|guidance|counsel|services|admin|directory|staff)", re.I)
SUP_PATHS = ["/departments", "/curriculum", "/curriculum-instruction", "/curriculum-and-instruction", "/academics",
             "/district/departments", "/our-district/departments", "/administration", "/staff-directory", "/athletics"]

def candidate_links(html, base, limit=6, sup=False):
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, "html.parser")
    site = site_key(urllib.parse.urlparse(base).netloc)
    links = []
    for a in soup.find_all("a", href=True):
        txt = " ".join(a.get_text(" ").split())
        try:   # one broken link (e.g. "http://[bad") must not stop the crawl
            href = urllib.parse.urljoin(base, a["href"]).split("#")[0]
            if not href.startswith("http") or site_key(urllib.parse.urlparse(href).netloc) != site:
                continue
        except ValueError:
            continue
        lk, hr = (SUP_LINK, SUP_HREF) if sup else (STAFF_LINK, STAFF_HREF)
        score = (2 if lk.search(txt) else 0) + (1 if hr.search(href) else 0)
        if score:
            links.append((score, href))
    links.sort(key=lambda x: -x[0])
    uniq = []
    for _, h in links:
        if h not in uniq:
            uniq.append(h)
    return uniq[:limit]

class Crawler:
    def __init__(self, con, concurrency, per_host_delay, browser=False, sup=False):
        import httpx
        self.sup = sup
        self.con, self.sem = con, asyncio.Semaphore(concurrency)
        self.delay, self.last = per_host_delay, defaultdict(float)
        self.robots = {}
        self.client = httpx.AsyncClient(headers={"User-Agent": UA, "Accept": "text/html,*/*"},
                                        timeout=20, follow_redirects=True)
        self.browser, self.pw, self.br = browser, None, None

    async def start_browser(self):
        from playwright.async_api import async_playwright
        self.pw = await async_playwright().start()
        self.br = await self.pw.chromium.launch()

    async def close(self):
        await self.client.aclose()
        if self.br:
            await self.br.close(); await self.pw.stop()

    async def allowed(self, url):
        p = urllib.parse.urlparse(url); root = f"{p.scheme}://{p.netloc}"
        if root not in self.robots:
            rp = urllib.robotparser.RobotFileParser()
            try:
                r = await self.client.get(root + "/robots.txt")
                rp.parse(r.text.splitlines() if r.status_code == 200 else [])
            except Exception:
                rp.parse([])
            self.robots[root] = rp
        return self.robots[root].can_fetch(UA, url)

    async def get(self, url, org_id):
        """Returns (html, final_url) or (None, None). Follows redirects; with --browser, runs the page's JavaScript."""
        host = urllib.parse.urlparse(url).netloc
        if not await self.allowed(url):
            return None, None
        wait = self.last[host] + self.delay - time.time()
        if wait > 0:
            await asyncio.sleep(wait)
        self.last[host] = time.time()
        if self.br:
            page = await self.br.new_page(user_agent=UA)
            try:
                r = await page.goto(url, timeout=30000, wait_until="domcontentloaded")
                try:
                    await page.wait_for_load_state("networkidle", timeout=8000)
                except Exception:
                    pass
                code = r.status if r else -1
                self.con.execute("insert or replace into pages values(?,?,?,?)", (url, org_id, time.time(), code))
                return (await page.content(), page.url) if code < 400 else (None, None)
            except Exception:
                self.con.execute("insert or replace into pages values(?,?,?,?)", (url, org_id, time.time(), -1))
                return None, None
            finally:
                await page.close()
        try:
            r = await self.client.get(url)
            self.con.execute("insert or replace into pages values(?,?,?,?)", (url, org_id, time.time(), r.status_code))
            if r.status_code == 200 and "html" in r.headers.get("content-type", ""):
                return r.text, str(r.url)
        except Exception:
            self.con.execute("insert or replace into pages values(?,?,?,?)", (url, org_id, time.time(), -1))
        return None, None

    async def home(self, url, oid):
        """Try the listed address, then https / www / the parent site (bcts.bergen.org -> bergen.org)."""
        p = urllib.parse.urlparse(url)
        host = p.netloc.removeprefix("www.")
        tries = [url, f"https://{host}", f"https://www.{host}"]
        if site_key(host) != host:
            tries += [f"https://{site_key(host)}", f"https://www.{site_key(host)}"]
        seen = set()
        for t in tries:
            if t in seen:
                continue
            seen.add(t)
            html, final = await self.get(t, oid)
            if html:
                return html, final
        return None, None

    async def org(self, oid, url):
        try:
            return await self._org(oid, url)
        except Exception as e:   # a bad site is recorded and skipped, never fatal
            print(f"  skipped org {oid}: {type(e).__name__}: {str(e)[:120]}", flush=True)
            if self.sup:
                self.con.execute("update orgs set sup_at=? where id=?", (time.time(), oid))
            else:
                self.con.execute("update orgs set crawled_at=?, status='error' where id=?", (time.time(), oid))
            self.con.commit()
            return 0

    async def _org(self, oid, url):
        async with self.sem:
            found = 0
            home, base = await self.home(url, oid)
            if home:
                pages = [(base, home)]
                cap = 12 if self.sup else 8
                links = candidate_links(home, base, limit=8 if self.sup else 6, sup=self.sup)
                if len(links) < 2:   # menu built by JavaScript or hidden: try the usual addresses
                    root = "{0.scheme}://{0.netloc}".format(urllib.parse.urlparse(base))
                    links += [root + g for g in (SUP_PATHS if self.sup else GUESS_PATHS)]
                fetched = 0
                for link in links:
                    if fetched >= cap:
                        break
                    h, final = await self.get(link, oid)
                    if h:
                        fetched += 1
                        pages.append((final, h))
                        for sub in candidate_links(h, final, limit=4 if self.sup else 3, sup=self.sup):   # one level deeper: Administration -> Staff
                            if sub not in links and fetched < cap and (self.sup or "admin" in sub.lower()):
                                links.append(sub)
                for purl, h in pages:
                    for name, title, role, dom in extract_people(h, purl):
                        self.con.execute("insert or ignore into admins(org_id,name,title,role,email_domain,source_url,found_at) values(?,?,?,?,?,?,?)",
                                         (oid, name, title, role, dom, purl, time.time()))
                        found += 1
            if self.sup:   # leave the main crawl's status alone; just note the visit
                self.con.execute("update orgs set sup_at=? where id=?", (time.time(), oid))
                self.con.commit()
                return found
            status = "ok" if found else ("empty" if home else "unreachable")
            if self.br and not found:
                status += "_browser"   # already retried with a real browser: --retry skips it next time
            self.con.execute("update orgs set crawled_at=?, status=? where id=?", (time.time(), status, oid))
            self.con.commit()
            return found

async def crawl(a):
    con = db()
    if a.supervisors:   # districts the supervisor pass hasn't visited, biggest first
        q = ("select o.id, o.website from orgs o where o.kind='district' and o.website!='' and o.sup_at is null"
             " and coalesce(o.status,'') not like 'unreachable%'")
    else:
        q = "select id, website from orgs where website!='' and status in ('new'" + (",'unreachable','empty'" if a.retry else "") + ")"
    if a.name:
        q += " and (name like ? or district like ?)"
    args = [f"%{a.name}%", f"%{a.name}%"] if a.name else []
    if a.states:
        st = a.states.upper().split(",")
        q += f" and state in ({','.join('?'*len(st))})"; args += st
    q += (" order by (select count(*) from orgs s where s.kind='school' and s.district_id=o.district_id) desc limit ?"
          if a.supervisors else " order by kind='school', id limit ?"); args.append(a.limit)
    rows = con.execute(q, args).fetchall()
    if not rows:
        print("Nothing to crawl. Run `python rma.py ccd` first so the school list is loaded.")
        return
    print(f"crawling {len(rows)} schools and districts…", flush=True)
    c = Crawler(con, 4 if a.browser else a.concurrency, a.delay, a.browser, sup=a.supervisors)
    if a.browser:
        await c.start_browser()
    t0, total = time.time(), 0
    stop_at = t0 + a.max_minutes * 60 if a.max_minutes else None
    for i in range(0, len(rows), 200):
        if stop_at and time.time() > stop_at:
            print("time limit reached; the rest continues next run", flush=True)
            break
        res = await asyncio.gather(*(c.org(o, u) for o, u in rows[i:i + 200]))
        total += sum(res)
        print(f"{i + len(res)}/{len(rows)} orgs, {total} admins, {time.time() - t0:.0f}s", flush=True)
    await c.close()

def cmd_crawl(a):
    asyncio.run(crawl(a))

# ---------- step 3: export ----------
SCHOOL_WORDS = set("school schools elementary middle high intermediate primary academy the of and at for "
                   "public charter community upper lower early learning center no".split())

def host_of(u):
    return urllib.parse.urlparse(u or "").netloc.lower().removeprefix("www.")

# school names that land in a "person" column ("Ackerman Elementary School", "Rocketship Discovery Prep")
NOT_PERSON = re.compile(r"\b(school|academy|elementary|prep|institute|program|campus|charter|district|sch|jr-sr|k-?12|department|departments)\b|^select |contact$", re.I)
_NICK = None


def same_person(a, b):
    """'Mike Candela' / 'Michael Candela', 'Jess Smith' / 'Jessica Smith', 'Merita Euell' / 'Merita Eull'."""
    global _NICK
    if _NICK is None:
        _NICK = defaultdict(set)
        f = Path(__file__).parent / "sources" / "nicknames.csv"
        if f.exists():
            for r in csv.DictReader(open(f, encoding="utf-8")):
                x, y = r["name1"].lower(), r["name2"].lower()
                _NICK[x].add(y); _NICK[y].add(x)
    def parts(n):
        w = [x for x in re.findall(r"[a-z'\-]+", n.lower()) if len(x) > 1 and x not in ("jr", "sr", "ii", "iii")]
        return (w[0], w[-1]) if len(w) >= 2 else (None, None)
    (f1, l1), (f2, l2) = parts(a), parts(b)
    if not f1 or not f2:
        return False
    same_first = f1 == f2 or f2 in _NICK[f1] or (min(len(f1), len(f2)) >= 3 and (f1.startswith(f2) or f2.startswith(f1)))
    if not same_first:
        return False
    if l1 == l2:
        return True
    if f1 != f2 or min(len(l1), len(l2)) < 4 or abs(len(l1) - len(l2)) > 1:
        return False
    # one letter added, dropped or changed
    i = 0
    while i < min(len(l1), len(l2)) and l1[i] == l2[i]:
        i += 1
    return l1[i + 1:] == l2[i + 1:] or l1[i + 1:] == l2[i:] or l1[i:] == l2[i + 1:]


def school_mentioned(school, *texts):
    """True when a distinctive word of the school's name appears in the title or page URL."""
    keys = [w for w in re.findall(r"[a-z0-9]+", school.lower()) if w not in SCHOOL_WORDS and (len(w) >= 4 or w.isdigit())]
    blob = " ".join(t.lower() for t in texts)
    return any(re.search(rf"(?<![a-z0-9]){re.escape(k)}(?![a-z0-9])", blob) for k in keys)

RANK = {"superintendent": 0, "central_office": 1, "principal": 2, "assistant_principal": 3, "supervisor": 4}
GENERIC_HOST = re.compile(r"(^|\.)(gmail\.com|yahoo\.com|aol\.com|hotmail\.com|outlook\.com|icloud\.com|comcast\.net|verizon\.net|optonline\.net|att\.net|sboffice\.com|google\.com|sharpschool\.com|weebly\.com|wixsite\.com|edlio\.com|"
                          r"finalsite\.net|gov|edu)$|rutgers", re.I)

def fix_case(n):
    """'KENDRA HOUSER' -> 'Kendra Houser', 'mary o'neil-mcdonald' -> 'Mary O'Neil-McDonald'"""
    n = n.title()
    return re.sub(r"\bMc([a-z])", lambda m: "Mc" + m.group(1).upper(), n)

def cmd_njdoe(a):
    import njdoe
    njdoe.load(db(), a.districts, a.schools)

def cmd_export(a):
    con = db()
    dist = {r[0]: r[1:] for r in con.execute("select district_id, name, website from orgs where kind='district'")}
    only = {r[0]: (r[1], r[2]) for r in con.execute("select district_id, min(name), min(id) from orgs where kind='school' group by district_id having count(*)=1")}
    schools_in = defaultdict(list)   # district -> [(org id, school name)]
    for oid_, did_, n_ in con.execute("select id, district_id, name from orgs where kind='school'"):
        schools_in[did_].append((oid_, n_))
    rows = con.execute("""select a.name,a.title,a.role,a.email_domain,a.source_url,a.found_at,
                                 o.kind,o.name,o.district_id,o.district,o.city,o.state,o.website,
                                 coalesce(a.source,'scrape'),o.id
                          from admins a join orgs o on o.id=a.org_id
                          order by coalesce(a.source,'scrape')='state'""").fetchall()   # state rows last, so they win
    best, domains, dropped = {}, defaultdict(set), 0
    official_supt = defaultdict(set)
    for name, title, role, dom, src, ts, kind, oname, did, district, city, st, web, source, oid in rows:
        if name.isupper() or name.islower():
            name = fix_case(name)
        if source == "state":
            if role == "superintendent":
                official_supt[(st, did)].add(name_key(name))
            elif role == "supervisor":      # state files get the same supervisor rule as crawled pages
                role = classify(title)
        else:
            # re-check with the current filters so old crawls benefit from fixes
            name, title = fix_split_name(name, clean_title(title))
            role = classify(title)
        if not role or (source != "state" and not looks_like_name(name)) or NOT_PERSON.search(name) \
                or re.sub(r"\W+", "", name.lower()) == re.sub(r"\W+", "", (oname or "").lower()):
            dropped += 1
            continue
        dname, dweb = dist.get(did, (district, ""))
        school = oname if kind == "school" else ""
        school_id = oid if kind == "school" else ""
        if school and source not in ("state", "county"):   # official directories name each person's school directly
            shared = host_of(web) == host_of(dweb) or host_of(src) == host_of(dweb)
            if role in ("superintendent", "central_office"):
                school = ""                       # district-level people belong to the district
            elif shared and not school_mentioned(school, title, src):
                school = ""                       # found on the shared district site: school unknown
            if not school:
                school_id = ""
        if not school and role in ("principal", "assistant_principal", "supervisor") and did in only:
            school, school_id = only[did]         # one-school district (most charters)
        key = (st, did, name_key(name))
        rec = {"name": name, "title": title, "role": role, "school": school, "district": dname or district,
               "schoolId": school_id, "districtId": did,
               "city": city, "state": st, "source": source, "sourceUrl": src,
               "scrapedAt": time.strftime("%Y-%m-%d", time.localtime(ts))}
        old = best.get(key)
        if source == "state" and old and old["school"] and not school:
            rec["school"], rec["schoolId"] = old["school"], old["schoolId"]
        if source == "state" or (old and old.get("source") == "state"):
            if source == "state" and (not old or old.get("source") != "state" or RANK[role] <= RANK[old["role"]]):
                best[key] = rec
        elif (not old or RANK[role] < RANK[old["role"]]
                or (role == old["role"] and ((school and not old["school"]) or len(name) > len(old["name"])))):
            if old and old["school"] and not school and role == old["role"]:
                rec["school"], rec["schoolId"] = old["school"], old["schoolId"]
            best[key] = rec
        for d in filter(None, (dom, host_of(web))):
            d = d.strip().replace("%20", "")
            if d and not GENERIC_HOST.search(d):
                domains[st].add(d)
    # where the state names the superintendent, drop scraped "superintendents" it doesn't list (usually former ones)
    for k in [k for k, r in best.items() if r["role"] == "superintendent" and r["source"] != "state"
              and official_supt.get(k[:2]) and k[2] not in official_supt[k[:2]]]:
        del best[k]
    # a school the state already names a principal for keeps a scraped principal only when
    # the title says which school (or co-principal / campus); otherwise it was usually picked up
    # from a shared district page and belongs to a sibling school or the district
    state_princ = {r["schoolId"] for r in best.values() if r["role"] == "principal" and r["source"] == "state"}
    moved = 0
    for r in best.values():
        if r["role"] != "principal" or r["source"] == "state" or r["schoolId"] not in state_princ:
            continue
        if school_mentioned(r["school"], r["title"]) or re.search(r"\bco-?\s*principal|campus", r["title"], re.I):
            continue
        named = [(i, n) for i, n in schools_in[r["districtId"]] if school_mentioned(n, r["title"])]
        r["schoolId"], r["school"] = named[0] if len(named) == 1 else ("", "")
        moved += 1
    # the same person listed twice under slightly different names: keep the state's version, else the longer name
    groups, merged = defaultdict(list), 0
    for k, r in best.items():
        groups[(k[0], k[1], r["schoolId"], r["role"])].append(k)
    for ks in groups.values():
        if len(ks) < 2:
            continue
        for i, ka in enumerate(ks):
            for kb in ks[i + 1:]:
                if ka not in best or kb not in best or not same_person(best[ka]["name"], best[kb]["name"]):
                    continue
                ra, rb = best[ka], best[kb]
                keep_a = (ra["source"] == "state") > (rb["source"] == "state") or \
                    ((ra["source"] == "state") == (rb["source"] == "state") and len(ra["name"]) >= len(rb["name"]))
                del best[kb if keep_a else ka]
                merged += 1
    print(f"merged {merged} duplicate listings of the same person")
    admins = []
    for (st, did, n), r in best.items():
        r["id"] = re.sub(r"[^a-z0-9]+", "-", f"{st}-{did}-{n}-{r['role']}".lower()).strip("-")[:120]
        admins.append(r)
    Path(a.out).mkdir(exist_ok=True)
    Path(a.out, "admins.json").write_text(json.dumps(admins, indent=0))
    Path(a.out, "domains.json").write_text(json.dumps({k: sorted(v) for k, v in domains.items()}))
    by = defaultdict(int)
    for x in admins:
        by[x["role"]] += 1
    print(f"moved {moved} scraped principals off schools the state already covers")
    print(f"wrote {len(admins)} admins ({len(rows)} raw rows, {dropped} filtered out, rest merged as duplicates)", dict(by))

def cmd_stats(a):
    con = db()
    for row in con.execute("select state, count(*), sum(status='ok'), sum(status='empty'), sum(status='unreachable'), sum(status='new') from orgs group by state order by state"):
        print(*row, sep="\t")

if __name__ == "__main__":
    p = argparse.ArgumentParser()
    s = p.add_subparsers(dest="cmd", required=True)
    c = s.add_parser("ccd"); c.add_argument("--schools"); c.add_argument("--districts")
    c = s.add_parser("crawl"); c.add_argument("--states"); c.add_argument("--limit", type=int, default=1000)
    c.add_argument("--concurrency", type=int, default=40); c.add_argument("--delay", type=float, default=1.5)
    c.add_argument("--retry", action="store_true", help="also re-crawl sites that came back empty or unreachable")
    c.add_argument("--browser", action="store_true", help="run each page's JavaScript (slower; needs: pip install playwright && playwright install chromium)")
    c.add_argument("--max-minutes", type=float, default=0, help="stop starting new batches after this many minutes")
    c.add_argument("--supervisors", action="store_true", help="revisit districts for department and curriculum pages, largest first")
    c.add_argument("--name", help="only orgs whose name or district contains this text, e.g. Ramsey")
    c = s.add_parser("export"); c.add_argument("--out", default="out")
    s.add_parser("stats")
    c = s.add_parser("njdoe"); c.add_argument("districts"); c.add_argument("schools", nargs="?")
    a = p.parse_args()
    {"ccd": cmd_ccd, "crawl": cmd_crawl, "export": cmd_export, "stats": cmd_stats, "njdoe": cmd_njdoe}[a.cmd](a)
