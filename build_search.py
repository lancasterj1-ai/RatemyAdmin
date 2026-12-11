"""Build the national search index for the map: site/data/search.json.

Reads the per-state files that build_site_data.py writes (same order, so indexes line up) and adds
a nickname table from sources/nicknames.csv (carltonnorthern/nicknames, Apache-2.0).

Two files, so neither nears the 16 MB per-file limit as the country fills in:
search-people.json  p:    people  [name, role, fips, schoolIdx or -1, districtIdx, adminIdx]   (indexes within that state's file)
search-places.json  o:    places  [name, kind 0=school 1=district, fips, idx, city]
  nick: [[name, nickname, nickname, ...], ...]
"""
import csv, json, sys, os
from collections import defaultdict

def main(data_dir="site/data", nick_csv="sources/nicknames.csv"):
    index = json.load(open(os.path.join(data_dir, "index.json")))
    people, places = [], []
    for fips, st in sorted(index["states"].items()):
        path = os.path.join(data_dir, st["st"] + ".json")
        if not os.path.exists(path):
            continue
        d = json.load(open(path))
        for i, s in enumerate(d["schools"]):
            places.append([s[1], 0, fips, i, s[3] or ""])
        for i, x in enumerate(d["districts"]):
            places.append([x[1], 1, fips, i, ""])
        for i, a in enumerate(d["admins"]):
            people.append([a[0], a[2], fips, a[3], a[4], i])
    groups = defaultdict(set)
    for r in csv.DictReader(open(nick_csv)):
        if r["relationship"] == "has_nickname":
            groups[r["name1"].strip().lower()].add(r["name2"].strip().lower())
    nick = [[k] + sorted(v) for k, v in sorted(groups.items())]
    for name, obj in (("search-people.json", {"p": people}),
                      ("search-places.json", {"o": places, "nick": nick, "asOf": index.get("asOf")})):
        with open(os.path.join(data_dir, name), "w") as f:
            json.dump(obj, f, separators=(",", ":"), ensure_ascii=False)
    old = os.path.join(data_dir, "search.json")
    if os.path.exists(old):
        os.remove(old)
    print(f"search index: {len(people):,} people, {len(places):,} schools and districts, {len(nick):,} nickname groups")

if __name__ == "__main__":
    main(*sys.argv[1:])
