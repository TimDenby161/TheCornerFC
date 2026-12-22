"""Weekly wage estimates and contract months for every club Salary Sport lists, matched to our player ids.

Reads each Salary Sport league page under salarysport.com/football/, every club page they link,
and our own squad list for the matching club (thecornerfc.com/club/<id>/planner?list=true), then
writes the matches into web/src/lib/contracts.json after each league. Existing Capology entries
and hand-checked entries (no "url") are kept; Salary Sport entries this script wrote before are
replaced.

    python scripts/salary_sport_wages.py            # all leagues
    python scripts/salary_sport_wages.py --league premier-league --league championship

Run it again whenever the wages page is to be refreshed, then update "Checked" in
site/TheCornerFC.Web/Pages/Club/Planner.cshtml.
"""
import argparse
import html
import json
import re
import sys
import time
import unicodedata
import urllib.parse
import urllib.request
from pathlib import Path

SS = "https://salarysport.com"
SITE = "https://thecornerfc.com"
OUT = Path(__file__).resolve().parent.parent / "web/src/lib/contracts.json"
AGENT = "Mozilla/5.0 (compatible; TheCornerFC wages refresh)"
NOT_CLUBS = {"finances", "highest-paid", "prize-money", "shirt-prices", "stadium-tours", "transfers", "wages-by-age"}
NOT_LEAGUES = {"agents", "all-time-earners", "compare", "contract-length", "contracts-expiring", "finances",
               "highest-wage-bill", "how-long-to-earn", "nationality", "other", "shirt-prices", "stadium-tours",
               "transfers", "wages-by-age", "player", "frauen-bundesliga", "liga-f"}
CUP = re.compile(r"Cup|Trophy|League$(?<=Champions League)|Europa|Conference League|Club World")
MONTHS = {m: i for i, m in enumerate("JAN FEB MAR APR MAY JUN JUL AUG SEP OCT NOV DEC".split(), 1)}
# Words that say nothing about which club it is, and our short names' long forms.
GENERIC = {"fc", "afc", "cf", "sc", "ac", "the", "and", "de", "club", "football", "calcio", "1", "sv", "vfl", "vfb", "tsg"}
COMMON = {"athletic", "city", "united", "town", "rovers", "sporting", "real", "racing", "olympic", "athletico", "county", "albion", "wanderers"}
ALIASES = {"accrington stanley": "accrington st", "ct": "caledonian thistle","utd": "united", "man": "manchester", "wolves": "wolverhampton", "spurs": "tottenham", "qpr": "queens park rangers",
           "west brom": "west bromwich", "boro": "middlesbrough", "psg": "paris saint germain", "inter": "internazionale"}


def get(url: str) -> str:
    parts = urllib.parse.urlsplit(url)
    url = urllib.parse.urlunsplit(parts._replace(path=urllib.parse.quote(parts.path, safe="/%")))
    for attempt in range(3):
        try:
            req = urllib.request.Request(url, headers={"User-Agent": AGENT})
            with urllib.request.urlopen(req, timeout=30) as r:
                return r.read().decode("utf-8", "replace")
        except urllib.error.HTTPError as e:
            if e.code == 404:
                return ""
            time.sleep(2 + attempt * 3)
        except Exception:
            time.sleep(2 + attempt * 3)
    return ""


def norm(text: str) -> str:
    text = unicodedata.normalize("NFKD", html.unescape(text)).encode("ascii", "ignore").decode().lower()
    text = re.sub(r"[^a-z0-9 ]+", " ", text.replace("&", " and "))
    return re.sub(r"\s+", " ", text).strip()


def tokens(name: str) -> set[str]:
    text = norm(name)
    for short, long in ALIASES.items():
        text = re.sub(rf"\b{short}\b", long, text)
    return {t for t in text.split() if t not in GENERIC}


def leagues() -> list[str]:
    page = get(SS + "/football/")
    found = {html.unescape(m) for m in re.findall(r'href="/football/([^/"]+)/"', page)}
    # Women's leagues share club names with the men's sides our squads are.
    return sorted(l for l in found - NOT_LEAGUES if not re.search(r"f[eé]minin|frauen|women|wsl|liga-f", l))


def clubs_in(league: str) -> dict[str, str]:
    page = get(f"{SS}/football/{league}/")
    out = {}
    # Club links wrap a crest round the name, so the name is read from the address.
    for path in re.findall(rf'href="(/football/{re.escape(league)}/[^/"]+/)"', page):
        path = html.unescape(path)
        slug = path.split("/")[3]
        if slug not in NOT_CLUBS:
            out[path] = re.sub(r"\bf\.?c\.?$", "", slug.replace("-", " ").replace(".", ". ")).strip()
    return out


