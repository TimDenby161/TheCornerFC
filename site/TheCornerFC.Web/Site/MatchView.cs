using System.Globalization;
using System.Text.Json;
using TheCornerFC.Web.Data;
using Match = TheCornerFC.Web.Data.Match;

namespace TheCornerFC.Web.Site;

// A match's own page (owner's design, 2026-12-29): what it shows beside the card's own figures. Both
// line-ups on one pitch, the two sides compared, how our call did, and what comes next for each.
public static class MatchView
{
    // A man on the pitch. Picked: once the team is out, whether we had named him, and who we named instead
    public sealed record Man(int Id, string Name, string Role, string? Ability, bool? Picked, string? Instead);
    // Lines: nearest his own goal first. Hits: how many of the eleven that started we had named
    public sealed record Team(List<List<Man>> Lines, int? Hits, int Count);
    // Locked: they are for subscribers. Free: the round's match open to everyone
    public sealed record Teams(Team? Home, Team? Away, bool Locked = false, bool Free = false, bool Started = false);

    static readonly Dictionary<string, string> RoleNames = new()
    {
        ["GK"] = "Goalkeeper", ["CB"] = "Centre-back", ["LB"] = "Left-back", ["RB"] = "Right-back", ["LWB"] = "Left wing-back", ["RWB"] = "Right wing-back",
        ["DM"] = "Holding midfielder", ["CM"] = "Midfielder", ["LM"] = "Left midfielder", ["RM"] = "Right midfielder",
        ["AM"] = "Attacking midfielder", ["LW"] = "Left winger", ["RW"] = "Right winger", ["ST"] = "Striker",
    };
    static Man Of(int id, string name, string? role, double? rank, bool? picked = null, string? instead = null) =>
        new(id, ClubPage.ShortName(name), RoleNames.GetValueOrDefault(role ?? "", "Midfielder"), rank is { } r ? Js.RoundInt(r).ToString(CultureInfo.InvariantCulture) : null, picked,
            instead is null ? null : ClubPage.ShortName(instead));
    static Team? Of(PredictedLineups.Side s) =>
        s.Started is { Count: > 0 } st ? new(PredictedLineups.Lines(st).Select(l => l.Select(p => Of(p.Id, p.Name, p.Label, p.Rank, p.Predicted, p.Instead?.Name)).ToList()).ToList(), s.Hits, st.Count)
        : s.Xi is { Count: > 0 } xi ? new(PredictedLineups.Lines(xi).Select(l => l.Select(p => Of(p.Pid, p.Name, p.Role, p.Rank)).ToList()).ToList(), null, xi.Count)
        : null;

    static async Task<T?> Quiet<T>(Task<T> t)
    {
        try { return await t; }
        catch (Exception e) when (e is DatabaseException or HttpRequestException or TaskCanceledException or JsonException) { return default; }
    }

    // Whether this is the round's free match (site_free_xi), whose line-ups anyone may see
    public static async Task<bool> IsFree(Database db, Match m, DateTimeOffset now) =>
        m.League == BeatTheModel.League && m.Status == "NS" && DateTimeOffset.Parse(m.Kickoff, CultureInfo.InvariantCulture) > now
        && await Quiet(db.KeptAsk<PredictedLineups.FreeXi>("site_free_xi", new { }, TimeSpan.FromMinutes(10))) is { Fixture: { } f } && f == m.Id;

    // Both line-ups, as this visitor may see them. The database decides: a match to come asked for by
    // anyone who can't see it answers locked, and one it held paid fields back from is asked for only
    // when it is the round's free match.
    public static async Task<Teams> TeamsOf(Database db, SiteDoc site, Match m, Cards.View card, string? token, DateTimeOffset now)
    {
        if (!card.CanLineups) return new(null, null);
        if (m.Intl is > 0)
        {
            if (card.Lock is not null) return new(null, null, Locked: true);
            var why = await Quiet(db.AskAs<DetailAnswer?>(token, "site_match_detail", new { p_fixture = m.Id }));
            if (why?.Locked == true) return new(null, null, Locked: true);
            Team? Nation(int team) => why?.Why?.Xi?.GetValueOrDefault(team.ToString(CultureInfo.InvariantCulture)) is { Length: > 0 } rows
                ? Of(new PredictedLineups.Side(team, "", rows.Select(r => new Lineups.XiRow(r[0].GetInt32(), ClubData.PlayerName(r[1].GetString() ?? ""), r[2].GetString(), null)).ToList())) : null;
            return new(Nation(m.Home), Nation(m.Away));
        }
        var free = card.Lock is not null && await IsFree(db, m, now);
        if (card.Lock is not null && !free) return new(null, null, Locked: true);
        var answer = await Quiet(db.AskAs<PredictedLineups.Answer?>(token, "site_lineups", new { p_fixture = m.Id }));
        if (answer?.Locked == true) return new(null, null, Locked: true);
        var players = new Dictionary<int, Player>();
        if (PredictedLineups.Pids([answer]) is { Length: > 0 } pids
            && await Quiet(db.AskAs<PlayersAnswer?>(token, "site_players", new { p_ids = pids, p_limit = pids.Length })) is { } pa)
            foreach (var p in ClubData.Players(site, pa.Rows)) players[p.Id] = p;
        var x = PredictedLineups.Round([m], site, new Dictionary<int, PredictedLineups.Answer?> { [m.Id] = answer }, now, players)[0];
        // no stored prediction: the one the squad model gives for a match in this competition
        async Task<Team?> Side(PredictedLineups.Side s)
        {
            if (Of(s) is { } t) return t;
            if (x.Started || free) return null;
            return await Quiet(MatchEndpoints.SquadXi(db, token, s.Team, m.League)) is { Count: > 0 } xi ? Of(s with { Xi = xi }) : null;
        }
        var sides = await Task.WhenAll(Side(x.Home), Side(x.Away));
        return new(sides[0], sides[1], Free: free, Started: x.Home.Started is not null || x.Away.Started is not null);
    }

