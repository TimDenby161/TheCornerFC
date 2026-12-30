using TheCornerFC.Web.Data;

namespace TheCornerFC.Web.Site;

// Leagues and the clubs tables on league and country pages (web/src/lib/league.ts and
// web/src/lib/server/league.ts).
public static class Leagues
{
    // clubs playing their league football in this competition this season, best rated first
    public static List<Club> LeagueClubs(List<Club> all, int lid) => all.Where(r => r.InLeague && r.League == lid).OrderByDescending(r => r.Lt).ToList();
    public static double? AvgRating(List<Club> rows) => rows.Count > 0 ? rows.Sum(r => r.Lt) / rows.Count : null;

    public sealed record Average(int Lid, string Name, string Country, int Clubs, double Lt, double Current, double Trend);

    // Every league with rated clubs this season, with the averages of their ratings
    public static List<Average> Averages(SiteDoc site, List<Club> all) =>
        site.Competitions.Where(kv => kv.Value.Type == "League").SelectMany(kv =>
        {
            var clubs = LeagueClubs(all, int.Parse(kv.Key));
            if (clubs.Count == 0) return [];
            double lt = clubs.Sum(c => c.Lt) / clubs.Count, current = clubs.Sum(c => c.Current) / clubs.Count;
            return new[] { new Average(int.Parse(kv.Key), kv.Value.Name, kv.Value.Country, clubs.Count, lt, current, Score.Change(lt, current)) };
        }).ToList();

    // ---- Sortable tables: a column's first click sorts it best first (dir 1 = ascending), a
    // second reverses. Blanks last; ties keep the table's own order.
    public sealed record Col<T>(int Dir, Func<T, IComparable?> Val);
    public sealed record Sort(string Key, int Dir);

    public static Sort PickSort<T>(IReadOnlyDictionary<string, Col<T>> cols, string def, string? key, bool reversed)
    {
        var k = key is not null && cols.ContainsKey(key) ? key : def;
        return new(k, reversed ? -cols[k].Dir : cols[k].Dir);
    }

    public static List<T> SortRows<T>(IEnumerable<T> rows, Sort s, IReadOnlyDictionary<string, Col<T>> cols)
    {
        var val = cols[s.Key].Val;
        return rows.Select((r, i) => (r, i)).OrderBy(x => x, Comparer<(T r, int i)>.Create((a, b) =>
        {
            IComparable? x = val(a.r), y = val(b.r);
            if (x is null || y is null) return x is null && y is null ? a.i - b.i : x is null ? 1 : -1;
            var c = x is string xs ? Js.Compare.Compare(xs, (string)y) : x.CompareTo(y);
            return c * s.Dir is var d and not 0 ? Math.Sign(d) : a.i - b.i;
        })).Select(x => x.r).ToList();
    }

    // A row of the clubs table on league and country pages: a club's ratings with its rank by
    // Current Strength in the list (which stays whatever the table is sorted by)
    public sealed record RatingRow(int I, int Team, string Name, int? Pos, int Played, (int League, string Name)? Meta,
        double? Attack, int AttackHeat, double? Defence, int DefenceHeat, double Current, int CurrentHeat, double? Form, double Long);

    // Shaded against the clubs in the list, not the world: every Premier League club is in the
    // world's top few per cent, so the world's colours made the whole table one green (owner, 2026-12-29)
    public static Func<List<Club>, Func<Club, int?>?, Func<Club, (int, string)?>?, List<RatingRow>> RatingRows(Func<int, string> name) => (rows, pos, meta) =>
    {
        Func<double?, int> attack = Heat(rows.Select(r => r.Attack)), defence = Heat(rows.Select(r => r.Defence)), current = Heat(rows.Select(r => (double?)r.Current));
        return rows.OrderByDescending(r => r.Current).Select((r, i) => new RatingRow(i + 1, r.Team, name(r.Team), pos?.Invoke(r), r.Played, meta?.Invoke(r),
            r.Attack, attack(r.Attack), r.Defence, defence(r.Defence), r.Current, current(r.Current), r.Form, r.Lt)).ToList();
    };

