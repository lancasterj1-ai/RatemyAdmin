"""General-purpose adapter: reads a state directory file whose layout it hasn't seen, by recognising
name, title and id columns from their headers. Each state below is a few lines of configuration.
Every run prints the columns it found, so a state whose file changes shows up in the log.
"""
import io, re
from urllib.parse import urljoin

from adapters import Ids, person, get, table, aspnet_post, classify, UA  # noqa: F401

NOT_PERSON = re.compile(r"school|district|building|org|entity|lea\b|county|city|facility|site|campus|corporation|division|"
                        r"agency|street|address|mail|phone|fax|web|e-?mail|zip|state|region|type|grade|level|status", re.I)
ROLE_WORDS = [("superintendent", "Superintendent"), ("supt", "Superintendent"), ("principal", "Principal"),
              ("prin", "Principal"), ("chief", "Chief administrator"), ("director", "Director"),
              ("administrator", "Administrator"), ("admin", "Administrator"), ("head", "Head of school"), ("", "")]


def col(cols, must, avoid=None):
    for c in cols:
        lc = c.lower()
        if all(re.search(m, lc) for m in must) and not (avoid and re.search(avoid, lc)):
            return c
    return None


def groups(cols):
    """[(first, last, full, default title)] — one per person a row holds."""
    out, used = [], set()
    for word, title in ROLE_WORDS:
        w = rf"\b{word}" if word else r"."
        f = col([c for c in cols if c not in used], [w, r"first|fname|^f name"])
        l = col([c for c in cols if c not in used], [w, r"last|lname|^l name|surname"])
        full = None
        if not (f and l):
            full = col([c for c in cols if c not in used], [w, r"name$|name\b|^" + word + r"$"], avoid=r"first|last|middle|school|district|building|org|entity|county|city|site|lea|facility|corporation|division|agency|sau") if word else \
                col([c for c in cols if c not in used], [r"^(full )?name$|^contact name$|^administrator$|^person$"])
            f = l = None
        if (f and l) or full:
            out.append((f, l, full, title))
            used.update(x for x in (f, l, full) if x)
            if not word:
                break
    return out


def auto(ids, st, rows, default=None, kind=None, show=True):
    """Yield (org, name, title, role) from rows with unknown column names."""
    if not rows:
        print(f"  {st}: no rows"); return
    cols = list(rows[0])
    gs = groups(cols)
    c_title = col(cols, [r"title|position|role|job|assignment"], avoid=r"name|first|last|salutation|begin|expire|date")
    c_nces_s = col(cols, [r"nces"], avoid=r"dist|lea|agency|corp")
    c_nces_d = col(cols, [r"nces"], avoid=r"school|sch\b|building|site")
    c_sch = col(cols, [r"school|building|site|campus|bldg|attendance center", r"number|code|\bid\b|\bno\b|num|#"], avoid=r"nces")
    c_dist = col(cols, [r"district|\blea\b|corporation|division|county.?district|\bsau\b|\bdist\b|agency|aun|irn", r"number|code|\bid\b|\bno\b|num|#|aun|irn"], avoid=r"nces|congress|legislat|senat|house")
    c_sname = col(cols, [r"school|building|site|campus|attendance center|facility"], avoid=r"number|code|\bid\b|type|level|grade|principal|first|last|nces|phone|mail|addr|web|zip")
    c_dname = col(cols, [r"district|\blea\b|corporation|division|agency"], avoid=r"number|code|\bid\b|type|first|last|nces|phone|mail|addr|web|zip|superintendent")
    c_city = col(cols, [r"city"], avoid=r"mail")
    if show:
        print(f"  {st} columns: {cols[:40]}")
        print(f"  {st} picked: people={gs} title={c_title} nces={c_nces_s}/{c_nces_d} ids={c_sch}/{c_dist} names={c_sname}/{c_dname} city={c_city}")
        for r in rows[:2]:
            print("   ", {k: v for k, v in list(r.items())[:24]})
    for r in rows:
        for f, l, full, gtitle in gs:
            name = person(r.get(f), r.get(l)) if f else person(r.get(full))
            title = " ".join((r.get(c_title) or "").split()) if c_title else ""
            title = title or gtitle or default or ""
            if title.isupper():
                title = title.title()
            role = classify(title) or ({"Superintendent": "superintendent", "Principal": "principal",
                                         "Head of school": "principal"}.get(gtitle or default or ""))
            if not role and re.search(r"\b(director|chief|coordinator of|administrator)\b", title, re.I) and \
                    not re.search(r"board|secretary|clerk|athletic|food|transport|maint|police|security|nurse|health|payroll|purchas|custod|bus\b", title, re.I):
                role = "central_office"
            school_level = role in ("principal", "assistant_principal") or kind == "school"
            dist_code = r.get(c_dist) if c_dist else ""
            org = None
            if school_level:
                sc = r.get(c_sch) if c_sch else ""
                org = (ids.org(r.get(c_nces_s)) if c_nces_s else None) or \
                      (ids.state(st, "S", f"{dist_code}{sc}") if sc and dist_code else None) or \
                      (ids.state(st, "S", f"{dist_code}-{sc}") if sc and dist_code else None) or \
                      (ids.state(st, "S", sc) if sc else None)
                if not org and c_sname:
                    lea = ids.state(st, "L", dist_code) if dist_code else None
                    org = ids.named(st, "S", r.get(c_sname), r.get(c_city) if c_city else None, lea[1:] if lea else None)
            if not org:
                org = (ids.org(r.get(c_nces_d)) if c_nces_d else None) or (ids.state(st, "L", dist_code) if dist_code else None) or \
                      (ids.named(st, "L", r.get(c_dname), r.get(c_city) if c_city else None) if c_dname else None)
                if org and school_level and kind == "school" and role not in ("principal", "assistant_principal"):
                    pass
            yield org, name, title, role


