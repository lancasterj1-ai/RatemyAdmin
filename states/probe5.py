"""Probe NYSED's public SEDREF reports portal."""
import re, httpx
from bs4 import BeautifulSoup
UA = "RateMyAdminBot/0.1 (+https://github.com/lancasterj1-ai/RatemyAdmin)"
with httpx.Client(headers={"User-Agent": UA}, follow_redirects=True, timeout=120) as c:
    for url in ["https://eservices.nysed.gov/sedreports/list?id=1"]:
        r = c.get(url); print("=====", url, r.status_code, r.headers.get("content-type"), len(r.content))
        soup = BeautifulSoup(r.text, "html.parser")
        for a in soup.find_all("a", href=True):
            t = " ".join(a.get_text(" ").split())
            print("  link:", t[:140], "->", a["href"][:400])
        print(" text:", " ".join(soup.get_text(" ").split())[:1500])
    sup = "https://eservices.nysed.gov/sedreports/view?format=HTML&reportId=i673A0B99690E44DE9169E3F112697285&rpt=%2Fcontent%2Ffolder%5B%40name%3D%27NYSED+Reports%27%5D%2Ffolder%5B%40name%3D%27SEDREF%27%5D%2Ffolder%5B%40name%3D%27SEDREF+Reports+for+Public+Website%27%5D%2Freport%5B%40name%3D%27School+Districts%3A+Active+School+District+Superintendent+Contact+Info+and+Institution+URL%27%5D"
    for fmt in ["HTML", "CSV", "spreadsheetML", "XLWA"]:
        r = c.get(sup.replace("format=HTML", "format=" + fmt))
        print("=====", fmt, r.status_code, r.headers.get("content-type"), r.headers.get("content-disposition"), len(r.content))
        print("  head:", r.content[:600])
