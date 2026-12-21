using System.Text.Json;
using System.Text.Json.Serialization;
using TheCornerFC.Web.Data;

namespace TheCornerFC.Web.Site;

// The manager ranking ("managers", site_clubs.manager_table): each club's current manager by how
// far its Current Strength has moved since he took over, less how far the rest of its league
// moved over the same dates. One row per manager, its values in the order `fields` names them.
public sealed record ManagersDoc(
    string[] Fields, [property: JsonPropertyName("managers")] JsonElement[][] Rows,
    [property: JsonPropertyName("min_matches")] int MinMatches)
{
    public sealed record Manager(string Name, int Team, int? League, string Since, string? From, int Matches,
        int W, int D, int L, double Start, double Now, double Change, double? LeagueChange, double Adjusted);

    public IEnumerable<Manager> Managers()
    {
        int At(string f) => Array.IndexOf(Fields, f);
        int name = At("name"), team = At("team"), league = At("league"), since = At("since"), from = At("from"),
            matches = At("matches"), w = At("w"), d = At("d"), l = At("l"), start = At("start"), now = At("now"),
            change = At("change"), lc = At("league_change"), adjusted = At("adjusted");
        static int? Int(JsonElement e) => e.ValueKind == JsonValueKind.Number ? e.GetInt32() : null;
        static double? Num(JsonElement e) => e.ValueKind == JsonValueKind.Number ? e.GetDouble() : null;
        return Rows.Select(r => new Manager(r[name].GetString() ?? "", r[team].GetInt32(), Int(r[league]),
            r[since].GetString() ?? "", r[from].ValueKind == JsonValueKind.String ? r[from].GetString() : null, r[matches].GetInt32(),
            r[w].GetInt32(), r[d].GetInt32(), r[l].GetInt32(), r[start].GetDouble(), r[now].GetDouble(),
            r[change].GetDouble(), Num(r[lc]), r[adjusted].GetDouble()));
    }
}

public static class Managers
{
    public const string Path = "/managers";
    public static readonly string[] Sorts = ["adjusted", "rate"];
    const int Season = 38;

    public sealed record Row(int Place, string Name, int Team, string Club, int? League, string LeagueName,
        string Since, int Matches, string Record, int Start, int Now, int Adjusted, int PerSeason, string Tip);

    // The leagues the ranked managers' clubs are in, the most managers first: (id, name, count)
    public static List<(int Id, string Name, int Count)> Leagues(ManagersDoc doc, SiteDoc site) =>
        doc.Managers().Where(m => m.League is not null).GroupBy(m => m.League!.Value)
            .Select(g => (g.Key, site.LeagueName(g.Key), g.Count()))
            .OrderByDescending(x => x.Item3).ThenBy(x => x.Item2, StringComparer.Ordinal).ToList();

    // The table: one league's managers or everyone's, by the adjusted change (the ranking) or by it
    // per 38 matches. Place is the position in the list shown.
    public static List<Row> Rows(ManagersDoc doc, SiteDoc site, int? league, string sort)
    {
        var list = doc.Managers().Where(m => league is null || m.League == league);
        double Rate(ManagersDoc.Manager m) => m.Adjusted / m.Matches * Season;
        list = sort == "rate" ? list.OrderByDescending(Rate).ThenBy(m => m.Name, StringComparer.Ordinal)
            : list.OrderByDescending(m => m.Adjusted).ThenBy(m => m.Name, StringComparer.Ordinal);
        return list.Select((m, i) => new Row(i + 1, m.Name, m.Team, site.TeamName(m.Team), m.League,
            m.League is { } lg ? site.LeagueShort(lg) : "", ShortMonth(m.Since), m.Matches, $"{m.W}W {m.D}D {m.L}L",
            Js.RoundInt(m.Start), Js.RoundInt(m.Now), Js.RoundInt(m.Adjusted), Js.RoundInt(Rate(m)), Tip(m))).ToList();
    }

    // What the row's figure is made of, for its hover
    public static string Tip(ManagersDoc.Manager m)
    {
        var tip = $"In charge since {ShortMonth(m.Since)} · {m.W}W {m.D}D {m.L}L in {m.Matches} matches · Club strength {Js.RoundInt(m.Start)} → {Js.RoundInt(m.Now)} ({Signed(m.Change)})";
        if (m.LeagueChange is { } lc) tip += $" · Rest of the league {Signed(lc)}";
        if (m.From is { } from)
            tip += $" · Measured from {ShortMonth(from)}, once the club's rating had settled";
        return tip;
    }

    static string Signed(double v) => Js.RoundInt(v) is var n && n > 0 ? $"+{n}" : n < 0 ? $"−{-n}" : "0";

    static readonly string[] Months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    // "Jul 2024" for "2024-07-01"
    public static string ShortMonth(string day) =>
        day.Length >= 7 && int.TryParse(day[5..7], out var m) && m is >= 1 and <= 12 ? $"{Months[m - 1]} {day[..4]}" : day;
}
