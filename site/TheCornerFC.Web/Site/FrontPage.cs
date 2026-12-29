using System.Globalization;
using TheCornerFC.Web.Data;

namespace TheCornerFC.Web.Site;

// Home's own sums (owner's design, 2026-12-29): the team standing on the pitch, how its predicted
// line-ups have done, and the match to call. Everything shown is the round's free match, a played
// match, or the public chances: nothing of a subscriber's.
public static class FrontPage
{
    // A player on the pitch: metres across (left is minus) and up it, his Ability, and once the
    // team is out whether we had missed him
    public sealed record Stand(int Id, string Name, int X, int Z, string? Ability, bool Missed);
    public sealed record Team(int Id, string Name, List<Stand> Players, string Say, string Href);

    // how far up the pitch each line stands (keeper first), by how many lines there are: near enough
    // even on the screen, where the far ones are closer together
    static readonly Dictionary<int, int[]> Depths = new()
    {
        [3] = [95, 60, 24], [4] = [95, 67, 43, 21], [5] = [95, 67, 46, 32, 17], [6] = [95, 70, 55, 42, 29, 16],
    };

    // The places for lines of so many players. Four or five in a line bow, so a name never runs into
    // the next man's
    public static List<List<(int X, int Z)>> Places(IReadOnlyList<int> lines)
    {
        var depths = Depths[Math.Clamp(lines.Count, 3, 6)];
        return lines.Select((n, li) =>
        {
            var z = depths[Math.Min(li, depths.Length - 1)];
            var most = 0.25 * (z + 52);     // the widest a phone shows at that depth
            double[] across = n switch { 1 => [0], 2 => [-.36, .36], 3 => [-.8, 0, .8], 4 => [-.92, -.33, .33, .92], _ => [-.98, -.5, 0, .5, .98] };
            int[] bow = n switch { 4 => [-4, 4, 4, -4], 5 => [-7, 2, 8, 2, -7], _ => new int[n] };
            return across.Take(n).Select((x, i) => ((int)Math.Round(x * most), Math.Max(14, z + (z < 40 ? bow[i] / 2 : bow[i])))).ToList();
        }).ToList();
    }

    static List<Stand> On<T>(List<List<T>> lines, Func<T, (int Id, string Name, string? Ability, bool Missed)> of)
    {
        var at = Places(lines.Select(l => l.Count).ToList());
        return lines.SelectMany((l, i) => l.Take(5).Select((p, j) => of(p) is var x ? new Stand(x.Id, ClubPage.ShortName(x.Name), at[i][j].X, at[i][j].Z, x.Ability, x.Missed) : null!)).ToList();
    }

    // the clubs whose full names don't fit a button on a phone
    public static string Brief(string club) => club switch
    {
        "Manchester City" => "Man City", "Manchester United" => "Man Utd", "Nottingham Forest" => "Nott’m Forest", _ => club,
    };

    // "tonight", "today", "tomorrow", "on Saturday"
    public static string When(DateTimeOffset kickoff, DateTimeOffset now, string tz)
    {
        var day = Matchday.LocalDay(kickoff, tz);
        if (day == Matchday.LocalDay(now, tz)) return int.Parse(Times.Show(kickoff, tz, "time").Split(':')[0], CultureInfo.InvariantCulture) >= 17 ? "tonight" : "today";
        if (day == Matchday.LocalDay(now.AddDays(1), tz)) return "tomorrow";
        return "on " + DateOnly.Parse(day, CultureInfo.InvariantCulture).DayOfWeek;
    }

    static string Of(string name) => name + (name.EndsWith('s') ? "’" : "’s");
    static double Strength(PredictedLineups.Side s) => s.Xi is { Count: > 0 } xi ? xi.Average(p => p.Rank ?? 0) : 0;
    // team sheets come out about 75 minutes before kick-off; from then on we don't say it isn't out
    static readonly TimeSpan SheetsOut = TimeSpan.FromMinutes(80);

