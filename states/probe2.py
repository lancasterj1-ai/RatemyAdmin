"""Second probe, with a real browser, for sources that need clicks: prints links, controls and any file it gets."""
import asyncio, json, re
from playwright.async_api import async_playwright

UA = "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/130 Safari/537.36 RateMyAdminBot/0.1"


async def links(page, rx=r"director|principal|superintend|admin|download|xls|csv|extract|report|export"):
    out = await page.evaluate("""(rx) => [...document.querySelectorAll('a[href]')]
        .map(a => [(a.innerText||'').trim().slice(0,80), a.href])
        .filter(([t,h]) => new RegExp(rx,'i').test(t+' '+h))""", rx)
    for t, h in out[:60]:
        print(f"  link: {t!r} -> {h}")


async def controls(page, scope="body"):
    items = await page.evaluate("""(scope) => [...document.querySelectorAll(scope+' input,'+scope+' select,'+scope+' button,'+scope+' label')]
        .filter(e => e.offsetParent !== null).slice(0, 200)
        .map(e => [e.tagName, e.type||'', e.name||'', e.id||'', (e.innerText||e.value||'').trim().slice(0,50)])""", scope)
    for it in items:
        print("   ", " | ".join(map(str, it)))


async def main():
    async with async_playwright() as pw:
        br = await pw.chromium.launch()
        ctx = await br.new_context(user_agent=UA, accept_downloads=True)
        page = await ctx.new_page()
        reqs = []
        page.on("request", lambda r: reqs.append((r.method, r.url, (r.post_data or "")[:1500])) if r.method == "POST" else None)

        for url in ["https://www.nysed.gov/content/directory-public-and-non-public-schools-and-administrators-new-york-state",
                    "https://www.p12.nysed.gov/irs/schoolDirectory/"]:
            print(f"\n===== NY {url}")
            try:
                r = await page.goto(url, timeout=60000, wait_until="domcontentloaded")
                print("  status", r.status if r else None, await page.title())
                await links(page)
            except Exception as e:
                print("  error", e)

        print("\n===== MN https://pub.education.mn.gov/MdeOrgView/")
        try:
            await page.goto("https://pub.education.mn.gov/MdeOrgView/", timeout=60000)
            await links(page, r".")
        except Exception as e:
            print("  error", e)

        print("\n===== VA superintendents")
        try:
            await page.goto("https://www.va-doeapp.com/Download.aspx?n=Superintendents", timeout=60000)
            print("  text:", (await page.inner_text("body"))[:800])
            await controls(page)
            await page.goto("https://www.va-doeapp.com/directories/index.shtml", timeout=60000)
            await links(page, r".")
        except Exception as e:
            print("  error", e)

        print("\n===== MO public applications")
        try:
            await page.goto("https://apps.dese.mo.gov/MCDS/Reports/SSRS_Print.aspx?ReportId=9cebc711-eb02-48bd-ae0e-47f11d8ef9f4", timeout=60000)
            btn = page.locator("#ContentPlaceHolder1_btnPublic")
            if await btn.count():
                await btn.click(); await page.wait_for_load_state("networkidle")
            print("  now at", page.url, await page.title())
            await controls(page)
            await links(page)
        except Exception as e:
            print("  error", e)

        print("\n===== OH dataextract")
        try:
            await page.goto("https://oeds.education.ohio.gov/dataextract", timeout=60000, wait_until="networkidle")
            await page.get_by_text("PUBLIC EXTRACT DATA").first.click()
            await page.wait_for_timeout(2000)
            await controls(page, "#publicExtract")
            html = await page.inner_html("#publicExtract") if await page.locator("#publicExtract").count() else ""
            print("  publicExtract html (first 4000):", re.sub(r"\s+", " ", html)[:4000])
            scripts = await page.evaluate("[...document.scripts].map(s=>s.src).filter(Boolean)")
            print("  scripts:", scripts)
            for s in scripts:
                if re.search(r"extract|oeds", s, re.I):
                    txt = await (await ctx.request.get(s)).text()
                    for m in re.finditer(r".{0,200}(GetRequest|jsonData|roleId|OrgType|ajax|url\s*:).{0,300}", txt):
                        print("  js:", re.sub(r"\s+", " ", m.group(0))[:500])
        except Exception as e:
            print("  error", e)
        print("\nPOSTs seen:", json.dumps(reqs[-10:], indent=0)[:3000])
        await br.close()


asyncio.run(main())
