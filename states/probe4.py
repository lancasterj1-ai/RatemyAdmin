"""Fourth probe: click through directory sites in a real browser, recording downloads, JSON/XHR responses and tables."""
import asyncio, io, json, re

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 Chrome/130 Safari/537.36 RateMyAdminBot/0.1"
STEPS = {
    "NE": ("https://educdirsrc.education.ne.gov/QuickMain.aspx", [("row", "List of ALL Schools"), ("row", "List of ALL Districts/Systems")]),
    "NC": ("https://apps.schools.nc.gov/public/f?p=125%3A1", [("text", "NC School Superintendents and Addresses")]),
    "NC2": ("https://apps.schools.nc.gov/public/f?p=125%3A1", [("text", "All Active Schools")]),
    "MA": ("https://profiles.doe.mass.edu/search/search.aspx?leftNavId=11238", [("text", "Public Schools")]),
    "UT": ("https://schools.utah.gov/schoolsdirectory.php", []),
    "ME": ("https://neo.maine.gov/DOE/neo/Supersearch/Supersearch/Superintendent", [("fill", "input[type=text]", ""), ("press", "input[type=text]", "Enter")]),
    "MT": ("https://apps.opi.mt.gov/OPIReportingCenter/frmCentralDirectory.aspx?ProcName=procCentralDirectorySystemStaffBySystem&ScreenTitle=District%20Superintendents&SelectRole=1&Role=SU", [("select", "select", "SUPT"), ("button", r"search|submit|go|view|run|display")]),
    "NM": ("https://webed.ped.state.nm.us/sites/schooldirectory/Lists/Superintendents/AllItems.aspx", []),
    "OH": ("https://oeds.education.ohio.gov/dataextract", [("text", "PUBLIC EXTRACT DATA")]),
}


async def show_tables(page):
    info = await page.evaluate("""() => [...document.querySelectorAll('table')].map(t => [t.rows.length, t.id,
        [...t.rows].slice(0, 3).map(r => [...r.cells].slice(0, 12).map(c => c.innerText.trim().slice(0, 40)))]).sort((a, b) => b[0] - a[0]).slice(0, 2)""")
    for n, tid, rows in info:
        print(f"  table {tid!r} rows={n}")
        for r in rows:
            print("    ", r)


async def run(pw, st, url, steps):
    br = await pw.chromium.launch()
    ctx = await br.new_context(user_agent=UA, accept_downloads=True)
    page = await ctx.new_page()
    seen = []

    async def on_resp(r):
        ct = r.headers.get("content-type", "")
        if r.request.resource_type in ("xhr", "fetch") or "json" in ct or "csv" in ct or "excel" in ct or "spreadsheet" in ct:
            seen.append((r.status, ct[:40], r.url[:220], r.request.method, (r.request.post_data or "")[:300]))
    page.on("response", on_resp)
    print(f"\n===== {st} {url}")
    try:
        await page.goto(url, timeout=90000, wait_until="networkidle")
        for step in steps:
            kind = step[0]
            try:
                async with page.expect_download(timeout=20000) as dl:
                    if kind == "text":
                        await page.get_by_text(step[1], exact=False).first.click()
                    elif kind == "row":
                        row = page.locator("tr", has_text=step[1]).last
                        await row.locator("a, input[type=image], input[type=submit], button").first.click()
                    elif kind == "fill":
                        await page.locator(step[1]).first.fill(step[2])
                        raise TimeoutError
                    elif kind == "press":
                        await page.locator(step[1]).first.press(step[2])
                    elif kind == "select":
                        sel = page.locator(step[1]).first
                        opts = await sel.evaluate("s => [...s.options].map(o => o.text)")
                        want = next((o for o in opts if re.search(step[2], o, re.I)), None)
                        if want:
                            await sel.select_option(label=want)
                        raise TimeoutError
                    elif kind == "button":
                        btns = page.locator("input[type=submit], input[type=button], button")
                        for i in range(await btns.count()):
                            b = btns.nth(i)
                            lab = (await b.get_attribute("value") or "") + " " + (await b.inner_text() or "")
                            if re.search(step[1], lab, re.I):
                                await b.click(); break
                d = await dl.value
                path = await d.path()
                data = open(path, "rb").read()
                print(f"  DOWNLOAD {d.suggested_filename} {len(data)} bytes after {step}")
                print("   head:", data[:600])
            except Exception as e:
                if "Timeout" not in type(e).__name__ and "Timeout" not in str(e)[:40]:
                    print("  step error", step, str(e)[:160])
            await page.wait_for_load_state("networkidle")
            print(f"  after {step}: {page.url[:160]}")
            await show_tables(page)
            links = await page.evaluate("""() => [...document.querySelectorAll('a,button,input[type=submit]')].map(a => (a.innerText||a.value||'').trim() + ' -> ' + (a.href||a.name||'')).filter(t => /csv|excel|xls|download|export|actions/i.test(t)).slice(0, 12)""")
            for l in links:
                print("  link:", l[:200])
    except Exception as e:
        print("  error", str(e)[:300])
    for s in seen[:25]:
        print("  net:", s)
    await br.close()


async def main():
    from playwright.async_api import async_playwright
    async with async_playwright() as pw:
        for st, (url, steps) in STEPS.items():
            await run(pw, st, url, steps)


asyncio.run(main())
