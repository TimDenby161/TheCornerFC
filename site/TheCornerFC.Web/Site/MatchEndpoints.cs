using System.Text.Json;
using System.Text.RegularExpressions;
using TheCornerFC.Web.Data;
using Match = TheCornerFC.Web.Data.Match;

namespace TheCornerFC.Web.Site;

// What a match card asks for as it is opened or comes into view (web/src/routes/(app)/match/[id]):
// its line-ups, its model detail and both clubs' expected squads, as JSON for the card's React part.
public static partial class MatchEndpoints
{
    sealed record LineupsAnswer(bool? Locked, Dictionary<string, JsonElement[][]>? Xi, Dictionary<string, JsonElement[][]>? Actual, Dictionary<string, JsonElement[][]>? Prematch,
        Dictionary<string, double?>? Ability = null);

    // One match by its id, as this visitor may see it (`Paywall`: the database held paid fields back)
    internal static async Task<(SiteDoc Site, Match M, bool Paywall)?> Base(Database db, string param, string? token)
    {
        if (!IdRe().IsMatch(param)) return null;
        var site = await db.KeptDoc<SiteDoc>("site");
        var answer = await db.AskAs<MatchesAnswer>(token, "site_matches", new { p_ids = new[] { long.Parse(param) } });
        var m = ClubData.MatchRows(site, answer).FirstOrDefault();
        return m is null ? null : (site, m, answer.Paywall == true);
    }
    static async Task<DetailAnswer?> Why(Database db, int id, string? token)
    {
        try { return await db.AskAs<DetailAnswer?>(token, "site_match_detail", new { p_fixture = id }); }
        catch (Exception e) when (e is DatabaseException or HttpRequestException or TaskCanceledException or JsonException) { return null; }
    }
    static bool IsFinished(Match m) => ClubData.Finished.Contains(m.Status) && m.Hg is not null;
    static IResult Json(object? o) => Results.Json(o, Database.Json);

    // The match shown as an example of what subscribers get: the newest finished one that had a
    // prediction. A match that has kicked off is whole for everyone, so its page shows a visitor the
    // projected score, the line-ups and the model's detail that are held back before kick-off.
    public const int ExampleLeague = 39; // the Premier League
    public static Match? Example(IEnumerable<Match> matches) =>
        matches.Where(m => IsFinished(m) && m.PHome is not null && m.PDraw is not null)
            .OrderByDescending(m => DateTimeOffset.Parse(m.Kickoff)).ThenBy(m => m.Id).FirstOrDefault();

