"""Third probe: look inside pages (tables, export links, page text), retrying with a real browser where needed."""
import asyncio, re, sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent)); sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import httpx
from bs4 import BeautifulSoup
import adapters  # noqa: F401
from auto import aspnet_export, smart_table

UA = "RateMyAdminBot/0.1 (+https://github.com/lancasterj1-ai/RatemyAdmin)"
PAGES = {
    "AR": "https://adedata.arkansas.gov/spd/Home/DirectoryAll",
    "NE": "https://educdirsrc.education.ne.gov/QuickMain.aspx",
    "ME": "https://neo.maine.gov/DOE/neo/Supersearch/Supersearch/Superintendent",
    "NM": "https://webed.ped.state.nm.us/sites/schooldirectory/SitePages/Home.aspx",
    "RI": "http://www2.ride.ri.gov/Applications/MasterDirectory/Organization_Default.aspx",
    "TN": "https://tnschooldirectory.tnedu.gov/Results/?customertypecode=100000002&srchstring=&statecode=Active",
    "UT": "https://schools.utah.gov/schoolsdirectory.php",
    "DE": "https://directory.doe.k12.de.us/",
    "KY": "https://openhouse.education.ky.gov/Principals",
    "HI": "https://hawaiipublicschools.org/contact/complex-area-directory/",
    "WI": "https://apps6.dpi.wi.gov/SchDirPublic/home",
    "WY": "https://portals.edu.wyoming.gov/wyedpro/pages/FindAdmin/FindAdminList.aspx",
    "NC": "https://apps.schools.nc.gov/public/f?p=125%3A1",
    "MA": "https://profiles.doe.mass.edu/search/search.aspx?leftNavId=11238",
    "ID": "https://www.sde.idaho.gov/school-and-educators/",
    "AL": "https://eddir.alsde.edu/",
    "LA": "https://doe.louisiana.gov/school-system-leaders",
    "SC": "https://ed.sc.gov/districts-schools/school-districts/district-superintendents/",
    "MS": "https://www.mdek12.org/OPR/Reporting/Superintendents",
    "GA": "https://www.gadoe.org/External-Affairs-and-Policy/communications/Pages/School-District-Superintendents.aspx",
}


def describe(st, url, html):
    soup = BeautifulSoup(html, "html.parser")
    tables = soup.find_all("table")
    print(f"  title: {(soup.title.string or '').strip()[:100] if soup.title else ''} | tables: {len(tables)} | bytes {len(html)}")
    for t in sorted(tables, key=lambda t: -len(t.find_all('tr')))[:2]:
        trs = t.find_all("tr")
        print(f"  table with {len(trs)} rows, id={t.get('id')} class={t.get('class')}")
        for tr in trs[:4]:
            print("    ", [" ".join(c.get_text(" ").split())[:40] for c in tr.find_all(["th", "td"])][:14])
    for a in soup.find_all("a", href=True):
        t = " ".join(a.get_text(" ").split())
        if re.search(r"xls|csv|export|download|superintend|principal|director|all\b", a["href"] + " " + t, re.I):
            print(f"  link: {t[:60]!r} -> {a['href'][:200]}")
    txt = " ".join(soup.get_text(" ").split())
    i = max(0, txt.lower().find("superintendent") - 200)
    print("  text:", txt[i:i + 700])


async def browser(urls):
    from playwright.async_api import async_playwright
    async with async_playwright() as pw:
        br = await pw.chromium.launch()
        ctx = await br.new_context(ignore_https_errors=False, user_agent="Mozilla/5.0 Chrome/130 RateMyAdminBot/0.1")
        for st, url in urls:
            page = await ctx.new_page()
            try:
                await page.goto(url, timeout=60000, wait_until="networkidle")
                print(f"\n===== {st} (browser) {page.url}")
                describe(st, url, await page.content())
            except Exception as e:
                print(f"\n===== {st} (browser) error {str(e)[:200]}")
            await page.close()
        await br.close()


def main():
    retry = []
    with httpx.Client(headers={"User-Agent": UA}, follow_redirects=True, timeout=120) as c:
        for st, url in PAGES.items():
            print(f"\n===== {st} {url}")
            try:
                r = c.get(url)
                print("  status", r.status_code, r.headers.get("content-type"))
                if r.status_code < 400:
                    describe(st, url, r.text)
                if r.status_code >= 400 or len(r.text) < 4000 or st in ("WI", "TN", "NC", "KY", "AL"):
                    retry.append((st, url))
            except Exception as e:
                print("  error", type(e).__name__, str(e)[:200])
                retry.append((st, url))
    for st, url, kw in [("KS", "https://uapps.ksde.gov/directory_rpts/default.aspx", dict(choose={"ddDistricts": "ALL DISTRICTS"}, button="Run Report", extra={"ctl00$MainContent$rblFormat": "Excel", "ctl00$MainContent$RadioGroup1": "RadioUSD1"})),
                        ("MT", "https://apps.opi.mt.gov/OPIReportingCenter/frmCentralDirectory.aspx?ProcName=procCentralDirectorySystemStaffBySystem&ScreenTitle=District%20Superintendents&SelectRole=1&Role=SU", dict(choose={"Role": "SUPT"}, button="search|submit|go|view|run"))]:
        print(f"\n===== {st} form {url}")
        try:
            r = aspnet_export(url, **kw)
            print("  status", r.status_code, r.headers.get("content-type"), r.headers.get("content-disposition"), len(r.content))
            if "html" in (r.headers.get("content-type") or ""):
                describe(st, url, r.text)
            else:
                rows = smart_table(r.content)
                print("  columns:", list(rows[0])[:40] if rows else None)
                for x in rows[:2]:
                    print("   ", x)
        except Exception as e:
            print("  error", type(e).__name__, str(e)[:300])
    asyncio.run(browser(retry))


main()
