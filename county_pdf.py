"""Load a NJ county "Public School Directory" PDF (Hunterdon-style layout) into rma.sqlite.

  python county_pdf.py directory.pdf --county 19 --url https://co.hunterdon.nj.us/DocumentCenter/View/16215/...

Layout it expects (pdftotext -layout):
      DISTRICT NAME (PreK-8) - 0020          <- district header with the state district code
  Members of the Board of Education ...      <- skipped
  Business Administrator/Board Secretary     <- a title line, then a name line
  Michael McGarry        (908) ...
  Kevin McPeek, Administrative Principal     <- "Name, Title" lines
  Thomas B. Conley School (Pre-K-5)  (908)   <- a school header: people below belong to it
Only administrator roles (roles.classify) are kept; nurses, counselors and board members are not.
"""
import argparse, re, sqlite3, subprocess, sys, time
from roles import classify, clean_name, clean_title, looks_like_name

PHONE = re.compile(r"\s{2,}(Fax\s*)?\(?\d{3}\)?[\s.\-]\d{3}[\s.\-]\d{4}.*$")
HEADER = re.compile(r"^\s*([A-Z][A-Z0-9 .,'&/\-]+?)(?:\s*\([^)]*\))?\s*-\s*(\d{4})\s*$")
NAME = r"(?:Dr\.|Mr\.|Mrs\.|Ms\.)?\s*[A-Z][A-Za-z'’.\-]+(?:\s+[A-Z][A-Za-z'’.\-]*){1,3}(?:,\s*(?:Jr|Sr|II|III|Ed\.?D|Ph\.?D)\.?)?"
PERSON = re.compile(rf"^({NAME}),\s+(.{{3,}})$")
BOARD_END = re.compile(r"^(Business Administrator|Administrative|Superintendent|Chief School|School Business)", re.I)


def norm(s):
    return re.sub(r"[^a-z0-9]", "", s.lower())


def parse(text):
    """Yield (district_code, school_or_None, name, title)."""
    dist, school, in_board, pending_title = None, None, False, None
    lines = text.splitlines()
    lines = [l.replace("\f", "") for l in lines]
    for i, raw in enumerate(lines):
        if not raw.strip():
            pending_title = None
            continue
        m = HEADER.match(raw)
        if m:
            dist, school, in_board, pending_title = m.group(2), None, False, None
            continue
        if dist is None:
            continue
        line = PHONE.sub("", raw).strip()
        if line.startswith("Members of the Board"):
            in_board = True
            continue
        if in_board:
            if BOARD_END.match(line):
                in_board = False
            else:
                continue
        if not line or re.fullmatch(r"\d+", line):
            continue
        # a school header: has grade span in parentheses and a phone number on the raw line
        nxt_raw = lines[i + 1].strip() if i + 1 < len(lines) else ""
        if re.search(r"\((pre|k|p|\d)[^)]*\)", line, re.I) and "," not in line and (PHONE.search(raw) or re.match(r"\d+ ", nxt_raw)):
            school = re.sub(r"\s*\([^)]*\)\s*$", "", line).strip()
            continue
        if line in ("Child Study Team", "Special Education Programs", "Administrative/Supervisory"):
            if line != "Administrative/Supervisory":
                school = None if line == "Child Study Team" else school
            continue
        pm = PERSON.match(line)
        if pm:
            name, title = pm.group(1), pm.group(2)
            if not looks_like_name(clean_name(name)):
                continue
            nxt = PHONE.sub("", lines[i + 1]).strip() if i + 1 < len(lines) else ""
            # title wrapped onto the next line ("Assistant Principal/" + "Supervisor of Technology")
            if nxt and (title.endswith(("/", " of", " and", "&")) or (nxt[:1].islower())) and not PERSON.match(nxt):
                title = f"{title} {nxt}"
            yield dist, school, clean_name(name), clean_title(title)
            pending_title = None
            continue
        if classify(line) and not re.search(r",", line):
            pending_title = line           # "Business Administrator/Board Secretary" then a name line
            continue
        if pending_title and re.fullmatch(NAME, line):
            yield dist, school, clean_name(line), clean_title(pending_title)
            pending_title = None


def load(con, pdf, county, url):
    text = subprocess.run(["pdftotext", "-layout", pdf, "-"], capture_output=True, text=True, check=True).stdout
    rows = list(parse(text))
    import csv, glob
    ccd = {}
    for f in glob.glob(sys.argv[0].rsplit("/", 1)[0] + "/ccd_lea*.csv") + ARGS.lea:
        for r in csv.DictReader(open(f, encoding="latin-1")):
            if r.get("ST") == "NJ":
                ccd[r["ST_LEAID"].removeprefix("NJ-")] = r["LEAID"]
    now, added, roles_ct, unmatched = time.time(), 0, {}, set()
    con.execute("delete from admins where source='county' and source_url=?", (url,))
    for code, school, name, title in rows:
        role = classify(title)
        if not role:
            continue
        lid = ccd.get(f"{county}{code}")
        if not lid:
            unmatched.add(code); continue
        org = f"L{lid}"
        if school:
            k = norm(school)
            for oid, n in con.execute("select id, name from orgs where kind='school' and district_id=?", (lid,)):
                nn = norm(n)
                if nn == k or nn.startswith(k) or k.startswith(nn) or (len(k) > 8 and k[:12] == nn[:12]):
                    org = oid; break
        con.execute("""insert or replace into admins(org_id,name,title,role,email_domain,source_url,found_at,source)
                       values(?,?,?,?,?,?,?,?)""", (org, name, title, role, "", url, now, "county"))
        added += 1
        roles_ct[role] = roles_ct.get(role, 0) + 1
    con.commit()
    print(f"{pdf}: {added} administrators", roles_ct, "unmatched district codes:", sorted(unmatched) or "none")


if __name__ == "__main__":
    p = argparse.ArgumentParser()
    p.add_argument("pdf"); p.add_argument("--county", required=True, help="2-digit NJ county code, e.g. 19 for Hunterdon")
    p.add_argument("--url", required=True, help="where the PDF was published, shown as the source")
    p.add_argument("--lea", nargs="*", default=[], help="NCES CCD LEA directory CSV(s), to map state district codes")
    p.add_argument("--db", default="rma.sqlite")
    p.add_argument("--dry", action="store_true", help="print what was found instead of saving")
    ARGS = p.parse_args()
    if ARGS.dry:
        text = subprocess.run(["pdftotext", "-layout", ARGS.pdf, "-"], capture_output=True, text=True, check=True).stdout
        for r in parse(text):
            print(*r, classify(r[3]) or "-", sep=" | ")
    else:
        from rma import db
        load(db(), ARGS.pdf, ARGS.county, ARGS.url)