    public static void Map(WebApplication app)
    {
        // "See an example", on a locked match card and in the Subscribe box: on to the example
        // match's own page. For a visitor who isn't signed in the answer asked for is the one the
        // Premier League's round view keeps, so this adds no more than that page does (one a minute);
        // a signed-in visitor's is asked as them. With no match to show, or the database not
        // answering: the matches.
        app.MapGet("/match/example", async (HttpContext c, Database db) =>
        {
            var token = Visitor.Of(c).Token;
            c.Response.Headers.CacheControl = token is not null ? "private, no-store" : "public, max-age=60";
            c.Response.Headers["X-Robots-Tag"] = "noindex";
            Match? m = null;
            try
            {
                var site = await db.KeptDoc<SiteDoc>("site");
                m = Example(ClubData.MatchRows(site, await db.AskAs<MatchesAnswer>(token, "site_matches", new { p_leagues = new[] { ExampleLeague } })));
            }
            catch (Exception e) when (e is DatabaseException or HttpRequestException or TaskCanceledException or JsonException) { }
            return Results.Redirect(m is null ? "/matches" : $"/match/{m.Id}?example=1");
        });

        // A match's model detail, asked for when its card's "Model detail" is opened
        app.MapGet("/match/{id}/detail", async (string id, HttpContext c, Database db) =>
        {
            var token = Visitor.Of(c).Token;
            if (await Base(db, id, token) is not { } b) return Results.NotFound();
            var row = await Why(db, b.M.Id, token);
            c.Response.Headers.CacheControl = token is not null ? "private, no-store" : "public, max-age=60";
            if (row?.Locked == true) return Json(new { locked = true });
            return Json(MatchDetail.Of(b.M, row?.Why, row?.Why is null ? null : row.Model, b.Site.TeamName(b.M.Home), b.Site.TeamName(b.M.Away)));
        });

        // Both clubs' expected squads for an upcoming match (their attack, defence and overall
        // rating, from expected minutes), asked for when its card comes into view. They rest on the
        // players' ranks, so a visitor the database sends cut-down data gets none.
        app.MapGet("/match/{id}/squads", async (string id, HttpContext c, Database db) =>
        {
            var token = Visitor.Of(c).Token;
            if (await Base(db, id, token) is not { } b) return Results.NotFound();
            c.Response.Headers.CacheControl = "private, no-store";
            var m = b.M;
            var upcoming = !IsFinished(m) && !ClubData.Live.Contains(m.Status) && !ClubData.NoGame.Contains(m.Status);
            if (!upcoming || m.Intl is > 0 || b.Paywall) return Json(null);
            async Task<object?> Side(int team, double? recent)
            {
                var club = await ClubBase.Load(db, team.ToString());
                if (club is null) return null;
                var sq = await club.SquadFor(db, token, m.League);
                var s = sq.Paywall ? null : Depth.SquadStrength(sq.Depth);
                if (s is not { Attack: { } att, Defence: { } dfn }) return null;
                var now = Js.RoundInt(s.Overall);
                int? then = recent is { } r ? Js.RoundInt(r) : null;
                return new { attack = Js.RoundInt(att), defence = Js.RoundInt(dfn), strength = now, recent = then,
                    trend = then is not { } t ? "" : now > t ? "good" : now < t ? "bad" : "same" };
            }
            var sides = await Task.WhenAll(Side(m.Home, m.HomeRecentXi), Side(m.Away, m.AwayRecentXi));
            return Json(sides[0] is not null && sides[1] is not null ? new { home = sides[0], away = sides[1] } : null);
        });

        // One match's line-ups by team (site_lineups): predicted, as started, and as predicted
        // before the team sheet. Not kept between openings: a line-up can change before kick-off.
        app.MapGet("/match/{id}/lineups", async (string id, HttpContext c, Database db) =>
        {
            var visitor = Visitor.Of(c);
            var token = visitor.Token;
            if (await Base(db, id, token) is not { } b) return Results.NotFound();
            c.Response.Headers.CacheControl = "private, no-store";
            return Json(await Lineups(db, b.Site, b.M, b.Paywall, token, visitor.Owner));
        });
    }

    // A match to come: the model's predicted XI for each side as stored (predicted_lineups), each
    // starter with his rank in the position he is picked in, as his own page has it, not the rank
    // over his recent matches the stored line-up carries: one read for both elevens
    static async Task<Dictionary<string, List<Lineups.XiRow>>> WithSlotRanks(Database db, SiteDoc site, string? token, Dictionary<string, JsonElement[][]>? xi, Dictionary<string, double?>? free)
    {
        var exact = (xi ?? []).ToDictionary(kv => kv.Key, kv => kv.Value.Select(Site.Lineups.ReadRow).ToList());
        var players = await PlayersOf(db, site, token, exact.Values.SelectMany(rows => rows.Select(r => r.Pid)));
        return exact.ToDictionary(kv => kv.Key, kv => Site.Lineups.WithSlotRank(kv.Value, players, free));
    }

    // The players named, as this visitor may see them: one read
    static async Task<Dictionary<int, Player>> PlayersOf(Database db, SiteDoc site, string? token, IEnumerable<int> pids)
    {
        var ids = pids.Distinct().ToArray();
        PlayersAnswer? answer = null;
        if (ids.Length > 0)
            try { answer = await db.AskAs<PlayersAnswer>(token, "site_players", new { p_ids = ids, p_limit = ids.Length }); }
            catch (Exception e) when (e is DatabaseException or HttpRequestException or TaskCanceledException or JsonException) { }
        var players = new Dictionary<int, Player>();
        foreach (var p in ClubData.Players(site, answer?.Rows ?? [])) players[p.Id] = p;
        return players;
    }

    // An eleven for the smaller pitch Predicted line-ups draws (owner 2026-12-14: a match's line-ups
    // drawn the same way there): each starter's Ability, his name, and his chance of starting or,
    // for a finished match, whether the model named him and its pick instead (the browser puts them
    // in the formation's rows, XiStarts.tsx)
    static object SmallJson(List<Lineups.Starter> xi) => xi.Select(s => new
    {
        id = s.Id, name = s.Name, role = s.Label, rank = s.Rank, predicted = s.Predicted,
        instead = s.Instead is { } i ? new { id = i.Id, name = i.Name, rank = i.Rank } : null,
        pct = s.Chance is { } c ? Js.RoundInt(c) : (int?)null,
    }).ToList();

