using System.Text.Json;
using System.Text.Json.Serialization;
using TheCornerFC.Web.Data;

namespace TheCornerFC.Web.Site;

// The manager ranking ("managers", site_clubs.manager_table): each club's current manager by his
// career rating (every spell we can rate, scored by how strong the club was while he ran it plus
// its league-adjusted move, counting less the nearer the club is to the top), and by how far his current club's Current Strength has moved
// since he took over, less how far the rest of its league moved. One row per manager, its values
// in the order `fields` names them. A doc from before the career figures reads them as missing.
public sealed record ManagersDoc(
    string[] Fields, [property: JsonPropertyName("managers")] JsonElement[][] Rows,
    [property: JsonPropertyName("min_matches")] int MinMatches,
    [property: JsonPropertyName("kits")] Dictionary<string, string?[]>? Kits = null)
{
    // A team's kit, [shirt, number], for its chip (KitsDoc.For)
    // a club's kit from team_colors, else a national team's colours by its name (NationKits)
    public string[]? Kit(int team, string? name = null) => KitsDoc.For(Kits, team) ?? NationKits.For(name);

    // one job: To null while he is still there; Level, Lift and Score null when we can't rate it
    public sealed record Spell(int Team, string? Club, string From, string? To, int? Matches, double? Level, double? Lift, double? Score);

    public sealed record Manager(int Coach, string Name, int Team, int? League, string Since, string? From, int Matches,
        int W, int D, int L, double? Start, double? Now, double? Change, double? LeagueChange, double? Adjusted,
        double? Rating, double? Level, int RatedMatches, List<Spell> Spells, string Status = "club", string? Last = null, string? Nation = null);

    public IEnumerable<Manager> Managers()
    {
        int At(string f) => Array.IndexOf(Fields, f);
        int coach = At("coach"), name = At("name"), team = At("team"), league = At("league"), since = At("since"), from = At("from"),
            matches = At("matches"), w = At("w"), d = At("d"), l = At("l"), start = At("start"), now = At("now"),
            change = At("change"), lc = At("league_change"), adjusted = At("adjusted"),
            rating = At("rating"), level = At("level"), rated = At("rated_matches"), spells = At("spells"),
            status = At("status"), last = At("last"), nation = At("nation");
        static JsonElement Get(JsonElement[] r, int i) => i >= 0 && i < r.Length ? r[i] : default;
        static int? Int(JsonElement e) => e.ValueKind == JsonValueKind.Number ? e.GetInt32() : null;
        static double? Num(JsonElement e) => e.ValueKind == JsonValueKind.Number ? e.GetDouble() : null;
        static string? Str(JsonElement e) => e.ValueKind == JsonValueKind.String ? e.GetString() : null;
        static List<Spell> Spells(JsonElement e) => e.ValueKind != JsonValueKind.Array ? [] :
            e.EnumerateArray().Where(s => s.ValueKind == JsonValueKind.Array && s.GetArrayLength() >= 8)
                .Select(s => new Spell(s[0].GetInt32(), Str(s[1]), Str(s[2]) ?? "", Str(s[3]), Int(s[4]), Num(s[5]), Num(s[6]), Num(s[7])))
                .ToList();
        return Rows.Select(r => new Manager(Int(Get(r, coach)) ?? 0, Str(Get(r, name)) ?? "", Get(r, team).GetInt32(), Int(Get(r, league)),
            Str(Get(r, since)) ?? "", Str(Get(r, from)), Int(Get(r, matches)) ?? 0,
            Int(Get(r, w)) ?? 0, Int(Get(r, d)) ?? 0, Int(Get(r, l)) ?? 0, Num(Get(r, start)), Num(Get(r, now)),
            Num(Get(r, change)), Num(Get(r, lc)), Num(Get(r, adjusted)),
            Num(Get(r, rating)), Num(Get(r, level)), Int(Get(r, rated)) ?? 0, Spells(Get(r, spells)),
            Str(Get(r, status)) ?? "club", Str(Get(r, last)), Str(Get(r, nation))));
    }
}

public static class Managers
{
    public const string Path = "/managers";
    // rating: the career rating (the ranking); gain: how far he has moved every club he has run,
    // added up; adjusted: the move at his current club
    public static readonly string[] Sorts = ["rating", "gain", "adjusted"];
    // who is listed: everyone, club managers, national team managers, or those out of work
    public static readonly (string Key, string Label)[] Whos = [("", "Everyone"), ("club", "Club managers"),
        ("national", "National teams"), ("free", "Out of work")];
    public sealed record Row(int Place, int Coach, string Name, int Team, string Club, int? League, string LeagueName,
        string Since, int Matches, string Record, int? Rating, int RatingTier, Strength? ClubStrength, int? Gain, string Tip, string GainTip,
        string Status = "club", string TeamHref = "", string Meta = "", string? Nation = null, string? NationFlag = null, int? ClubGain = null);

