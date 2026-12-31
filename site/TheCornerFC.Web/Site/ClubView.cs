using System.Globalization;
using System.Net;
using System.Text;
using Microsoft.AspNetCore.Html;
using TheCornerFC.Web.Data;

namespace TheCornerFC.Web.Site;

// What a club's pages draw (owner's design, 2026-12-29): the header in the club's colour, the race
// it is in, its squad by place on the pitch, and lines over the seasons.
public static class ClubView
{
    // How large the header writes a name (club.css): the longer it is the smaller, and never so large
    // that its longest word breaks on the narrowest phone
    public static string NameSize(string name) =>
        $"n{Math.Clamp(name.Split(' ', '-').Max(w => w.Length), 7, 18)}{(name.Length > 16 ? " longest" : name.Length > 10 ? " long" : "")}";

    // The header's colour: the shirt's, or its trim where the shirt is too light for white words,
    // darkened until they read
    public static string Fill(Shirt s)
    {
        // (a black or grey trim says nothing of the club: a coloured shirt is darkened instead)
        static int Colour(string h) { var c = new[] { 0, 2, 4 }.Select(i => Convert.ToInt32(h.Substring(i, 2), 16)).ToArray(); return c.Max() - c.Min(); }
        var hex = !s.Light ? s.Fill : KitsDoc.Contrast(s.Trim, "ffffff") >= 3 && (Colour(s.Trim) >= 50 || Colour(s.Fill) < 50) ? s.Trim : s.Fill;
        for (var less = 0; less < 240; less += 5)
        {
            var c = string.Concat(new[] { 0, 2, 4 }.Select(i => Math.Max(0, Convert.ToInt32(hex.Substring(i, 2), 16) - less).ToString("x2", CultureInfo.InvariantCulture)));
            if (KitsDoc.Contrast(c, "ffffff") >= 5.5) return c;
        }
        return "14523a";
    }

    // ---- The race a club is in: the clubs around it in the table we expect at the end, and what
    // they are playing for, from what the league's own table says each place brings
    public sealed record Runner(int Team, string Name, bool Me, int Points, int End);
    public sealed record Race(string Title, List<Runner> Clubs, int Top);
    const int Around = 5;
    public static Race? RaceOf(LeagueFile lg, int team, Func<int, string> name)
    {
        var table = LeagueFiles.TableRows(lg);
        var end = LeagueFiles.Headline(lg);
        if (end.FirstOrDefault(h => h.Team == team) is not { Left: > 0 } me) return null;
        var group = end.Where(h => h.Group == me.Group).OrderBy(h => h.Place).ToList();
        if (group.Count < 4) return null;
        var at = group.IndexOf(me);
        var take = at < 4 ? 4 : Around;
        var from = at < 4 ? 0 : Math.Max(0, Math.Min(at - 2, group.Count - take));
        var row = table.GroupBy(t => t.Team).ToDictionary(g => g.Key, g => g.First());
        var mine = row.GetValueOrDefault(team)?.Group;
        string Brings(int place) => table.FirstOrDefault(t => t.Group == mine && t.Rank == place)?.Description ?? "";
        bool Says(params string[] words) => Enumerable.Range(from + 1, take).Any(p => words.Any(w => Brings(p).Contains(w, StringComparison.OrdinalIgnoreCase)));
        var title = at < 4 ? "Title race" : Says("relegation") ? "Staying up" : Says("champions league", "europa", "conference league", "libertadores", "sudamericana") ? "Race for Europe"
            : Says("promotion") ? "Promotion race" : "The clubs around them";
        var clubs = group.Skip(from).Take(take).Select(h => new Runner(h.Team, name(h.Team), h.Team == team, row.GetValueOrDefault(h.Team)?.Points ?? 0, h.Points)).ToList();
        return new(title, clubs, Math.Max(1, (int)(clubs.Max(c => c.End) * 1.1)));
    }

