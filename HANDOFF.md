# Rate My School Admin: handoff summary (December 12, 2026)

Use this file to start a new chat. It covers what exists, where it lives, how it works and what's next.

## What it is
A map-first public site where teachers, staff, parents, students and community members rate school administrators: principals, assistant principals, supervisors, superintendents and district office staff. The owner bought **ratemyschooladmin.com** (at Porkbun). The site isn't publicly hosted yet.

## Where things live
- **Live prototype (Claude artifact):** https://claude.ai/artifact/GPJU1GKrdVrpf236f2jzCJ
  - One page, `index.html`, plus the data files `data/*.json` (per state, `index.json`, `search-people.json`, `search-places.json`), `geo/*.json` (district outlines) and `us.json`.
  - Runtime capabilities: `db` (9 access rules) and `user`.
- **Code and data repo:** github.com/lancasterj1-ai/RatemyAdmin
  - `site/index.html` is the same page as the artifact.
  - `rma.py` is the website crawler. `rma.sqlite` is its database, and `out/admins.json` is the export.
  - `roles.py` turns job titles into roles.
  - `build_site_data.py` builds `site/data`, and `build_search.py` builds the search files.
  - `states/adapters.py` and `states/manual.py` load the state directories.
  - `seed_sites.py` fills in Idaho district websites.
  - `fetch_geo.py` downloads school locations (NCES EDGE) and district outlines (Census TIGER).
- **Design canvas (logos and colors):** https://claude.ai/artifact/L3yUVLHcC4VdSjAHim8s2o
  - The chosen logo is the star bubble, in chalkboard green and gold.

## Automated data jobs (GitHub Actions)
- **crawl.yml** runs every 6 hours.
  - It crawls school and district websites in the 31 states that have no usable directory file.
  - It then loads the hand-downloaded state files and rebuilds the site data and search, then commits.
  - The noon UTC run is the **supervisor pass**. It goes back to districts for department and curriculum pages, largest districts first.
  - Manual modes: `new`, `retry` (uses a browser) and `supervisors`.
- **states.yml** loads the state directories.
- **probe.yml** tests state sources.
- **geo.yml** runs once a year or manually. It has its own concurrency group and commits only `sources/school_geo.csv.gz` and `site/geo`. The next crawl rebuilds `site/data` with the real locations.

## Data today (from the latest crawl commit)
- **People:** about 98,000 administrators in 50 states.
- **By role:**
  - 68,878 principals
  - 13,758 superintendents
  - 6,667 assistant principals
  - 6,414 central office
  - 2,460 supervisors
