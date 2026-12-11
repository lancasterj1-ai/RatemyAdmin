# Rate My Admin scraper

The `crawl` workflow (Actions tab) revisits school and district websites with a real browser and saves what it finds to `rma.sqlite` and `out/admins.json`. It runs every 6 hours until every site has had a browser attempt, and you can start it by hand from Actions → crawl → Run workflow.

Local use is unchanged: `python rma.py crawl|export|stats|njdoe`.

## State directories

`states/adapters.py` loads superintendents and principals from each state education department's own directory
(19 states so far), and `states/auto.py` holds the short configuration for most of them. The `states` workflow
runs on the 3rd of every month and after each run rebuilds the map's data in `site/data/` (one file per state,
loaded only when a visitor opens that state). `site/index.html` is the map page.
