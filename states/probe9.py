"""Second pass for Kansas and Wyoming principals.
  Kansas: the Active Building Report (Excel) and the USD Principals report (PDF), posted like the working superintendent entry.
  Wyoming: the online directory filtered to Principal, in a real browser (plain posts get a server error).
"""
import io, json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from adapters import table  # noqa: E402
from auto import aspnet_export  # noqa: E402

KS = "https://uapps.ksde.gov/directory_rpts/default.aspx"
for val, fmt in (("RadioUSD13", "Excel"), ("RadioUSD3", "PDF")):
    try:
        r = aspnet_export(KS, choose={"ddDistricts": "ALL DISTRICTS"}, button="Run Report",
                          extra={"ctl00$MainContent$rblFormat": fmt, "ctl00$MainContent$RadioGroup1": val})
        print(f"\n== KS {val} {fmt}: {r.headers.get('content-type')} {r.headers.get('content-disposition')} {len(r.content)} bytes")
        if fmt == "Excel":
            rows = table(r.content, find="Organization #")
            print("  rows:", len(rows), "columns:", list(rows[0]) if rows else None)
            for x in [y for y in rows if any(re.search(r'princip|admin', str(v), re.I) for v in y.values())][:4] or rows[:4]:
                print("   ", json.dumps(x, default=str)[:900])
        else:
            Path("probe").mkdir(exist_ok=True); Path("probe/ks_principals.pdf").write_bytes(r.content)
            import subprocess
            txt = subprocess.run(["pdftotext", "-layout", "probe/ks_principals.pdf", "-"], capture_output=True, text=True).stdout
            print("  pdf text lines:", len(txt.splitlines()))
            print("\n".join(txt.splitlines()[:40]))
    except Exception as e:
        print(f"\n== KS {val}: {type(e).__name__} {e}")

from playwright.sync_api import sync_playwright
WY = "https://portals.edu.wyoming.gov/wyedpro/pages/OnlineDirectory/OnlineDirectoryDirectorySearch.aspx"
base = "ctl00_ctl00_ctl00_ContentPlaceHolder1_CphBody_CphODBody_"
with sync_playwright() as pw:
    br = pw.chromium.launch()
    page = br.new_page()
    for role in ():   # Wyoming times out from GitHub too; skip for now
        try:
            page.goto(WY, timeout=120000, wait_until="networkidle")
            page.select_option(f"#{base}drpRole", label=role)
            page.select_option(f"#{base}drpPageSize", label="All")
            page.click(f"#{base}ImgSearch")
            page.wait_for_load_state("networkidle", timeout=120000)
            rows = page.evaluate("""() => [...document.querySelectorAll('table tr')].map(tr => [...tr.children].map(td => td.innerText.trim())).filter(r => r.length >= 3)""")
            print(f"\n== WY {role}: {len(rows)} rows")
            for r in rows[:6]:
                print("   ", r[:10])
        except Exception as e:
            print(f"\n== WY {role}: {type(e).__name__} {str(e)[:300]}")
    br.close()
