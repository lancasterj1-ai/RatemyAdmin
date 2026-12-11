"""Load the NJ Department of Education School Directory CSV downloads.

  python rma.py njdoe NJPubSchoolDistricts.csv [NJPubSchools.csv]

The district file gives each district's superintendent / chief school
administrator, business administrator and special-education leader, plus
official email domains. A school file (if given) adds principals.
These are the most reliable source, so they win over website-scraped data.
"""
import csv, io, re, time
from pathlib import Path

SOURCE = "https://homeroom6.doe.state.nj.us/directory/"
BAD_NAMES = re.compile(r"^(tbd|na|n/a|none|non ?op|not applicable|vacant|0+)\b", re.I)


def _rows(path):
    text = Path(path).read_text(encoding="utf-8-sig", errors="replace").splitlines()
    start = next(i for i, l in enumerate(text) if l.startswith("County Code"))
    for r in csv.DictReader(io.StringIO("\n".join(text[start:]))):
        yield {k.strip(): (v or "").strip().removeprefix("=").strip('"').strip() for k, v in r.items() if k}


def _name(first, last):
    n = " ".join(f"{first} {last}".split())
    # misaligned rows put phone numbers, emails or titles in the name fields
    if not n or BAD_NAMES.search(n) or len(n) < 4 or not re.fullmatch(r"[A-Za-z][A-Za-z .,'\-]*[A-Za-z.]", n):
        return ""
    n = re.sub(r"^(Dr|Mr|Mrs|Ms|Mx)\.?\s+", "", n)
    if n.isupper() or n.islower():
        n = n.title()
    return n


def _domain(email):
    return email.split("@")[-1].lower().strip(" .") if "@" in email else ""


def sec_role(title):
    t = title.lower()
    if "assistant superintendent" in t or "asst. supt" in t or t.startswith("director"):
        return "central_office"
    if t.startswith("supervisor"):
        return "supervisor"
    return None   # coordinators / chairpersons are usually not administrators


def load(con, district_file, school_file=None):
    now = time.time()
    by_name = {re.sub(r"[^a-z]", "", n.lower()): i for i, n in
               con.execute("select id, name from orgs where state='NJ' and kind='district'")}
    con.execute("delete from admins where source='state'")   # reload the state lists fresh each time
    added, unmatched, domains = 0, [], set()
    dmap = {}   # (county code, district code) -> (NCES LEA id, district org id, district name, city)

    def put(org, name, title, role, email):
        nonlocal added
        if not (org and name and role):
            return
        con.execute("""insert or replace into admins(org_id,name,title,role,email_domain,source_url,found_at,source)
                       values(?,?,?,?,?,?,?,?)""", (org, name, title, role, _domain(email), SOURCE, now, "state"))
        added += 1

    for r in _rows(district_file):
        nces = r.get("NCES ID", "")
        org = f"L{nces}" if nces and con.execute("select 1 from orgs where id=?", (f"L{nces}",)).fetchone() else \
            by_name.get(re.sub(r"[^a-z]", "", r.get("District Name", "").lower()))
        if not org:
            unmatched.append(r.get("District Name", "?"))
            continue
        dmap[(r.get("County Code"), r.get("District Code"))] = (org[1:], org, r.get("District Name", ""), r.get("City", ""))
        if r.get("Website"):
            con.execute("update orgs set website=coalesce(nullif(website,''),?) where id=?",
                        ("https://" + r["Website"].removeprefix("https://").removeprefix("http://"), org))
        put(org, _name(r.get("Supt. First Name", ""), r.get("Supt. Last Name", "")),
            r.get("Supt. Title 2") or "Superintendent", "superintendent", r.get("Supt. EMail", ""))
        put(org, _name(r.get("BA First Name", ""), r.get("BA Last Name", "")),
            r.get("BA Title2") or "Business Administrator", "central_office", r.get("BA Email", ""))
        put(org, _name(r.get("SEC First Name", ""), r.get("SEC Last Name", "")),
            r.get("SEC Title2", ""), sec_role(r.get("SEC Title2", "")), "")
        for k, v in r.items():
            if "mail" in k.lower() and _domain(v):
                domains.add(_domain(v))

    if school_file:
        made = 0
        for r in _rows(school_file):
            d = dmap.get((r.get("County Code"), r.get("District Code")))
            name = _name(r.get("Princ. First Name", ""), r.get("Princ. Last Name", ""))
            if not d or not name:
                continue
            leaid, dorg, dname, dcity = d
            code = re.sub(r"\D", "", r.get("NCES Code", ""))
            org = f"S{leaid}{code.zfill(5)}" if code else None
            if not (org and con.execute("select 1 from orgs where id=?", (org,)).fetchone()):
                # match by school name inside the district, else add the school
                key = re.sub(r"[^a-z0-9]", "", r.get("School Name", "").lower())
                org = next((i for i, n in con.execute("select id, name from orgs where kind='school' and district_id=?", (leaid,))
                            if re.sub(r"[^a-z0-9]", "", n.lower()) == key), None)
                if not org:
                    org = f"SNJ{r.get('County Code')}{r.get('District Code')}{r.get('School Code')}"
                    con.execute("insert or ignore into orgs(id,kind,name,district_id,district,city,state,website,status) values(?,?,?,?,?,?,?,?,?)",
                                (org, "school", r.get("School Name", ""), leaid, dname, r.get("City", "") or dcity, "NJ", "", "state"))
                    made += 1
            t = r.get("Princ. Title 2") or "Principal"
            low = t.lower()
            role = "assistant_principal" if ("assist" in low or "vice" in low) else "principal"
            put(org, name, t, role, r.get("Princ. Email", ""))
            if _domain(r.get("Princ. Email", "")):
                domains.add(_domain(r.get("Princ. Email", "")))
        if made:
            print(f"Added {made} schools that weren't in the NCES list (new or renamed).")
    con.commit()
    print(f"NJ DOE: loaded {added} administrators, {len(domains)} official email domains.")
    if unmatched:
        print(f"{len(unmatched)} not matched to an NCES school/district (closed or new):", ", ".join(unmatched[:8]), "…")
    return domains
