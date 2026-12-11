"""Probe state directory sources: download each file (or open each form page) and print what it holds,
so adapters can be written against the real columns. Runs in GitHub Actions, which can reach state sites.

  python states/probe.py [CA,TX,...]
"""
import asyncio, csv, io, json, re, sys, urllib.parse, urllib.robotparser
from pathlib import Path

import httpx

UA = "RateMyAdminBot/0.1 (+https://github.com/lancasterj1-ai/RatemyAdmin)"
OUT = Path("probe"); OUT.mkdir(exist_ok=True)

SOURCES = {
    "CA": ["https://www.cde.ca.gov/schooldirectory/report?rid=dl1&tp=txt"],
    "IL": ["https://www.isbe.net/_layouts/Download.aspx?SourceUrl=/Documents/dir_ed_entities.xls"],
    "IN": ["https://www.in.gov/doe/it/data-center-and-reports/Data-Files/2026-2027-school-directory-2026-10-22.xlsx",
           "https://www.in.gov/doe/it/data-center-and-reports/"],
    "VA": ["https://www.va-doeapp.com/Download.aspx?n=School+Listing",
           "https://www.va-doeapp.com/Download.aspx?n=Superintendents",
           "https://www.doe.virginia.gov/about-vdoe/virginia-school-directories"],
    "NY": ["https://www.nysed.gov/content/directory-public-and-non-public-schools-and-administrators-new-york-state",
           "https://www.p12.nysed.gov/irs/schoolDirectory/"],
    "MN": ["https://pub.education.mn.gov/MdeOrgView/"],
    "TX": ["https://tealprod.tea.state.tx.us/Tea.AskTed.Web/Forms/DownloadFile2.aspx",
           "https://tealprod.tea.state.tx.us/Tea.AskTed.Web/Forms/DownloadFile.aspx"],
    "OH": ["https://oeds.education.ohio.gov/dataextract"],
    "PA": ["https://www.edna.pa.gov/Screens/Extracts/wfExtractEntitiesAdmin.aspx"],
    "MO": ["https://dese.mo.gov/school-directory/data-downloads",
           "https://apps.dese.mo.gov/MCDS/Reports/SSRS_Print.aspx?ReportId=9cebc711-eb02-48bd-ae0e-47f11d8ef9f4"],
}
SOURCES.update({'AL': ['https://eddir.alsde.edu/siteinfo/'], 'AK': ['https://education.alaska.gov/EEDDirectory'], 'AZ': ['https://www.ade.az.gov/wizard/'], 'AR': ['https://adedata.arkansas.gov/spd/Home/DirectoryAll'], 'CO': ['https://www.cde.state.co.us/cdereval/downloadablemailinglabels'], 'CT': ['https://data.ct.gov/Education/Education-Directory/9k2y-kqxn'], 'DE': ['https://directory.doe.k12.de.us/'], 'DC': ['https://dcps.dc.gov/publication/printable-school-directory'], 'FL': ['https://eds.fldoe.org/EDS/MasterSchoolID/'], 'GA': ['https://app3.doe.k12.ga.us/ows-bin/owa/main_pack_school_addr.entry_form'], 'HI': ['https://hawaiipublicschools.org/contact/complex-area-directory/'], 'ID': ['https://www.sde.idaho.gov/school-and-educators/'], 'IA': ['https://educate.iowa.gov/directories'], 'KS': ['https://uapps.ksde.gov/directory_rpts/default.aspx'], 'KY': ['https://openhouse.education.ky.gov/Principals'], 'LA': ['https://doe.louisiana.gov/data-and-reports'], 'ME': ['https://neo.maine.gov/DOE/neo/Supersearch/'], 'MD': ['https://msde.maryland.gov/about-us/local-school-systems'], 'MA': ['https://profiles.doe.mass.edu/'], 'MI': ['https://cepi.state.mi.us/eem/publicdatasets.aspx'], 'MN': ['https://pub.education.mn.gov/MdeOrgView/contact/contactTypeList', 'https://pub.education.mn.gov/MdeOrgView/'], 'MS': ['https://mdek12.org/dd/'], 'MT': ['https://opi.mt.gov/Leadership/Management-Operations/Montana-Schools-Directory'], 'NE': ['https://educdirsrc.education.ne.gov/QuickMain.aspx'], 'NV': ['https://doe.nv.gov/school-and-district-information'], 'NH': ['https://my.doe.nh.gov/profiles/'], 'NM': ['https://web.ped.nm.gov/bureaus/constituent-services/school-directory/'], 'NC': ['https://apps.schools.nc.gov/public/f?p=125%3A1'], 'ND': ['https://www.nd.gov/dpi/districtsschools'], 'OH': ['https://oeds.ode.state.oh.us/dataextract'], 'OK': ['https://oklahoma.gov/education/resources/state-school-directory.html'], 'OR': ['https://www.oregon.gov/ode/about-us/Pages/School-Directory.aspx'], 'RI': ['https://ride.ri.gov/students-families/ri-public-schools/school-directory'], 'SC': ['https://ed.sc.gov/districts-schools/schools/school-directory/'], 'SD': ['https://doe.sd.gov/ofm/edudir.aspx'], 'TN': ['https://tnschooldirectory.tnedu.gov/'], 'UT': ['https://schools.utah.gov/schoolsdirectory'], 'VT': ['https://education.vermont.gov/documents/directory-principals-by-school'], 'WA': ['https://eds.ospi.k12.wa.us/directoryeds.aspx'], 'WV': ['https://wveis.k12.wv.us/school-directory/'], 'WI': ['https://apps6.dpi.wi.gov/SchDirPublic/home'], 'WY': ['https://portals.edu.wyoming.gov/wyedpro/pages/OnlineDirectory/OnlineDirectoryDirectorySearch.aspx'], 'VA': ['https://www.va-doeapp.com/directories/index.shtml'], 'PA': ['https://www.edna.pa.gov/Screens/Extracts/wfExtracts.aspx']})
FILE_RX = re.compile(r"\.(xlsx?|csv|txt|zip)(\?|$)|download|extract|report\?", re.I)