def html_rows(html, min_cols=3):
    """The largest table on a page, as dicts."""
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(html, "lxml") if _has_lxml() else BeautifulSoup(html, "html.parser")
    best = None
    for t in soup.find_all("table"):
        trs = t.find_all("tr")
        if len(trs) > (len(best.find_all("tr")) if best else 1):
            best = t
    if not best:
        return []
    trs = best.find_all("tr")
    head = [" ".join(c.get_text(" ").split()) for c in trs[0].find_all(["th", "td"])]
    out = []
    for tr in trs[1:]:
        cells = [" ".join(c.get_text(" ").split()) for c in tr.find_all(["td", "th"])]
        if len(cells) >= min_cols:
            out.append(dict(zip(head, cells)))
    return out


def _has_lxml():
    try:
        import lxml  # noqa: F401
        return True
    except ImportError:
        return False


def find_link(page_url, rx):
    html = get(page_url).text
    for m in re.finditer(r'href="([^"]+)"[^>]*>(.*?)</a>', html, re.I | re.S):
        href, text = m.group(1), re.sub(r"<[^>]+>", " ", m.group(2))
        if re.search(rx, href + " " + text, re.I):
            return urljoin(page_url, href.replace("&amp;", "&"))
    return None


def aspnet_export(url, choose=None, button=r"export|download", check_all=False, extra=None):
    """Fill an ASP.NET form: optionally tick every checkbox, set selects by visible text, press the export button."""
    from bs4 import BeautifulSoup
    import httpx
    with httpx.Client(headers={"User-Agent": UA}, follow_redirects=True, timeout=300) as c:
        soup = BeautifulSoup(c.get(url).text, "html.parser")
        data = {i["name"]: i.get("value", "") for i in soup.select("input[type=hidden][name]")}
        for sel in soup.select("select[name]"):
            opts = sel.find_all("option")
            pick = None
            for label, want in (choose or {}).items():
                if re.search(label, sel.get("name", ""), re.I):
                    pick = next((o for o in opts if re.search(want, o.get_text(), re.I)), None)
            pick = pick or sel.find("option", selected=True) or (opts[0] if opts else None)
            if pick is not None:
                data[sel["name"]] = pick.get("value", pick.get_text())
        if check_all:
            for cb in soup.select("input[type=checkbox][name]"):
                data[cb["name"]] = cb.get("value") or "on"
        for rb in soup.select("input[type=radio][checked][name]"):
            data[rb["name"]] = rb.get("value", "")
        btn = next((b for b in soup.select("input[type=submit][name],input[type=image][name]")
                    if re.search(button, (b.get("value") or "") + " " + b.get("name", ""), re.I)), None)
        if btn is None:
            raise RuntimeError("no export button found")
        if btn.get("type") == "image":
            data[btn["name"] + ".x"] = "5"; data[btn["name"] + ".y"] = "5"
        else:
            data[btn["name"]] = btn.get("value", "")
        data.update(extra or {})
        r = c.post(url, data=data)
        r.raise_for_status()
        return r


