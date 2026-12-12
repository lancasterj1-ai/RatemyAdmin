"""Fold one rma.sqlite into another, so a long crawl's results survive someone else committing first.
  python merge_db.py OURS.sqlite INTO.sqlite
Organisations and pages take whichever copy was crawled more recently; administrators are added when missing.
State-directory rows always come from INTO (the newer upstream load decides who is on the state's list)."""
import sqlite3, sys

ours, into = sys.argv[1], sys.argv[2]
c = sqlite3.connect(into)
c.execute("attach ? as o", (ours,))
before = c.execute("select count(*) from admins").fetchone()[0]
# organisations: new ones, and newer crawl status for known ones
c.execute("insert or ignore into orgs select * from o.orgs")
c.execute("""update orgs set website = coalesce((select x.website from o.orgs x where x.id = orgs.id), website),
               crawled_at = (select x.crawled_at from o.orgs x where x.id = orgs.id),
               status = (select x.status from o.orgs x where x.id = orgs.id)
             where id in (select x.id from o.orgs x join orgs y on y.id = x.id where coalesce(x.crawled_at, 0) > coalesce(y.crawled_at, 0))""")
# pages: newer fetch wins
c.execute("""insert or replace into pages select x.* from o.pages x left join pages y on y.url = x.url
             where y.url is null or coalesce(x.fetched_at, 0) > coalesce(y.fetched_at, 0)""")
# administrators found by crawling (not state lists) that upstream doesn't have yet
c.execute("""insert or ignore into admins (org_id, name, title, role, email_domain, source_url, found_at, source)
             select org_id, name, title, role, email_domain, source_url, found_at, coalesce(source, 'scrape')
             from o.admins where coalesce(source, 'scrape') != 'state'""")
c.commit()
after = c.execute("select count(*) from admins").fetchone()[0]
print(f"merged: {after - before} administrators added")
