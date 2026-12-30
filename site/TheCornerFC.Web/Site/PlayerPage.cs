using TheCornerFC.Web.Data;

namespace TheCornerFC.Web.Site;

// A player's page, worked out from his row in the Players list and his own file
// (web/src/lib/player.ts)
public static class PlayerPage
{
    // ---- A season's lines added up, all his clubs (null where no line has the stat)
    public sealed record SeasonSum(int? Apps, int? Starts, int? Minutes, int? Goals, int? Assists, int? Yellow, int? Red)
    {
        public int? this[string k] => k switch { "apps" => Apps, "starts" => Starts, "minutes" => Minutes, "goals" => Goals, "assists" => Assists, "yellow" => Yellow, _ => Red };
    }
    public static SeasonSum? Sum(List<SeasonLine> rows)
    {
        if (rows.Count == 0) return null;
        static int? S(IEnumerable<int?> vs) { var known = vs.Where(v => v is not null).ToList(); return known.Count > 0 ? known.Sum() : null; }
        return new(S(rows.Select(r => (int?)r.Apps)), S(rows.Select(r => r.Starts)), S(rows.Select(r => (int?)r.Minutes)), S(rows.Select(r => r.Goals)),
            S(rows.Select(r => r.Assists)), S(rows.Select(r => r.Yellow)), S(rows.Select(r => r.Red)));
    }

    // ---- Penalties in league matches, in words: all his seasons, then the one under way
    public static List<string> Penalties(PenaltyRows? p, int year)
    {
        var o = new List<string>();
        if (p?.Taken is { Length: > 0 } t)
        {
            int scored = t.Sum(r => r[1]), taken = scored + t.Sum(r => r[2]);
            o.Add($"Scored {scored} of {taken} taken{(t.FirstOrDefault(r => r[0] == year) is { } n ? $", {n[1]} of {n[1] + n[2]} this season" : ", none this season")}.");
        }
        if (p?.Faced is { Length: > 0 } f)
        {
            int faced = f.Sum(r => r[1]), kept = f.Sum(r => r[2]);
            o.Add($"Faced {faced}, {kept} not scored (saved or missed){(f.FirstOrDefault(r => r[0] == year) is { } n ? $". This season: faced {n[1]}, {n[2]} not scored" : "")}.");
        }
        return o;
    }

    // ---- Positions
    static readonly HashSet<string> NoRole = ["G", "D", "M", "F", "SUB"]; // a start without a line-up position, or off the bench
    public static readonly IReadOnlyDictionary<string, string> PosWord = new Dictionary<string, string> { ["G"] = "GK", ["D"] = "DEF", ["M"] = "MID", ["F"] = "FWD", ["SUB"] = "Sub" };

    // The group a season is rated as: the role group with most starting minutes that season (as
    // the model does); starts without a line-up position only if there's nothing else
    public static string? SeasonGroup(List<(string Role, double Minutes)>? list)
    {
        var by = new List<(string G, double M)>();
        void Add(string g, double m) { var k = by.FindIndex(x => x.G == g); if (k < 0) by.Add((g, m)); else by[k] = (g, by[k].M + m); }
        foreach (var (r, m) in list ?? []) if (!NoRole.Contains(r) && Names.GroupOf.TryGetValue(r, out var g)) Add(g, m);
        if (by.Count == 0) foreach (var (r, m) in list ?? []) if (Names.GroupOf.TryGetValue(r, out var g)) Add(g, m);
        return by.Count > 0 ? by.Select((x, i) => (x, i)).OrderByDescending(t => t.x.M).ThenBy(t => t.i).First().x.G : null;
    }

    // shares of his starting minutes (minutes off the bench have no position and aren't counted;
    // positions under 3% grouped as "other")
    public sealed record Share(string Label, int Pct, bool Other);
    public static List<Share> PositionShares(List<(string Role, double Minutes)> list)
    {
        list = list.Where(x => x.Role != "SUB").ToList();
        var total = list.Sum(x => x.Minutes);
        if (total == 0) return [];
        var shown = list.Where(x => x.Minutes / total >= 0.03).ToList();
        var other = total - shown.Sum(x => x.Minutes);
        var o = shown.Select(x => new Share(PosWord.GetValueOrDefault(x.Role) ?? x.Role, Js.RoundInt(100 * x.Minutes / total), false)).ToList();
        if (other > 0) o.Add(new Share("other", Js.RoundInt(100 * other / total), true));
        return o;
    }

    // His positions in a row, most played first (his share of starting minutes over 12 months,
    // else all time; then best rank): his rank in each role group he has one in, and his share
    // there. Keepers have no position ranks: their keeper rank is their rank.
    static readonly string[] Groups = ["GK", "CB", "FB", "WB", "DM", "CM", "AM", "W", "ST"];
    public sealed record Chip(string Group, string Name, double Rank, int Pct, bool Main);
    public static List<Chip> PositionChips(string? position, double? rank, IReadOnlyDictionary<string, double>? ranks, Dictionary<string, System.Text.Json.JsonElement[][]>? positions)
    {
        var group = position is not null ? Names.GroupOf.GetValueOrDefault(position) : null;
        double? RankIn(string g) => ranks?.TryGetValue(g, out var r) == true ? r : g == group ? rank : null;
        var ranked = Groups.Where(g => RankIn(g) is not null).ToList();
        var rows = PlayerFiles.Roles(positions?.GetValueOrDefault("12m") ?? positions?.GetValueOrDefault("all")).Where(x => x.Role != "SUB").ToList();
        var total = rows.Sum(x => x.Minutes);
        var mins = new Dictionary<string, double>();
        foreach (var (r, m) in rows) if (Names.GroupOf.TryGetValue(r, out var g)) mins[g] = mins.GetValueOrDefault(g) + m;
        return ranked.OrderByDescending(g => mins.GetValueOrDefault(g)).ThenByDescending(g => RankIn(g)!.Value)
            .Select(g => new Chip(g, Names.GroupSingle[g], RankIn(g)!.Value, total != 0 ? Js.RoundInt(100 * mins.GetValueOrDefault(g) / total) : 0, g == group)).ToList();
    }
}
