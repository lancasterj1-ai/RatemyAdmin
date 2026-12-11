"""Debug the Rhode Island directory: what the page returns from GitHub's network."""
import re, httpx, sys
sys.path.insert(0, "states")
from adapters import UA
r = httpx.get("https://datacenter.ride.ri.gov/Directory", headers={"User-Agent": UA}, follow_redirects=True, timeout=60)
print("status", r.status_code, "len", len(r.text), "final", r.url)
hrefs = re.findall(r'href="([^"]+)"', r.text)
print("hrefs", len(hrefs)); print([h for h in hrefs if "Detail" in h or "orgid" in h.lower()][:10])
print(r.text[:1500])
d = httpx.get("https://datacenter.ride.ri.gov/Directory/SchoolDetail?orgid=3524", headers={"User-Agent": UA}, follow_redirects=True, timeout=60)
print("detail", d.status_code, len(d.text))
import bs4
t = [l.strip() for l in bs4.BeautifulSoup(d.text, "html.parser").get_text("\n").splitlines() if l.strip()]
print(t[:120])