    public sealed record CareerRow(int Team, string Club, string Dates, string Matches, int? Level, int LevelTier, int? Lift,
        int? Score, int ScoreTier, bool Current);

    // The leagues the ranked managers' clubs are in, the most managers first: (id, name, count)
    public static List<(int Id, string Name, int Count)> Leagues(ManagersDoc doc, SiteDoc site) =>
        doc.Managers().Where(m => m.League is not null).GroupBy(m => m.League!.Value)
            .Select(g => (g.Key, site.LeagueName(g.Key), g.Count()))
            .OrderByDescending(x => x.Item3).ThenBy(x => x.Item2, StringComparer.Ordinal).ToList();

    // Career +/-: how far he moved each club he has run, less its league's own move, added up
    // over every spell with one, however short (null when there is none). Each spell is rounded
    // first, as its hover line shows it, so the total is the sum of the lines.
    public static double? Gain(ManagersDoc.Manager m)
    {
        var lifts = m.Spells.Select(s => s.Lift).OfType<double>().ToList();
        return lifts.Count > 0 ? lifts.Sum(l => (double)Js.RoundInt(l)) : null;
    }

    public sealed record Strength(double Start, double Now)
    {
        public double Change => Math.Round(Now - Start, 1);
        public override string ToString() => $"{Start} → {Now}";
    }

    // Keep tenths if rounding would turn a gain or loss into a draw.
    // Club +/-: his current spell's line in his career (the publisher writes it as adjusted), rounded
    // as Career +/- rounds each line, so a manager who has run one club reads the same in both.
    // A doc from before adjusted existed falls back to the raw change.
    public static double? ClubGain(ManagersDoc.Manager m) =>
        m.Status == "free" ? null : m.Adjusted is { } a ? Js.RoundInt(a) : ClubStrength(m)?.Change;

    static Strength? ClubStrength(ManagersDoc.Manager m)
    {
        if (m.Start is not { } start || m.Now is not { } now) return null;
        int before = Js.RoundInt(start), after = Js.RoundInt(now);
        return before == after && start != now ? new(start, now) : new(before, after);
    }

    // The table: one league's managers or everyone's, by career rating (the ranking), by his
    // career +/-, or by the move at his current club. A manager without the sort's figure goes
    // last (too few matches at his current club, or a doc from before career ratings). Place is
    // the position in the list shown. `tier` colours a rating as the Clubs page colours a club's
    // Current Strength (the same scale): green the top 5% of clubs, amber 20%, orange half.
    public static List<Row> Rows(ManagersDoc doc, SiteDoc site, IReadOnlyCollection<int>? leagues, string sort, string who = "", Func<double, int>? tier = null)
    {
        tier ??= _ => 0;
        var list = doc.Managers().Where(m => (leagues is null || m.League is int id && leagues.Contains(id)) && (who == "" || m.Status == who)).ToList();
        if (sort == "rating" && list.All(m => m.Rating is null)) sort = "adjusted";   // a doc from before career ratings
        Func<ManagersDoc.Manager, double?> key = sort switch { "adjusted" => ClubGain, "gain" => Gain, _ => m => m.Rating };
        var sorted = list.OrderBy(m => key(m) is null).ThenByDescending(m => key(m) ?? 0).ThenBy(m => m.Name, StringComparer.Ordinal);
        static int? R(double? v) => v is { } x ? Js.RoundInt(x) : null;
        return sorted.Select((m, i) => new Row(i + 1, m.Coach, m.Name, m.Team, TeamName(m, site), m.League,
            m.League is { } lg ? site.LeagueShort(lg) : "", ShortMonth(m.Since), m.Matches, $"{m.W}W {m.D}D {m.L}L",
            R(m.Rating), m.Rating is { } rt ? tier(rt) : 0, ClubStrength(m), R(Gain(m)), Tip(m), GainTip(m, site), m.Status,
            TeamHref(site, m.Team, m.Status == "national" || site.NationPages?.ContainsKey(m.Team.ToString()) == true, TeamName(m, site)),
            Meta(m, site), Nation(m) is { } n ? ClubTable.CountryDisplay(n) : null, NationFlag(Nation(m)), R(ClubGain(m)))).ToList();
    }

    sealed record KeptNation(int id, string name, string nation);
    // The nationalities the feed leaves out, by coach id (web/src/lib/managerNations.json;
    // scripts/manager_nations.py lists who still needs one)
    static readonly Dictionary<int, string> KeptNations = LoadNations();
    static Dictionary<int, string> LoadNations()
    {
        using var s = typeof(Managers).Assembly.GetManifestResourceStream("managerNations.json") ?? throw new InvalidOperationException("managerNations.json is not built in");
        return System.Text.Json.JsonSerializer.Deserialize<KeptNation[]>(s)!.ToDictionary(m => m.id, m => m.nation);
    }

    // His nationality: the feed's, else the one kept here
    static string? Nation(ManagersDoc.Manager m) => m.Nation is { Length: > 0 } n ? n : KeptNations.GetValueOrDefault(m.Coach);

