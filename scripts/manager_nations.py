"""Managers with no flag on the Managers page, and what Wikidata says of each.

API-Football gives some managers no nationality. Those are kept by hand in
web/src/lib/managerNations.json, which the page uses only where the feed says nothing. Run this to
see who is still missing and who Wikidata thinks he is; check each one (the club has to fit, two
men can share a name, and one the feed calls "G. Strachan" is only found under his full name) before adding him to the file. It writes nothing.

    python scripts/manager_nations.py [https://thecornerfc.com]
"""
import html
import json
import re
import sys
import urllib.parse
import urllib.request

SPARQL = "https://query.wikidata.org/sparql"
AT_ONCE = 100         # names a query: asked one at a time, Wikidata soon refuses


def fetch(url, data=None):
    asked = urllib.request.Request(url, data=data, headers={"User-Agent": "Mozilla/5.0 (manager-nations script)"})
    with urllib.request.urlopen(asked, timeout=70) as r:
        return r.read().decode()


def missing(site):
    """[(coach id, name, his team)] for each manager the page shows without a flag."""
    page = fetch(site + "/managers")
    body = page[page.index('class="leaderboard clubs managers"'):]
    out = []
    for row in re.findall(r"<tr title=\".*?\">(.*?)</tr>", body, re.S):
        if 'class="flag"' in row:
            continue
        who = re.search(r"m=(\d+)[^>]*>(.*?)</a>", row)
        team = re.search(r'title="(.*?)"', row)
        out.append((int(who[1]), html.unescape(who[2]), html.unescape(team[1]) if team else ""))
    return out


def wikidata(names):
    """{name: [what Wikidata says of each football manager or player called that]}"""
    out = {}
    for i in range(0, len(names), AT_ONCE):
        values = " ".join(f"{json.dumps(n, ensure_ascii=False)}@{lang}" for n in names[i:i + AT_ONCE] for lang in ("en", "mul", "es", "de"))
        query = """SELECT ?n ?p (SAMPLE(?d) AS ?about) (GROUP_CONCAT(DISTINCT ?sl; separator=", ") AS ?plays)
              (GROUP_CONCAT(DISTINCT ?cl; separator=", ") AS ?citizen) (GROUP_CONCAT(DISTINCT ?tl; separator=", ") AS ?managed) WHERE {
            VALUES ?n { %s } ?p rdfs:label|skos:altLabel ?n; wdt:P106 ?job. VALUES ?job { wd:Q628099 wd:Q937857 }
            OPTIONAL { ?p wdt:P1532/rdfs:label ?sl. FILTER(lang(?sl) = "en") }
            OPTIONAL { ?p wdt:P27/rdfs:label ?cl. FILTER(lang(?cl) = "en") }
            OPTIONAL { ?p wdt:P6087/rdfs:label ?tl. FILTER(lang(?tl) = "en") }
            OPTIONAL { ?p schema:description ?d. FILTER(lang(?d) = "en") } } GROUP BY ?n ?p""" % values
        for row in json.loads(fetch(SPARQL, urllib.parse.urlencode({"query": query, "format": "json"}).encode()))["results"]["bindings"]:
            say = {k: v["value"] for k, v in row.items()}
            line = f"{say['p'].rsplit('/', 1)[-1]}: {say.get('about', '')}; plays for {say['plays'] or '-'}; citizen of {say['citizen'] or '-'}; managed {say['managed'] or '-'}"
            if line not in out.setdefault(say["n"], []):
                out[say["n"]].append(line)
    return out


def main():
    who = missing(sys.argv[1] if len(sys.argv) > 1 else "https://thecornerfc.com")
    found = wikidata(sorted({name for _, name, _ in who}))
    for coach, name, team in who:
        print(f"{coach} | {name} | {team}")
        for line in found.get(name, []):
            print("    " + line)
    print(f"{len(who)} managers without a flag")


if __name__ == "__main__":
    main()
