"""Check domain availability through the registries' public RDAP service (404 = not registered)."""
import httpx, time
NAMES = ["ratemyadmin", "ratemyadmins", "ratemyprincipal", "ratemyprincipals", "rateyourprincipal", "ratetheprincipal",
         "principalratings", "principalreviews", "schoolleaderreviews", "rateschoolleaders", "schoolleaderratings",
         "rateyouradmin", "adminratings", "ratemysuper", "ratemysuperintendent", "gradetheprincipal", "gradeyourprincipal",
         "gradeyouradmin", "gradetheadmin", "principalscorecard", "schooladminreviews", "adminreport", "theadminreport",
         "leadershipgrade", "schoolleadergrade", "reviewmyprincipal", "principalcheck", "frontofficereviews", "officeratings",
         "admingrade", "gradebookadmin", "hallpassreviews", "ratemyschooladmin", "rateschooladmins", "knowyouradmin"]
RDAP = {"com": "https://rdap.verisign.com/com/v1/domain/", "net": "https://rdap.verisign.com/net/v1/domain/",
        "org": "https://rdap.publicinterestregistry.org/rdap/domain/"}
with httpx.Client(timeout=20, headers={"User-Agent": "RateMyAdminBot/0.1"}) as c:
    for n in NAMES:
        res = []
        for tld, base in RDAP.items():
            try:
                code = c.get(base + f"{n}.{tld}").status_code
                res.append(f"{tld}:{'FREE' if code == 404 else 'taken' if code == 200 else code}")
            except Exception as e:
                res.append(f"{tld}:err")
            time.sleep(0.3)
        print("DOMAIN", n.ljust(24), " ".join(res), flush=True)