    // A value's shade from 0 (the lowest in the list, plain) to 6 (the highest, solid green),
    // by how far it is between the two
    public static Func<double?, int> Heat(IEnumerable<double?> values)
    {
        var known = values.OfType<double>().ToList();
        if (known.Count == 0) return _ => 0;
        double low = known.Min(), high = known.Max();
        return v => v is { } x && high > low ? (int)Math.Round(6 * Math.Clamp((x - low) / (high - low), 0, 1), MidpointRounding.AwayFromZero) : 0;
    }

    public static readonly IReadOnlyDictionary<string, Col<RatingRow>> StrengthCols = new Dictionary<string, Col<RatingRow>>
    {
        ["rank"] = new(1, r => r.I), ["club"] = new(1, r => r.Name), ["pos"] = new(1, r => r.Pos),
        ["played"] = new(-1, r => r.Played), ["attack"] = new(-1, r => r.Attack), ["defence"] = new(-1, r => r.Defence),
        ["current"] = new(-1, r => r.Current), ["form"] = new(-1, r => r.Form), ["long"] = new(-1, r => r.Long),
    };

    // Clubs stronger now than the average club of a better league in their country (one at least
    // Better above their own, so two leagues side by side aren't set against each other), strongest first
    const double Better = 3 * Score.Club;
    public static List<Club> TooGood(IReadOnlyList<(List<Club> Clubs, double? Avg)> leagues, int most) =>
        leagues.Where(l => l.Avg is not null).SelectMany(l => leagues.Where(x => x.Avg >= l.Avg + Better).Min(x => x.Avg) is { } above
            ? l.Clubs.Where(c => c.Current > above) : []).OrderByDescending(c => c.Current).Take(most).ToList();

    // The clubs in a competition that have a rating: this season's league members plus anyone in
    // its table (or, with no table yet, its fixtures), strongest first by Baseline Strength
    public static List<Club> LeagueRanked(List<Club> all, int lid, List<TableRow> table, List<Fixture> fixtures)
    {
        var ids = new List<int>();
        void Add(int t) { if (!ids.Contains(t)) ids.Add(t); }
        foreach (var r in table) Add(r.Team);
        foreach (var c in LeagueClubs(all, lid)) Add(c.Team);
        if (table.Count == 0) foreach (var f in fixtures) { Add(f.Home); Add(f.Away); }
        var byTeam = all.ToDictionary(c => c.Team);
        return ids.Where(byTeam.ContainsKey).Select(t => byTeam[t]).OrderByDescending(c => c.Lt).ToList();
    }

    // ---- A league table's zones (promotion, Europe, relegation ...), from the notes on its rows:
    // each note's class, in the order the notes first appear
    public static List<(string Text, string Cls)> Zones(IEnumerable<string?> descriptions)
    {
        var zones = new List<(string, string)>();
        int next = 0, releg = 0;
        foreach (var d in descriptions)
        {
            if (string.IsNullOrEmpty(d) || zones.Any(z => z.Item1 == d)) continue;
            zones.Add((d, d == Down ? "zone-down" : d.Contains("relegation", StringComparison.OrdinalIgnoreCase) ? (releg++ > 0 || descriptions.Contains(Down) ? "zone-down2" : "zone-down") : $"zone-{Math.Min(next++, 4)}"));
        }
        return zones;
    }

