# Rate My Admin scraper

The `crawl` workflow (Actions tab) revisits school and district websites with a real browser and saves what it finds to `rma.sqlite` and `out/admins.json`. It runs every 6 hours until every site has had a browser attempt, and you can start it by hand from Actions → crawl → Run workflow.

Local use is unchanged: `python rma.py crawl|export|stats|njdoe`.