    // ---- the two sides compared, and what comes next, from the competition's file as anyone sees it
    // (one answer kept for every visitor; the places and points by May are free)
    public sealed record Compared(string Label, string Home, string Away, int Better, bool Form = false);
    public sealed record Next(int Id, int Team, string Home, string Away, string Kickoff, string? Chip);

    public static async Task<LeagueBase?> LeagueOf(Database db, Match m) =>
        m.Intl is > 0 ? null : await Quiet(LeagueBase.Load(db, m.League.ToString(CultureInfo.InvariantCulture), null));

    // Better: 1 home, -1 away, 0 neither
    public static List<Compared> SideBySide(LeagueBase? l, Match m, Cards.View card)
    {
        var rows = new List<Compared>();
        void Add(string label, double h, double a, Func<double, string> show, bool low = false) =>
            rows.Add(new(label, show(h), show(a), Math.Sign(low ? a - h : h - a)));
        string Whole(double v) => ((int)v).ToString(CultureInfo.InvariantCulture);
        TableRow? h = l?.Table.FirstOrDefault(r => r.Team == m.Home), a = l?.Table.FirstOrDefault(r => r.Team == m.Away);
        if (h is not null && a is not null && h.Group == a.Group)
        {
            if (h.Form is { Length: > 0 } hf && a.Form is { Length: > 0 } af) rows.Add(new("Last five, newest first", hf, af, 0, Form: true));
            if (h.Played is > 0 && a.Played is > 0)
            {
                Add("In the table", h.Rank, a.Rank, v => Markup.Ordinal((int)v), low: true);
                if (h.Points is { } hp && a.Points is { } ap) Add("Points so far", hp, ap, Whole);
            }
            var may = l!.Lg is { } lg ? LeagueFiles.Headline(lg) : [];
            if (may.FirstOrDefault(x => x.Team == m.Home) is { Left: > 0 } hm && may.FirstOrDefault(x => x.Team == m.Away) is { } am) Add("Points we expect by the end", hm.Points, am.Points, Whole);
        }
        if (card.Home.Rank is { } hr && card.Away.Rank is { } ar)
            Add("Strength", hr, ar, v => Score.Text(v, card.Intl ? Score.Nation : Score.Club));
        return rows;
    }

    // The next league match of each side after this one
    public static List<Next> After(LeagueBase? l, Match m, DateTimeOffset now)
    {
        if (l is null) return [];
        var from = DateTimeOffset.Parse(m.Kickoff, CultureInfo.InvariantCulture);
        if (now > from) from = now;
        var next = new List<Next>();
        foreach (var team in new[] { m.Home, m.Away })
        {
            var f = l.Fixtures.Where(x => (x.Home == team || x.Away == team) && x.Id != m.Id && x.Status == "NS" && DateTimeOffset.Parse(x.Kickoff, CultureInfo.InvariantCulture) > from)
                .MinBy(x => DateTimeOffset.Parse(x.Kickoff, CultureInfo.InvariantCulture));
            if (f is null || next.Any(n => n.Id == f.Id)) continue;
            string Name(int t) => FrontPage.Brief(l.Club(t));
            string? chip = null;
            if (f.PHome is { } ph && f.PDraw is { } pd)
            {
                var p = Cards.ShownProbs(ph, pd);
                chip = p[0] >= p[1] && p[0] >= p[2] ? $"{Name(f.Home)} {p[0]}%" : p[2] >= p[1] ? $"{Name(f.Away)} {p[2]}%" : $"Draw {p[1]}%";
            }
            next.Add(new(f.Id, team, Name(f.Home), Name(f.Away), f.Kickoff, chip));
        }
        return next;
    }