    // What a place brings, in plain words, from the feed's note on it: "Promotion - Champions League
    // (League phase)" is "Champions League", "Relegation - Championship" is "Going down"
    public const string Down = "Going down";
    static readonly string[] Abroad = ["Champions League", "Europa League", "Conference League", "Libertadores", "Sudamericana", "Champions Cup"];
    public static string? ZoneSay(string? note)
    {
        if (string.IsNullOrWhiteSpace(note)) return null;
        var t = note.Trim();
        bool Has(params string[] words) => words.Any(w => t.Contains(w, StringComparison.OrdinalIgnoreCase));
        var playOff = Has("play off", "play-off", "playoff", "play out");
        if (Has("relegation group")) return "Relegation group";
        // ("Eredivisie (Relegation)" is the place that plays to stay up; the ones that go say so first)
        if (Has("relegation", "play out")) return playOff || !t.StartsWith("Relegation", StringComparison.OrdinalIgnoreCase) ? "Relegation play-off" : Down;
        if (Has("championship group", "championship round")) return "Title group";
        if (Has("1/8-finals", "round of 16")) return "Last 16";
        if (Has("1/16-finals")) return "Play-off round";
        if (Has("quarter-finals")) return "Play-offs, quarter-finals";
        if (Has("semi-finals")) return "Play-offs, semi-finals";
        if (t.StartsWith("ECL", StringComparison.Ordinal)) return "Conference League qualifying";
        if (Abroad.FirstOrDefault(a => Has(a)) is { } cup) return playOff || Has("qualif") ? $"{cup} qualifying" : cup;
        if (Has("qualif")) return "European qualifying";
        return playOff ? "Play-offs" : Has("promotion") ? "Going up" : t;
    }

    // The feed can send one table under two names (La Liga and "Primera División"): it is shown
    // once, the copy that says the most about its places
    public static List<TableRow> Once(List<TableRow> table)
    {
        var groups = table.GroupBy(r => r.Group ?? "").Select(g => (Same: string.Join(';', g.OrderBy(r => r.Team).Select(r => $"{r.Team}/{r.Played}/{r.Points}")),
            Says: g.Select(r => r.Description).Distinct().Count(), Rows: g.ToList())).ToList();
        return groups.GroupBy(g => g.Same).Select(s => s.MaxBy(g => g.Says).Rows).SelectMany(r => r).ToList();
    }
    public static string ZoneOf(List<(string Text, string Cls)> zones, string? description) =>
        description is null ? "" : zones.FirstOrDefault(z => z.Text == description).Cls ?? "";

    // points from a form string, newest first ("WDL" = 4)
    public static int? FormPoints(string? form) => string.IsNullOrEmpty(form) ? null : form.Sum(c => c switch { 'W' => 3, 'D' => 1, _ => 0 });

    // "Round 6" for "Regular Season - 6"
    public static string RoundLabel(string? r) => System.Text.RegularExpressions.Regex.Replace(r ?? "", @"^Regular Season - (\d+)$", "Round $1");

    // ---- A league's own matches tab: its rounds in the order they are first played, and the one
    // to open on (the round with the next fixture, else the last)
    public static readonly HashSet<string> Finished = ["FT", "AET", "PEN", "AWD", "WO"];
    public static readonly HashSet<string> Live = ["1H", "HT", "2H", "ET", "BT", "P", "LIVE", "INT", "SUSP"];
    static readonly HashSet<string> Off = ["CANC", "PST", "ABD"];

    public static (List<string> Rounds, string? Open) Rounds(List<Fixture> fixtures)
    {
        var rounds = fixtures.Select(f => f.Round ?? "").Distinct().ToList();
        var next = fixtures.FirstOrDefault(f => !Finished.Contains(f.Status) && !Off.Contains(f.Status));
        return (rounds, next is not null ? next.Round ?? "" : rounds.LastOrDefault());
    }
    public static string? OffText(string status) => status switch { "PST" => "Postponed", "CANC" => "Cancelled", "ABD" => "Abandoned", _ => null };

    // a chance as the projected table shows it
    public static string ChanceText(double p) => p <= 0 ? "–" : p < 0.005 ? "<1%" : p > 0.995 && p < 1 ? ">99%" : $"{Js.RoundInt(p * 100)}%";
}