    // The model's predicted XI for one side of a match to come (the club XI tab, T-082: the XI the
    // match's line-up panel shows and its after-match marks score), or null when none is stored or
    // it is locked for this visitor
    public static async Task<List<Lineups.Starter>?> ModelXi(Database db, SiteDoc site, string? token, int fixture, int team)
    {
        LineupsAnswer? fx;
        try { fx = await db.AskAs<LineupsAnswer?>(token, "site_lineups", new { p_fixture = fixture }); }
        catch (Exception e) when (e is DatabaseException or HttpRequestException or TaskCanceledException or JsonException) { return null; }
        if (fx is null || fx.Locked == true || fx.Xi?.GetValueOrDefault(team.ToString()) is not { Length: > 0 } rows) return null;
        var side = (await WithSlotRanks(db, site, token, new() { [team.ToString()] = rows }, fx.Ability))[team.ToString()];
        return side.Select(r => new Lineups.Starter(r.Pid, r.Name, r.Role is { Length: > 0 } role ? role : "CM", r.Rank, Trend: r.Trend)).ToList();
    }

    // The eleven the squad model gives a club for a match in this competition, where none is stored
    internal static async Task<List<Lineups.XiRow>?> SquadXi(Database db, string? token, int team, int league)
    {
        var club = await ClubBase.Load(db, team.ToString());
        return club is null ? null : Depth.PredictedXi((await club.SquadFor(db, token, league)).Depth)
            ?.Select(p => new Lineups.XiRow(p.P.Id, p.P.Name, p.Box.Label, p.Rank)).ToList();
    }