# ---------- per-state configuration ----------
def make(st, sources):
    """sources: list of (fetch, kind, default title, table options). fetch() returns bytes or rows."""
    def adapter(ids):
        urls = []
        for fetch, kind, default, opts in sources:
            try:
                got, url = fetch()
            except Exception as e:
                print(f"  {st}: could not fetch a source: {type(e).__name__}: {str(e)[:200]}")
                continue
            urls.append(url)
            rows = got if isinstance(got, list) else table(got, **opts)
            yield from ((o, n, t, r, url) for o, n, t, r in auto(ids, st, rows, default, kind))
        adapter.url = urls[0] if urls else ""
    adapter.multi = True
    return adapter


def file(url):
    return lambda: (get(url).content, url)


def linked(page, rx):
    def f():
        u = find_link(page, rx)
        if not u:
            raise RuntimeError(f"no link matching {rx} on {page}")
        return get(u).content, u
    return f


def html_page(url):
    return lambda: (html_rows(get(url).text), url)


def posted(url, **kw):
    return lambda: (aspnet_export(url, **kw).content, url)


def mn_contacts(word):
    def f():
        page = "https://pub.education.mn.gov/MdeOrgView/contact/contactTypeList"
        u = find_link(page, word)
        if not u:
            raise RuntimeError("no MN contact list for " + word)
        html = get(u).text
        csv_link = re.search(r'href="([^"]+(?:format=csv|\.csv|export)[^"]*)"', html, re.I)
        if csv_link:
            return get(urljoin(u, csv_link.group(1).replace("&amp;", "&"))).content, u
        return html_rows(html), u
    return f


STATES = {
    "IA": [(file("https://educate.iowa.gov/media/13351/download?inline"), "district", "Superintendent", {}),
           (file("https://educate.iowa.gov/media/13350/download?inline"), "school", "Principal", {})],
    "NV": [(linked("https://doe.nv.gov/school-and-district-information", r"school_directory.*\.xlsx"), "school", "Principal", {})],
    "OK": [(linked("https://oklahoma.gov/education/resources/state-school-directory.html", r"OnlineDirectorySiteList\.xlsx"), "school", "Principal", {}),
           (linked("https://oklahoma.gov/education/resources/state-school-directory.html", r"EOYOnlineDirectoryDistrictList\.xlsx"), "district", "Superintendent", {})],
    "SD": [(linked("https://doe.sd.gov/ofm/edudir.aspx", r"Principal\.xlsx"), "school", "Principal", {}),
           (linked("https://doe.sd.gov/ofm/edudir.aspx", r"SupsAdmin\.xlsx"), "district", "Superintendent", {})],
    "VT": [(linked("https://education.vermont.gov/documents/directory-principals-by-school", r"principals.*\.xlsx"), "school", "Principal", {})],
    "CT": [(file("https://data.ct.gov/api/views/9k2y-kqxn/rows.csv?accessType=DOWNLOAD"), "school", None, {})],
    "WA": [(posted("https://eds.ospi.k12.wa.us/directoryeds.aspx", choose={"ReportType": "^School$"}, button="excel"), "school", "Principal", {}),
           (posted("https://eds.ospi.k12.wa.us/directoryeds.aspx", choose={"ReportType": "^District$"}, button="excel"), "district", "Superintendent", {})],
    "PA": [(posted("https://www.edna.pa.gov/Screens/Extracts/wfExtractPublicSchools.aspx", check_all=True, button="export"), "school", "Principal", {})],
    "MI": [(posted("https://cepi.state.mi.us/eem/publicdatasets.aspx", check_all=True, choose={"Format": "^CSV$"}, button="download"), "school", None, {})],
    "AR": [(html_page("https://adedata.arkansas.gov/spd/Home/DirectoryAll"), "school", None, {})],
    "MT": [(html_page("https://apps.opi.mt.gov/OPIReportingCenter/frmCentralDirectory.aspx?ProcName=procCentralDirectorySystemStaffBySystem&ScreenTitle=District%20Superintendents&SelectRole=1&Role=SU"), "district", "Superintendent", {}),
           (html_page("https://apps.opi.mt.gov/OPIReportingCenter/frmCentralDirectory.aspx?ProcName=procCentralDirectorySchoolStaffBySchool&ScreenTitle=Principals&SelectRole=1&Role=PR"), "school", "Principal", {})],
    "MN": [(mn_contacts(r"^Superintendent|>Superintendent<|Superintendent$"), "district", "Superintendent", {}),
           (mn_contacts(r"Principal"), "school", "Principal", {})],
}