    // The round's free match: whichever side's eleven is rated higher
    public static Team? Of(PredictedLineups.MatchXi? m, DateTimeOffset now, string tz)
    {
        if (m is null || m.Started || m.Home.Xi is not { Count: 11 } || m.Away.Xi is not { Count: 11 }) return null;
        var side = Strength(m.Away) > Strength(m.Home) ? m.Away : m.Home;
        var kickoff = DateTimeOffset.Parse(m.Kickoff, CultureInfo.InvariantCulture);
        var say = $"{Of(Brief(side.Name))} team {When(kickoff, now, tz)}, as we predict it." + (kickoff - now > SheetsOut ? " They haven’t announced it yet." : "");
        return new(side.Team, Brief(side.Name), On(PredictedLineups.Lines(side.Xi!), p => (p.Pid, p.Name, p.Rank is { } r ? Js.RoundInt(r).ToString(CultureInfo.InvariantCulture) : null, false)),
            say, $"{PredictedLineups.Path}?m={m.Id}");
    }

    // No free match to come: the last one we can show marked, with how many we got (never a line-up
    // reconstructed afterwards: we say we named it before the team was out)
    public static Team? Of(Home.XiSlide? x) =>
        x is not { Note: "", Team: { } id, TeamName: { } name, Xi: { Count: 11 } xi } ? null
            : new(id, name, On(PredictedLineups.Lines(xi), p => (p.Id, p.Name, (string?)null, p.Predicted == false)),
                $"{x.What.Replace(" · ", ", ")}. We named {x.Hits} of the {x.Of} before the team was out.", "/lineups");

    // The last Premier League line-up marked, whatever the score: the latest kick-off, and of its two
    // sides the home one. Missed: the starters we didn't name
    public sealed record Marked(string Club, string Kickoff, int Correct, List<string> Missed);
    public static Marked? Latest(LiveDoc? d, SiteDoc site, DateTimeOffset now)
    {
        if (d is null || d.Available == false) return null;
        var r = LineupRecord.LiveRows(d).Where(x => x.League == BeatTheModel.League && x.Time <= now)
            .OrderByDescending(x => x.Time).ThenByDescending(x => x.Home).FirstOrDefault();
        return r is null ? null : new(Brief(site.TeamName(r.Team)), r.Kickoff, r.Correct,
            r.Missed.Select(p => d.Players?.GetValueOrDefault(p.ToString(CultureInfo.InvariantCulture))).Where(n => n is not null).Select(n => ClubPage.ShortName(ClubData.PlayerName(n!))).ToList());
    }
    // the record is shown while it helps: at least this many of eleven
    public const double Worth = 8;

    // The match to call: the free one, else the round's next with the model's chances
    public sealed record Call(int Id, int Home, int Away, string HomeName, string AwayName, string Kickoff, int H, int D, int A)
    {
        public (string Pick, int Pct) Model => H >= D && H >= A ? ("home", H) : A >= D ? ("away", A) : ("draw", D);
    }
    public static Call? ToCall(IEnumerable<Match> round, int? free, SiteDoc site, DateTimeOffset now)
    {
        var open = round.Where(m => m.Status == "NS" && m.PHome is not null && m.PDraw is not null
            && DateTimeOffset.TryParse(m.Kickoff, CultureInfo.InvariantCulture, DateTimeStyles.None, out var k) && k > now)
            .OrderBy(m => m.Kickoff, StringComparer.Ordinal).ThenBy(m => m.Id).ToList();
        var m = open.FirstOrDefault(x => x.Id == free) ?? open.FirstOrDefault();
        if (m is null) return null;
        var p = Cards.ShownProbs(m.PHome!.Value, m.PDraw!.Value);
        return new(m.Id, m.Home, m.Away, site.TeamName(m.Home), site.TeamName(m.Away), m.Kickoff, p[0], p[1], p[2]);
    }
}