def wage_rows(path: str) -> list[dict]:
    page = get(SS + path)
    rows = []
    for row in page.split("<tr data-row")[1:]:
        row = row.split("</tr>")[0]
        name = re.search(r'data-name="([^"]*)"', row)
        weekly = re.search(r'data-weekly="(\d+)"', row)
        if not name or not weekly or int(weekly.group(1)) <= 0:
            continue
        age = re.search(r'data-age="(\d+)"', row)
        ends = re.search(r">([A-Z]{3}) (\d{4})</td>", row)
        slug = re.search(r'href="/football/player/([^/"]+)/"', row)
        rows.append({"name": html.unescape(name.group(1)), "age": int(age.group(1)) if age else None,
                     "wage": int(weekly.group(1)),
                     "expiry": f"{ends.group(2)}-{MONTHS[ends.group(1)]:02d}" if ends and ends.group(1) in MONTHS else None,
                     "url": f"{SS}/football/player/{html.unescape(slug.group(1))}/" if slug else SS + path})
    return rows


def our_clubs() -> list[dict]:
    page = get(SITE + "/club-planner")
    data = re.search(r'data-island="club-picker"><script type="application/json">(.*?)</script>', page, re.S)
    return json.loads(data.group(1))["clubs"]


def our_squad(club: int) -> list[dict]:
    page = get(f"{SITE}/club/{club}/planner?list=true")
    out = []
    for pid, name, pos, age in re.findall(
            r'<a class="player-link" href="/player/(\d+)">([^<]*)</a>.*?<td>([^<]*)</td>\s*<td>([^<]*)</td>', page, re.S):
        out.append({"id": pid, "name": html.unescape(name), "age": int(age) if age.isdigit() else None})
    return out


def match_club(name: str, ours: list[dict]) -> dict | None:
    theirs = tokens(name)
    hits = [c for c in ours if (t := tokens(c["name"])) and t <= theirs]
    if len(hits) > 1:  # "Manchester" alone inside "Manchester City": keep the closest
        best = max(len(tokens(c["name"])) for c in hits)
        hits = [c for c in hits if len(tokens(c["name"])) == best]
    if len(hits) > 1:  # "Athletic Club" inside "Wigan Athletic": a name of common words alone loses
        hits = [c for c in hits if not tokens(c["name"]) <= COMMON] or hits
    if len(hits) > 1:  # "Liverpool" and the FA Cup's "AFC Liverpool": the club in a league
        hits = [c for c in hits if not CUP.search(c["league"] or "")]
    return hits[0] if len(hits) == 1 else None


def match_player(p: dict, rows: list[dict]) -> dict | None:
    ours = norm(p["name"])
    def close(r):
        return p["age"] is None or r["age"] is None or abs(p["age"] - r["age"]) <= 1
    exact = [r for r in rows if norm(r["name"]) == ours and close(r)]
    if len(exact) == 1:
        return exact[0]
    # On a surname alone, both ages must be known and agree.
    ends = [r for r in rows if (norm(r["name"]).endswith(" " + ours) or norm(r["name"]).split()[-1] == ours.split()[-1])
            and close(r) and (" " in ours or (p["age"] is not None and r["age"] is not None))]
    if len(ends) == 1:
        return ends[0]
    first = [r for r in ends if norm(r["name"])[0] == ours[0]] if " " in ours else []
    return first[0] if len(first) == 1 else None


def save(kept: dict, found: dict) -> None:
    for pid, entry in found.items():
        old = kept.get(pid)
        if old and (old.get("slug") or (old.get("source") == "Salary Sport" and "url" not in old)):
            continue  # Capology and hand-checked entries win
        kept[pid] = entry
    lines = [f"\t{json.dumps(k)}: {json.dumps(v, ensure_ascii=False)}" for k, v in kept.items()]
    OUT.write_text("{\n" + ",\n".join(lines) + "\n}\n")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--league", action="append", help="Salary Sport league slug, e.g. premier-league")
    args = ap.parse_args()
    ours = our_clubs()
    kept = json.loads(OUT.read_text())
    found: dict[str, dict] = {}
    done: set[int] = set()
    report = []
    for league in args.league or leagues():
        for path, name in clubs_in(league).items():
            club = match_club(name, ours)
            if not club or club["id"] in done:
                if not club:
                    report.append(f"no club match: {league} / {name}")
                continue
            rows, squad = wage_rows(path), our_squad(club["id"])
            time.sleep(0.3)
            hits = {}
            for p in squad:
                r = match_player(p, rows)
                if r and r["expiry"]:
                    hits[p["id"]] = {"club": club["id"], "expiry": r["expiry"], "wage": r["wage"],
                                     "source": "Salary Sport", "url": r["url"]}
            matched = len(hits)
            # A few surname matches against a squad of thirty is the wrong club ("Inter Kashi" for
            # Inter): keep a club only when a fair share of its squad matched.
            if not matched or matched < min(3, len(squad)) or matched < len(squad) // 5:
                report.append(f"no club match: {league} / {name} (only {matched}/{len(squad)} with {club['name']})")
                continue
            done.add(club["id"])
            found.update(hits)
            report.append(f"{league} / {name} -> {club['name']} ({club['id']}): {matched}/{len(squad)}")
            print(report[-1], flush=True)
        save(kept, found)  # after each league, so a stopped run keeps what it found
    save(kept, found)
    print(f"\n{len(done)} clubs, {len(found)} players matched, {len(kept)} entries written", flush=True)
    print("\n".join(r for r in report if r.startswith("no club")), file=sys.stderr)


if __name__ == "__main__":
    main()
