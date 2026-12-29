"""Turns two open data sets into small tables keyed by our own player ids (open_data/, gitignored).

- Wikidata (CC0): height in cm.
- Wyscout events, 2017/18, five leagues (CC BY 4.0: Pappalardo et al., "A public data set of
  spatio-temporal match events in soccer competitions", Scientific Data 6:236, 2019,
  doi.org/10.6084/m9.figshare.c.4415000): duels in the air and on the ground, apart.

A player is matched on date of birth and a shared surname word; a birthday and name shared by two
people matches nobody."""
from collections import defaultdict
from pathlib import Path
import codecs
import gzip
import html
import json
import re
import unicodedata
import zipfile

ROOT = Path(__file__).resolve().parent
RAW = ROOT / 'open_data'
LEAGUES = ('England', 'France', 'Germany', 'Italy', 'Spain')


def words(name):
    s = html.unescape(name or '').replace('ø', 'o').replace('Ø', 'O').replace('ł', 'l').replace('ß', 'ss').replace('ı', 'i')
    s = unicodedata.normalize('NFKD', s).encode('ascii', 'ignore').decode().lower()
    return [w for w in re.split(r"[^a-z]+", s) if w]


def same(a, b):
    """A shared word of three letters or more, and no clash of first initials where one is shortened."""
    a, b = words(a), words(b)
    if not {w for w in a if len(w) > 2} & {w for w in b if len(w) > 2}:
        return False
    return not (len(a[0]) == 1 and len(a) > 1 and a[0] not in {w[0] for w in b})


def match(ours, theirs):
    """{our id: their row}; theirs = [(birth date, name, value)]."""
    born = defaultdict(list)
    for t in theirs:
        born[t[0]].append(t)
    out, used = {}, defaultdict(list)
    for p in ours:
        if not p[2]:
            continue
        hit = [t for t in born.get(p[2][:10], ()) if same(p[1], t[1])]
        if len({t[2] if not isinstance(t[2], dict) else id(t[2]) for t in hit}) == 1:
            out[p[0]] = hit[0]; used[id(hit[0])].append(p[0])
    for ids in used.values():
        if len(ids) > 1:
            for i in ids:
                out.pop(i)
    return out


def wyscout():
    """Per player: minutes are not in the events, so counts and shares only."""
    raw = json.loads((RAW / 'wyscout/players.json').read_text())
    d = lambda s: codecs.decode(s, 'unicode_escape') if '\\u' in s else s
    who = {p['wyId']: (p['birthDate'], d(f"{p['firstName']} {p['lastName']} {p['shortName']}"), p['role']['code2']) for p in raw}
    n = defaultdict(lambda: defaultdict(int))
    with zipfile.ZipFile(RAW / 'wyscout/events.zip') as z:
        for league in LEAGUES:
            for e in json.loads(z.read(f'events_{league}.json')):
                if e['eventName'] != 'Duel' or not e['playerId']:
                    continue
                kind = {'Air duel': 'air', 'Ground defending duel': 'defending', 'Ground attacking duel': 'attacking',
                        'Ground loose ball duel': 'loose'}[e['subEventName']]
                tags = {t['id'] for t in e['tags']}
                c = n[e['playerId']]
                c[kind] += 1; c[kind + '_won'] += 703 in tags; c[kind + '_drawn'] += 702 in tags
    return [(who[p][0], who[p][1], {**c, 'role': who[p][2]}) for p, c in n.items() if p in who]


def main():
    ours = json.loads(gzip.decompress((ROOT.parent / 'club_level_speed/inputs.json.gz').read_bytes()))['players']
    tall = [(r[2], r[1], r[3]) for r in json.loads((RAW / 'wikidata/heights.json').read_text()) if r[1] and 150 <= r[3] <= 215]
    h, w = match(ours, tall), match(ours, wyscout())
    out = {'height_cm': {k: v[2] for k, v in h.items()}, 'wyscout': {k: v[2] for k, v in w.items()}}
    (RAW / 'players.json').write_text(json.dumps(out))
    print(len(ours), 'players;', len(h), 'heights;', len(w), 'of the 2017/18 players')


if __name__ == '__main__':
    main()