- **Idaho** has 97 so far and is filling in as the crawler reaches district websites.
- **School locations** are the real ones (about 102,000 schools from NCES), with ZIP-code centers as a fallback. District outlines are the real Census boundaries for all 50 states and DC.
- **Supervisor rule (owner's decision):** count "Supervisor" plus directors of a *subject or program*, such as "Director of Fine Arts", "Athletic Director" or "STEM Director". Do **not** count coordinators, department chairs, instructional coaches or deans. District-wide directors (special education, curriculum, HR and similar) stay under central office.
- Supervisors are the weak spot: about 5% of districts have any. New Jersey and Arkansas have the most.

## How the site works (current design)
- **Home:**
  - A search box handles names, schools, districts and towns, with nicknames, typos, sound-alike names and a state written at the end ("alpine nj").
  - Below it are State, County and District menus and the map. There's no extra text.
- **Map:**
  - Clicks go state, then county, then school; school dots respond only inside the chosen county.
  - Hover shows a label and a darker shade.
  - Choosing a county opens a **county card** listing its districts, with town districts first, then "Charter, county and special schools". It has a "Find a district or town" box. On phones it becomes a bottom sheet.
  - Clicking a district goes to its page.
  - The logo, the US button and "Start over" all reset everything.
- **District page:**
  - Superintendent first.
  - Then the district office in a grid.
  - Then a schools table (school, principal, rating, Rate).
  - Then "Principals we haven't matched to a school yet".
- **School page:** the list of leaders, then the district.
- **Person page:**
  - Name and "title · school", with Show on map and Rate buttons.
  - A big "Be the first to rate" box where tapping a star starts a rating.
  - The ratings and comments.
  - A grey "Suggest a correction" link.
- **Rating form:**
  - How you know them (relationship).
  - Overall stars.
  - Five areas: Communication, Support, Fairness, School climate, Follow-through. Tapping a star again clears it.
  - How long you've known them (4 choices).
  - Comment (500 characters).
  - School year (defaults to the current one).
  - The form no longer has "would choose again" or tags.
- **Suggest a correction:** one tap.
  - Choices: No longer works here (optional replacement name), Wrong title, Works at a different school, Name misspelled, Something else.
  - Reports go to the owner's review screen.
  - When 3 or more people report someone has left, the person page shows a "May have moved on" tag.
- **Comment moderation:** runs in the browser for now and must move to the server at launch.
  - Contact info, links and street addresses are sent back to fix.
  - These are held for the owner to review:
    - accusations of crimes or misconduct
    - health, family or private-life details
    - other people's names
    - threats, slurs, profanity, rumors
    - all-caps shouting, repetition
  - Everything else posts. Stars always post.
- **Report a comment:** six reasons to choose from. Three reports hide a comment until the owner reviews it.
- **Owner "Review" screen** has four sections:
  - held comments
  - reported comments
  - contact messages
  - additions and corrections
- **Pages and footer:** About, Content Guidelines, Terms of Use, Privacy Policy, Contact us (a form), and For administrators (claim profile, waitlist).

## Owner's style preferences (keep following these)
- Simple and intuitive, with as little text as possible.
- No side boxes; stack things vertically.
- No duplicated results, and no source or "found on" details shown to visitors.
- One clear main action per screen. Rating should be prominent.
- Wording the owner chose: "Suggest a correction", not "Something wrong?".

## Before public launch (agreed order)
1. **Fill in the legal placeholders,** shown in yellow on the Terms and Privacy pages: LLC name, governing state and county, legal email, mailing address. Register a copyright (DMCA) agent. Have a lawyer review the Terms and Privacy Policy, including Section 230, defamation and state privacy law.
2. **Move off the Claude artifact to real hosting,** for example Cloudflare Pages or Vercel, with Supabase or Firebase for data and a sign-in by emailed link. The owner said "soon", after the legal pieces. Move the moderation checks to the server.
3. **Real page addresses for search engines** (for example `/nj/hillsdale/christine-higgins` instead of `#` links).
4. **Make search faster:** split the roughly 10 MB search files by state.
5. Optional "verified staff" badge for people who sign in with a school-domain email, plus rate limits.

## Open items and loose ends
- Publish the newest crawl data (real school locations plus new people) to the artifact. The artifact's `data/*.json` was last published before the latest crawl commit.
- Check whether Ohio, Michigan, New York, Pennsylvania and Illinois directories list supervisors and directors, with a probe run.
- Confirm the state-directory update removes people who've left, not just adds new ones.
- Watch the supervisor pass and the "supervisors: X of Y districts" line in each crawl log.
- Bergen County Technical High School - Paramus appears twice in New Jersey's source data. Decide whether to merge same-name schools in the same town.
- The design canvas has no further logo work pending.

## Working notes for the next session
- Repo clone: `/home/claude/ratemyadmin`. Working copy of the site: `/home/claude/site`. Copy `index.html` between them after edits.
- Test locally with `python3 -m http.server 8765` in `/home/claude/site`, plus the Playwright scripts in the scratchpad (a mock db and user in `mock.js`; d3 and topojson served from the local `libs/node_modules`).
- To publish: Artifact publish with `file_path` `/home/claude/site/index.html` and `url` set to the artifact. When updating data files, pass `root: /home/claude/site` and a `files` list. List the artifact's files first if the publish is refused.
- GitHub: use `gh`. Workflows share the `crawl` concurrency group, except `geo`.
