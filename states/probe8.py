"""Probe for states with few principals: every Kansas directory report, and Wyoming's people search by role.
  python states/probe8.py
"""
import io, json, re, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).parent))
from adapters import aspnet_post, table  # noqa: E402
from bs4 import BeautifulSoup

KS = "https://uapps.ksde.gov/directory_rpts/default.aspx"
page = aspnet_post(KS, {}, {})[1]
labels = {}
for r in page.select("input[name='ctl00$MainContent$RadioGroup1']"):
    lab = page.find("label", attrs={"for": r.get("id")})
    labels[r["value"]] = " ".join((lab.get_text() if lab else r.find_parent().get_text() if r.find_parent() else "").split())[:100]
print("KS report types:", json.dumps(labels, indent=0))
for val, lab in labels.items():
    if not re.search(r"princip|build|school|admin|personnel|staff", lab, re.I):
        continue
    try:
        resp, _ = aspnet_post(KS, {"ctl00$MainContent$ddDistricts": "***ALL DISTRICTS***", "ctl00$MainContent$rblFormat": "Excel",
                                   "ctl00$MainContent$RadioGroup1": val}, {"ctl00$MainContent$btnPrintSection1": "Run Report"})
        print(f"\n== KS {val} {lab}: {resp.headers.get('content-type')} {len(resp.content)} bytes")
        rows = table(resp.content)
        print("  rows:", len(rows), "columns:", list(rows[0])[:25] if rows else None)
        for x in rows[:3]:
            print("   ", json.dumps(x, default=str)[:600])
    except Exception as e:
        print(f"\n== KS {val} {lab}: {e}")

WY = "https://portals.edu.wyoming.gov/wyedpro/pages/OnlineDirectory/OnlineDirectoryDirectorySearch.aspx"
base = "ctl00$ctl00$ctl00$ContentPlaceHolder1$CphBody$CphODBody$"
soup0 = aspnet_post(WY, {}, {})[1]
roles = [o.get_text(strip=True) for o in soup0.select(f"select[name='{base}drpRole'] option")]
print("\nWY roles:", roles)
for want in [r for r in roles if re.search(r"principal|superintend|special ed|director", r, re.I)][:6]:
    val = next(o.get("value") for o in soup0.select(f"select[name='{base}drpRole'] option") if o.get_text(strip=True) == want)
    try:
        resp, _ = aspnet_post(WY, {base + "drpRole": val, base + "drpPageSize": "All"}, {base + "btnEnter": "Enter"})
        s = BeautifulSoup(resp.text, "html.parser")
        trs = [[c.get_text(" ", strip=True) for c in tr.find_all(["td", "th"])] for tr in s.select("table tr")]
        trs = [t for t in trs if len(t) >= 3]
        print(f"\n== WY role {want!r}: {len(trs)} table rows")
        for t in trs[:5]:
            print("   ", t[:10])
    except Exception as e:
        print(f"\n== WY role {want!r}: {e}")