    // ---- The squad by place. Share: his chance of starting there, only for those who may see it;
    // without it the names are in A to Z order, so the order gives nothing away either
    public sealed record Candidate(int Id, string Name, int? Share, int? Minutes);
    public sealed record Place(string Key, string Title, List<Candidate> Men);
    static readonly Dictionary<string, string> PlaceNames = new()
    {
        ["GK"] = "Goalkeeper", ["CB"] = "Centre-back", ["LB"] = "Left-back", ["RB"] = "Right-back", ["LWB"] = "Left wing-back", ["RWB"] = "Right wing-back",
        ["DM"] = "Holding midfield", ["CM"] = "Central midfield", ["LM"] = "Left midfield", ["RM"] = "Right midfield",
        ["AM"] = "Attacking midfield", ["LW"] = "Left wing", ["RW"] = "Right wing", ["ST"] = "Striker",
    };
    static readonly string[] Counts = ["", "", ", two places", ", three places", ", four places", ", five places"];
    public static string PlaceTitle(string role, int n) => PlaceNames.GetValueOrDefault(role, role) + Counts.ElementAtOrDefault(n);
    public static List<Place> Places(Depth.Result d, bool open) => d.Shown.Where(b => b.N > 0 && b.Ps.Count > 0).Select(b =>
    {
        var men = b.Ps.Select(x => (x.P, Share: Js.RoundInt(d.StartChance.GetValueOrDefault($"{b.Label}:{x.P.Id}")), Mins: (int)d.XMins.GetValueOrDefault($"{b.Label}:{x.P.Id}"))).Where(x => x.Share > 0);
        var list = open ? men.OrderByDescending(x => x.Share).Select(x => new Candidate(x.P.Id, ClubPage.ShortName(x.P.Name), x.Share, x.Mins))
            : men.Select(x => new Candidate(x.P.Id, ClubPage.ShortName(x.P.Name), null, null)).OrderBy(x => x.Name, StringComparer.Create(CultureInfo.GetCultureInfo("en-GB"), true));
        return new Place(b.Label, PlaceTitle(b.Label, b.N), list.ToList());
    }).Where(p => p.Men.Count > 0).ToList();

    // An eleven as lines on the pitch, attack at the top. (PredictedLineups.Lines has the keeper at
    // the top and the team playing down the page, its right on the watcher's left: turned round, both
    // ways change, so a right winger is on the right)
    public static List<List<Lineups.XiRow>> AttackFirst(IEnumerable<Lineups.XiRow> xi) => TurnRound(PredictedLineups.Lines(xi.ToList()));
    public static List<List<T>> TurnRound<T>(List<List<T>> lines) => lines.Select(l => l.AsEnumerable().Reverse().ToList()).Reverse().ToList();

    // ---- How often each shape was used, and how it went
    public static int Won(int w, int n) => n == 0 ? 0 : Js.RoundInt(100.0 * w / n);

    // One line over the seasons, each point with its value. A low point has its value under it.
    public static IHtmlContent Line(IReadOnlyList<(string Label, double Value)> points, int places, string unit, string what)
    {
        if (points.Count < 2) return HtmlString.Empty;
        const double W = 350, H = 160;
        double lo = points.Min(p => p.Value), hi = points.Max(p => p.Value), span = Math.Max(hi - lo, places > 0 ? 2 : 10);
        lo -= span * .3;
        string N(double v) => v.ToString("0.#", CultureInfo.InvariantCulture);
        string Text(double v) => Js.ToFixed(v, places) + unit;
        double X(int i) => 24 + i * (W - 48) / (points.Count - 1);
        double Y(double v) => 22 + (hi - v) * (H - 48) / Math.Max(hi - lo, span);
        var line = string.Join(' ', points.Select((p, i) => $"{N(X(i))},{N(Y(p.Value))}"));
        var every = Math.Max(1, (int)Math.Ceiling(points.Count / 7.0));
        var s = new StringBuilder($"<svg class=\"cb-line\" viewBox=\"0 0 {W} {H}\" role=\"img\" aria-label=\"{WebUtility.HtmlEncode($"{what}: {string.Join(", ", points.Select(p => $"{p.Label} {Text(p.Value)}"))}")}\">");
        s.Append($"<polygon points=\"{N(X(0))},{H - 22} {line} {N(X(points.Count - 1))},{H - 22}\"/><polyline points=\"{line}\"/>");
        for (var i = 0; i < points.Count; i++)
        {
            var under = i == 0 ? points[1].Value > points[0].Value : i < points.Count - 1 && points[i].Value < points[i - 1].Value;
            s.Append($"<circle cx=\"{N(X(i))}\" cy=\"{N(Y(points[i].Value))}\" r=\"3.2\"/>");
            if ((points.Count - 1 - i) % every != 0) continue;
            s.Append($"<text class=\"v\" x=\"{N(X(i))}\" y=\"{N(Y(points[i].Value) + (under ? 17 : -9))}\">{Text(points[i].Value)}</text><text x=\"{N(X(i))}\" y=\"{H - 6}\">{WebUtility.HtmlEncode(points[i].Label)}</text>");
        }
        return new HtmlString(s.Append("</svg>").ToString());
    }
    public static List<(string, double)> SeasonLine(List<ClubPage.Season> newestFirst, Func<ClubPage.Season, double> of) =>
        Enumerable.Reverse(newestFirst).Select((s, i) => (i == newestFirst.Count - 1 ? "Now" : s.Label, of(s))).ToList();
}