    // ---- words
    // Our call: the likeliest of home win, draw and away win
    public static int Call(int[] p) => Array.IndexOf(p, p.Max());
    public static int Outcome(int hg, int ag) => hg > ag ? 0 : hg == ag ? 1 : 2;
    public static (bool Right, string Title, string Text) Verdict(int[] p, int hg, int ag, string home, string away)
    {
        string For(int o) => o == 0 ? home : o == 2 ? away : "the draw";
        int call = Call(p), was = Outcome(hg, ag);
        return call == was
            ? (true, "We got this one right", $"We went for {For(call)}, and that’s how it ended.")
            : (false, "We got this one wrong", $"We went for {For(call)}. {(was == 1 ? "It ended a draw." : $"{For(was)} won.")}");
    }
    // What the bookmakers make it, beside ours. How it compares is said by the biggest gap
    public static string Bookmakers(int[] ours, int[] theirs, string home, string away)
    {
        var gap = ours.Select((v, i) => v - theirs[i]).ToArray();
        var line = $"The bookmakers make it {theirs[0]}, {theirs[1]} and {theirs[2]}";
        if (gap.Max(Math.Abs) <= 3) return line + ", so we almost agree.";
        var up = Array.IndexOf(gap, gap.Max());
        return line + $". We think {(up == 0 ? $"{home} have" : up == 2 ? $"{away} have" : "the draw has")} more of a chance than they do.";
    }
    public static string Hundred(int n, int was, string home, string away) => (was switch { 0 => $"{home} won {n} of our 100 goes", 1 => $"{n} of our 100 goes were draws", _ => $"{away} won {n} of our 100 goes" })
        + ", and this was one of them.";

    // ---- the players' fantasy figures, for the pitch and "Who scores": the browser asks, they are
    // never written into the page. For a Premier League match in the next round, to anyone who may
    // see its line-ups: a subscriber, or anyone when it is the round's free match.
    // Goals go out only as how likely each is beside the likeliest (100), not as a chance.
    public sealed record Likely(int Id, string Name, bool Home, int Of100);
    public static (Dictionary<int, int> Start, List<Likely> Scorers) Figures(List<WhoStarts.Row> rows, int home, int away)
    {
        // (two games in the round: the one against this opponent)
        var names = rows.Where(r => r.TeamId == home || r.TeamId == away).GroupBy(r => r.TeamId!.Value).ToDictionary(g => g.Key, g => g.First().Team);
        if (names.Count < 2) return ([], []);
        var here = rows.Where(r => r.Pid is not null && (r.TeamId == home && r.Home && r.Opponent == names[away] || r.TeamId == away && !r.Home && r.Opponent == names[home])).ToList();
        var start = new Dictionary<int, int>();
        foreach (var r in here) if (r.Start is { } s) start.TryAdd(r.Pid!.Value, Js.RoundInt(100 * s));
        var top = here.Where(r => r.Goals is > 0).OrderByDescending(r => r.Goals).Take(5).ToList();
        return (start, top.Select(r => new Likely(r.Pid!.Value, ClubPage.ShortName(r.Name), r.TeamId == home, Js.RoundInt(100 * r.Goals!.Value / top[0].Goals!.Value))).ToList());
    }

    public static void Map(WebApplication app)
    {
        app.MapGet("/match/{id}/figures", async (string id, HttpContext c, Database db, FantasyPointsCache cache, TimeProvider clock) =>
        {
            c.Response.Headers.CacheControl = "private, no-store";
            var none = Results.Json(new { ok = false }, Database.Json);
            var token = Visitor.Of(c).Token;
            if (await MatchEndpoints.Base(db, id, token) is not { } b) return Results.NotFound();
            var now = clock.GetUtcNow();
            if (b.M.League != BeatTheModel.League || b.M.Status != "NS" || DateTimeOffset.Parse(b.M.Kickoff, CultureInfo.InvariantCulture) <= now) return none;
            if (b.Paywall && !await IsFree(db, b.M, now)) return none;
            var (stamp, no) = await FantasyDoor.Open(c, db);
            if (no is not null) return none;
            try
            {
                var copy = await cache.For(stamp, () => db.SiteAskText("fantasy_points_doc", new { }, token));
                using var doc = JsonDocument.Parse(copy.Plain);
                if (!doc.RootElement.TryGetProperty("doc", out var d)) return none;
                var (start, scorers) = Figures(WhoStarts.Read(d).Rows, b.M.Home, b.M.Away);
                return Results.Json(new { ok = start.Count > 0, start, scorers }, Database.Json);
            }
            catch (Exception e) when (e is DatabaseException or HttpRequestException or TaskCanceledException or JsonException or KeyNotFoundException or InvalidOperationException) { return none; }
        });
    }
}