    // His nationality's flag code (flagcdn), null where there is none
    static string? NationFlag(string? nat) => nat is { Length: > 0 }
        ? Names.FlagCodes.GetValueOrDefault(ClubTable.CountryDisplay(nat)) ?? Names.FlagCodes.GetValueOrDefault(nat) : null;

    // His team's name: a club from the site's list, else the name his spell there carries
    static string TeamName(ManagersDoc.Manager m, SiteDoc site) =>
        site.Teams.GetValueOrDefault(m.Team.ToString()) ?? m.Spells.FirstOrDefault(s => s.Team == m.Team)?.Club ?? site.TeamName(m.Team);

    // A club's page, or a national team's
    public static string TeamHref(SiteDoc site, int team, bool nation, string name) =>
        nation ? Menu.PageHref("nation", site.NationPages?.GetValueOrDefault(team.ToString()) ?? name) : Menu.PageHref("club", team.ToString());

    // The hover on his badge: his team and its league or "National team"; on an out-of-work
    // manager's name, when he left. Nothing is written beside the name: the badge says the club.
    public static string Meta(ManagersDoc.Manager m, SiteDoc site) => m.Status switch
    {
        "national" => $"{TeamName(m, site)} · National team",
        "free" => m.Last is { } last ? $"Out of work since {ShortMonth(last)}" : "Out of work",
        _ => m.League is { } lg ? $"{TeamName(m, site)} · {site.LeagueName(lg)}" : TeamName(m, site),
    };

    static string SpellDates(ManagersDoc.Spell s) =>
        $"{ShortMonth(s.From)} – {(s.To is { } to ? ShortMonth(to) : "now")}";

    static string GainTip(ManagersDoc.Manager m, SiteDoc site)
    {
        if (m.Spells.Count == 0) return "No career history available.";
        var lines = m.Spells.Select(s =>
        {
            var change = s.Lift is { } lift ? Signed(lift) : "no data";
            return $"{s.Club ?? site.TeamName(s.Team)} ({SpellDates(s)})  {change}";
        });
        return "Career +/- by club, adjusted for league movement\n" + string.Join("\n", lines);
    }

    // One manager's career, newest first, or null when he isn't in the doc
    public static (ManagersDoc.Manager Manager, List<CareerRow> Rows)? Career(ManagersDoc doc, SiteDoc site, int coach,
        Func<double, int>? tier = null)
    {
        tier ??= _ => 0;
        var m = doc.Managers().FirstOrDefault(x => x.Coach == coach && coach != 0);
        if (m is null) return null;
        static int? R(double? v) => v is { } x ? Js.RoundInt(x) : null;
        var rows = m.Spells.Select(s => new CareerRow(s.Team, s.Club ?? site.TeamName(s.Team),
            SpellDates(s),
            s.Matches is { } n ? n.ToString() : "", R(s.Level), s.Level is { } lv ? tier(lv) : 0, R(s.Lift),
            R(s.Score), s.Score is { } sc ? tier(sc) : 0, s.To is null)).ToList();
        return (m, rows);
    }

    // What the row's figures are made of, for its hover
    public static string Tip(ManagersDoc.Manager m)
    {
        var tip = m.Status == "free"
            ? $"Out of work since {ShortMonth(m.Last ?? "")} · after a year out his rating loses a tenth a year until he has a job"
            : $"In charge since {ShortMonth(m.Since)} · {m.W}W {m.D}D {m.L}L in {m.Matches} matches";
        if (ClubStrength(m) is { } strength)
            tip += $" · Club strength {strength} ({strength.Change:+0.#;−0.#;0})";
        if (m.LeagueChange is { } lc)
        {
            tip += $" · Clubs that started at its level {Signed(lc)}";
            if (ClubGain(m) is { } g) tip += $" · Club +/- {Signed(g)}";
        }
        if (m.From is { } from)
            tip += $" · Measured from {ShortMonth(from)}, once the club's rating had settled";
        if (m.Rating is not null && m.Level is { } level)
        {
            var clubs = m.Spells.Count(s => s.Score is not null);
            tip += $" · Career: {m.RatedMatches} rated matches at {clubs} {(clubs == 1 ? "club" : "clubs")}, average club strength {Js.RoundInt(level)}";
            if (Gain(m) is { } gain) tip += $", {Signed(gain)} added to his clubs in all";
        }
        return tip;
    }

    public static string Signed(double v) => Js.RoundInt(v) is var n && n > 0 ? $"+{n}" : n < 0 ? $"−{-n}" : "0";

    static readonly string[] Months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    // "Jul 2024" for "2024-07-01"
    public static string ShortMonth(string day) =>
        day.Length >= 7 && int.TryParse(day[5..7], out var m) && m is >= 1 and <= 12 ? $"{Months[m - 1]} {day[..4]}" : day;
}
