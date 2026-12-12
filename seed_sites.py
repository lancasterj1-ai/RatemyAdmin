"""Fill in missing district websites from a state's own list of district links, so the crawler can visit them.

Federal data has no websites for some states (Idaho has none at all). This reads a state page that links each
district to its site, matches the names to our districts, and fills only empty website fields.
"""
import re, sqlite3, sys, difflib, httpx
from bs4 import BeautifulSoup

SOURCES = {"ID": "https://www.sde.idaho.gov/school-districts/"}
UA = "RateMyAdmin directory builder (contact: claudelanks@gmail.com)"
DROP = r"\b(school|schools|district|districts|joint|independent|public|county|no|number|inc|sd|isd|the)\b"

def core(name):
    n = re.sub(r"[^a-z0-9 ]", " ", name.lower())
    n = re.sub(r"#?\d+", " ", n)
    return " ".join(re.sub(DROP, " ", n).split())

def main(state, db="rma.sqlite"):
    html = httpx.get(SOURCES[state], headers={"User-Agent": UA}, follow_redirects=True, timeout=60).text
    links = {}
    for a in BeautifulSoup(html, "html.parser").select("a[href]"):
        text, href = " ".join(a.get_text().split()), a["href"]
        if href.startswith("http") and "sde.idaho.gov" not in href and re.search(r"district|school|academy|charter", text, re.I):
            links[core(text)] = href
    con = sqlite3.connect(db)
    rows = con.execute("select id, name from orgs where state=? and kind='district' and (website is null or website='')", (state,)).fetchall()
    keys, filled = list(links), 0
    for oid, name in rows:
        k = core(name)
        hit = k in links and k or (difflib.get_close_matches(k, keys, n=1, cutoff=0.86) or [None])[0]
        if hit:
            con.execute("update orgs set website=?, status='new' where id=?", (links[hit], oid))
            filled += 1
    con.commit()
    print(f"{state}: {len(links)} district links on the state page; filled websites for {filled} of {len(rows)} districts")

if __name__ == "__main__":
    for st in (sys.argv[1] if len(sys.argv) > 1 else ",".join(SOURCES)).split(","):
        main(st)