    static async Task<object> Lineups(Database db, SiteDoc site, Match m, bool paywall, string? token, bool owner)
    {
        var done = IsFinished(m);

        // A national match: each side's predicted XI comes with the match's model detail; no player ranks
        if (m.Intl is > 0)
        {
            var row = await Why(db, m.Id, token);
            if (row?.Locked == true || (paywall && !done)) return new { locked = true };
            object NationSide(int team)
            {
                var rows = row?.Why?.Xi?.GetValueOrDefault(team.ToString());
                var starters = rows is { Length: > 0 }
                    ? rows.Select(r => new Lineups.Starter(r[0].GetInt32(), ClubData.PlayerName(r[1].GetString() ?? ""), r[2].GetString() ?? "", null)).ToList() : null;
                return new { name = site.TeamName(team), team = (int?)null, rating = "", score = (object?)null, ranks = false,
                    small = starters is null ? null : SmallJson(starters), starts = false, note = starters is not null ? "" : "Not predicted yet" };
            }
            return new { sides = new[] { NationSide(m.Home), NationSide(m.Away) }, marked = false,
                note = "From each side's recent national team matches. Call-ups, injuries and suspensions aren't known before the team sheet." };
        }

        LineupsAnswer? fx;
        try { fx = await db.AskAs<LineupsAnswer?>(token, "site_lineups", new { p_fixture = m.Id }); }
        catch (Exception e) when (e is DatabaseException or HttpRequestException or TaskCanceledException or JsonException) { fx = null; }
        // a match being played with its team sheets in: drawn as a finished one, against the
        // prediction (Predicted line-ups does the same once a match has kicked off)
        var finished = done || (ClubData.Live.Contains(m.Status) && fx?.Actual is { Count: > 0 });
        // predicted line-ups are for subscribers
        if (!finished && (fx?.Locked == true || paywall)) return new { locked = true };
        // a finished match: each player's Ability in the position he played or was picked in, as his
        // own page has it, and none where his page has none (as Predicted line-ups: never the rank from
        // his last 20 games the match keeps, owner 2026-12-29)
        Dictionary<string, List<Lineups.XiRow>>? prematch = null;
        Dictionary<string, List<Lineups.XiRow>> exact;
        if (finished)
        {
            exact = (fx?.Actual ?? []).ToDictionary(kv => kv.Key, kv => kv.Value.Select(Site.Lineups.ReadRow).ToList());
            prematch = (fx?.Prematch ?? []).ToDictionary(kv => kv.Key, kv => kv.Value.Select(Site.Lineups.ReadRow).ToList());
            var players = await PlayersOf(db, site, token, exact.Values.Concat(prematch.Values).SelectMany(rows => rows.Select(r => r.Pid)));
            List<Lineups.XiRow> Now(List<Lineups.XiRow> rows) => rows.Select(r => r with
            {
                Rank = Site.Lineups.RankIn(players.GetValueOrDefault(r.Pid), r.Role is { Length: > 0 } role ? role : "CM"),
            }).ToList();
            exact = exact.ToDictionary(kv => kv.Key, kv => Now(kv.Value));
            prematch = prematch.ToDictionary(kv => kv.Key, kv => Now(kv.Value));
        }
        else exact = await WithSlotRanks(db, site, token, fx?.Xi, fx?.Ability);

        async Task<object> Side(int team, bool home)
        {
            double? rating = home ? m.HomeXi : m.AwayXi, recent = home ? m.HomeRecentXi : m.AwayRecentXi;
            // beside the club's name: the stored XI rating for a finished match, the eleven's average
            // rank in their positions for one to come (owner 2026-12-14: kept with the smaller pitch)
            string Rating(int? average) => finished
                ? rating is { } rt ? $"rating {Js.RoundInt(rt)}{(recent is { } rc ? $" (recent {Js.RoundInt(rc)})" : "")}" : ""
                : average is { } a ? $"average rank {a}" : "";
            if (exact.GetValueOrDefault(team.ToString()) is { Count: > 0 } listed)
            {
                var xi = listed.Select(r => new Lineups.Starter(r.Pid, r.Name, r.Role is { Length: > 0 } role ? role : "CM", r.Rank, Chance: finished || m.League == 39 ? null : r.StartPct, Trend: r.Trend)).ToList();
                var predicted = finished ? prematch?.GetValueOrDefault(team.ToString()) : null;
                object? score = null;
                if (predicted is { Count: > 0 })
                {
                    var (markedXi, hits) = Site.Lineups.MarkPredicted(xi, predicted);
                    xi = markedXi;
                    score = new { hits, of = xi.Count, cls = hits >= 9 ? "good" : hits >= 7 ? "ok" : "poor" };
                }
                // Keep Premier League chances consistent with the Predicted line-ups page.
                return new { name = site.TeamName(team), team = (int?)team, rating = Rating(Site.Lineups.AverageRank(xi.Select(s => s.Rank))), ranks = true, small = SmallJson(xi), starts = !finished && token is not null && m.League == 39, note = "", score };
            }
            if (finished) return new { name = site.TeamName(team), team = (int?)team, rating = Rating(null), ranks = true, small = (object?)null,
                starts = false, score = (object?)null, note = "No line-up" };
            // no stored prediction: the one the squad model gives for a match in this competition
            ClubBase? club;
            try { club = await ClubBase.Load(db, team.ToString()); }
            catch (Exception e) when (e is DatabaseException or HttpRequestException or TaskCanceledException or JsonException) { club = null; }
            var picks = club is null ? null : Depth.PredictedXi((await club.SquadFor(db, token, m.League)).Depth);
            var starters = picks?.Select(p => new Lineups.Starter(p.P.Id, p.P.Name, p.Box.Label, p.Rank, p.Chance, p.Mins)).ToList();
            return new { name = site.TeamName(team), team = (int?)team, rating = Rating(Site.Lineups.AverageRank((starters ?? []).Select(s => s.Rank))), ranks = true, score = (object?)null, starts = false,
                note = starters is not null ? "" : "Not predicted yet", small = starters is null ? null : SmallJson(starters) };
        }
        var sides = await Task.WhenAll(Side(m.Home, true), Side(m.Away, false));
        // Only point at the corresponding league forecast before kick-off. The fantasy
        // endpoints still check the account themselves (EFL is owner-only).
        var upcoming = !finished && token is not null && !ClubData.NoGame.Contains(m.Status)
            && !ClubData.Live.Contains(m.Status) && DateTimeOffset.Parse(m.Kickoff) > DateTimeOffset.UtcNow;
        var forecast = !upcoming ? null : m.League switch
        {
            39 => "fpl",
            40 or 41 or 42 when owner => "efl",
            _ => null
        };
        return new { sides, marked = finished && fx?.Prematch is not null, note = "", forecast };
    }

    [GeneratedRegex("^[0-9]{1,10}$")] private static partial Regex IdRe();
}