def robots_ok(client, url):
    p = urllib.parse.urlparse(url)
    rp = urllib.robotparser.RobotFileParser()
    try:
        r = client.get(f"{p.scheme}://{p.netloc}/robots.txt", timeout=20)
        rp.parse(r.text.splitlines() if r.status_code == 200 else [])
    except Exception:
        rp.parse([])
    return rp.can_fetch(UA, url)


def show_table(name, data, ctype):
    """Print headers and three rows of a csv/txt/xls/xlsx payload."""
    low = (ctype or "").lower()
    try:
        if data[:2] == b"PK":      # xlsx (or zip)
            import openpyxl
            wb = openpyxl.load_workbook(io.BytesIO(data), read_only=True)
            for ws in wb.worksheets:
                print(f"  sheet {ws.title!r} ~{ws.max_row} rows")
                for i, row in enumerate(ws.iter_rows(values_only=True)):
                    print("   ", json.dumps([c for c in row][:40], default=str)[:1500])
                    if i >= 5: break
            return
        if data[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":   # old .xls
            import xlrd
            wb = xlrd.open_workbook(file_contents=data)
            for sh in wb.sheets():
                print(f"  sheet {sh.name!r} {sh.nrows} rows")
                for i in range(min(6, sh.nrows)):
                    print("   ", json.dumps(sh.row_values(i)[:40], default=str)[:1500])
            return
        text = data.decode("utf-8-sig", errors="replace")
        if "<html" in text[:2000].lower():
            raise ValueError("html")
        lines = text.splitlines()
        delim = "\t" if lines and lines[0].count("\t") > lines[0].count(",") else ","
        print(f"  text file, {len(lines)} lines, delimiter {delim!r}")
        for row in list(csv.reader(lines[:6], delimiter=delim)):
            print("   ", json.dumps(row[:60])[:2000])
    except ValueError:
        raise


def show_html(url, text):
    from bs4 import BeautifulSoup
    soup = BeautifulSoup(text, "html.parser")
    print("  title:", (soup.title.string or "").strip()[:120] if soup.title else "")
    links = []
    for a in soup.find_all("a", href=True):
        href = urllib.parse.urljoin(url, a["href"])
        t = " ".join(a.get_text(" ").split())[:90]
        if FILE_RX.search(href) or re.search(r"director|principal|superintend|admin|download|extract", t, re.I):
            links.append((t, href))
    for t, h in links[:70]:
        print(f"  link: {t!r} -> {h}")
    for f in soup.find_all("form")[:3]:
        print(f"  form action={f.get('action')!r} method={f.get('method')!r}")
        for el in f.find_all(["input", "select", "textarea", "button"])[:80]:
            if el.name == "input" and el.get("type") == "hidden" and len(el.get("value", "")) > 60:
                print(f"    input hidden {el.get('name')} (long)")
                continue
            opts = [o.get_text(strip=True)[:30] for o in el.find_all("option")][:8] if el.name == "select" else ""
            lab = el.get("id") or ""
            print(f"    {el.name} type={el.get('type')} name={el.get('name')} id={lab} value={str(el.get('value',''))[:40]!r} {opts or ''}")


async def render_forms(urls):
    """Pages that build their forms with JavaScript: list what a person sees and can click."""
    from playwright.async_api import async_playwright
    async with async_playwright() as pw:
        br = await pw.chromium.launch()
        for url in urls:
            page = await br.new_page(user_agent=UA)
            try:
                await page.goto(url, timeout=60000, wait_until="networkidle")
            except Exception as e:
                print(f"\n===== rendered {url}: {e}"); continue
            items = await page.evaluate("""() => [...document.querySelectorAll('input,select,button,a[role=button],label,[role=tab],[role=checkbox]')]
              .filter(e => e.offsetParent !== null).slice(0, 150)
              .map(e => [e.tagName, e.type||'', e.name||'', e.id||'', (e.innerText||e.value||e.getAttribute('aria-label')||'').trim().slice(0,60)])""")
            print(f"\n===== rendered {url} ({len(items)} controls)")
            for it in items:
                print("   ", " | ".join(map(str, it)))
            await page.close()
        await br.close()


def main():
    want = sys.argv[1].split(",") if len(sys.argv) > 1 else list(SOURCES)
    with httpx.Client(headers={"User-Agent": UA}, follow_redirects=True, timeout=120) as c:
        for st in want:
            for url in SOURCES[st]:
                print(f"\n===== {st} {url}")
                if not robots_ok(c, url):
                    print("  robots.txt DISALLOWS this address: needs a manual download")
                    continue
                try:
                    r = c.get(url)
                except Exception as e:
                    print("  error:", type(e).__name__, e); continue
                ct = r.headers.get("content-type", "")
                print(f"  status {r.status_code} type {ct} bytes {len(r.content)} final {r.url}")
                cd = r.headers.get("content-disposition", "")
                if cd: print("  disposition:", cd)
                if r.status_code >= 400:
                    continue
                if "html" in ct and r.content[:2] != b"PK":
                    show_html(str(r.url), r.text)
                else:
                    name = f"{st}-{len(list(OUT.glob(st + '-*')))}"
                    (OUT / name).write_bytes(r.content)
                    try:
                        show_table(name, r.content, ct)
                    except Exception as e:
                        print("  could not read as a table:", e)


FORMS = {"TX": SOURCES["TX"][:1], "OH": SOURCES["OH"], "PA": SOURCES["PA"], "MO": SOURCES["MO"][1:]}

if __name__ == "__main__":
    main()
    want = sys.argv[1].split(",") if len(sys.argv) > 1 else list(SOURCES)
    asyncio.run(render_forms([u for st in want for u in FORMS.get(st, [])]))
