"""Search the USPTO trademark database (tmsearch.uspto.gov) for marks close to our candidate names."""
import json, re
from playwright.sync_api import sync_playwright
TERMS = ["rate my school admin", "ratemyschooladmin", "rate my admin", "ratemyadmin", "rate my principal",
         "ratemyprincipal", "rate my superintendent", "rate my school", "rate my teacher", "ratemyteachers",
         "school admin", "rate my", "grade your principal", "school leader reviews"]
with sync_playwright() as p:
    b = p.chromium.launch()
    pg = b.new_page()
    for t in TERMS:
        hits = []
        def grab(r):
            if r.request.method == "POST": print("  POST", r.url, r.status, flush=True)
            if "tmsearch" in r.url and r.request.method == "POST":
                try: hits.append(r.json())
                except Exception: pass
        pg.on("response", grab)
        try:
            pg.goto("https://tmsearch.uspto.gov/search/search-information", wait_until="networkidle", timeout=60000)
            box = pg.locator("input[type=search], input[type=text]").first
            box.fill(t); box.press("Enter")
            pg.wait_for_timeout(9000)
        except Exception as e:
            print("ERR", t, e)
        pg.remove_listener("response", grab)
        print("\n=== TERM:", t, "| api responses:", len(hits), flush=True)
        shown = 0
        for h in hits:
            for x in (h.get("hits", {}).get("hits", []) if isinstance(h, dict) else []):
                s = x.get("source", x.get("_source", {}))
                print("MARK", s.get("wordmark"), "| status:", s.get("alive"), s.get("statusDescription") or s.get("statusCode"),
                      "| owner:", (s.get("ownerName") or [""])[0] if isinstance(s.get("ownerName"), list) else s.get("ownerName"),
                      "| reg:", s.get("registrationId"), "| serial:", s.get("id"),
                      "| classes:", s.get("internationalClass"), "| goods:", str(s.get("goodsAndServices"))[:160])
                shown += 1
        if not shown:
            txt = pg.inner_text("body")
            print("PAGE TEXT:", re.sub(r"\s+", " ", txt)[:4000])
            if hits: print("RAW:", json.dumps(hits[0])[:1500])
    b.close()
