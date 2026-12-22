using System.Text.Json;
using System.Text.Json.Nodes;
using TheCornerFC.Web.Data;

namespace TheCornerFC.Web.Site;

// Beat the Model (/beat-the-model, T-095): signed-in accounts predict the score of every Premier
// League match of a round before kick-off, against the model's most likely score
// (db/migrations/20261123_beat_the_model.sql has the rules), and the starting XI of any of the
// round's teams, against the model's XI (T-117, db/migrations/20261130_btm_lineups.sql). Everything is asked of the database
// as the visitor, with their own token; the database decides who they are, what they may see and
// whether a pick is still open. Nothing here is kept between visitors.
public static class BeatTheModel
{
    public const int League = 39;   // the Premier League: the game's matches (btm_round)
    const string NoStore = "private, no-store";
    const string Unreachable = "Couldn't reach the database just now.";

    static IResult Json(object? o, int status = 200) => Results.Json(o, Database.Json, statusCode: status);
    static IResult SignIn() => Json(new { ok = false, error = "Sign in to play" }, 401);
    static bool Failed(Exception e) => e is DatabaseException or HttpRequestException or TaskCanceledException or JsonException;

    static async Task<JsonElement?> Body(HttpRequest request)
    {
        try { return (await JsonDocument.ParseAsync(request.Body)).RootElement; }
        catch (JsonException) { return null; }
    }
    // a whole number in a body field, or null
    public static int? Whole(JsonElement? b, string key) =>
        b is { ValueKind: JsonValueKind.Object } o && o.TryGetProperty(key, out var v) && v.ValueKind == JsonValueKind.Number
            && v.TryGetDouble(out var x) && Math.Floor(x) == x && Math.Abs(x) <= int.MaxValue ? (int)x : null;
    // a round asked for in the address (?r=13), or null for the one being played or next
    public static int? Round(HttpContext c) =>
        int.TryParse(c.Request.Query["r"], out var r) && r is >= 1 and <= 60 ? r : null;
    // The leagues in the game (T-136): the Premier League, the Championship, League One, League Two
    public static readonly int[] Comps = [39, 40, 41, 42];
    // the league asked for in the address (?c=40), or the Premier League
    public static int Comp(HttpContext c) =>
        int.TryParse(c.Request.Query["c"], out var x) && Comps.Contains(x) ? x : League;

    // The round's answer with the clubs' names beside it ("teams": {"40": "Liverpool"}), so the
    // page needn't know every club
    public static JsonNode WithTeams(JsonElement round, SiteDoc? site)
    {
        var node = JsonNode.Parse(round.GetRawText())!;
        var teams = new JsonObject();
        if (node["matches"] is JsonArray matches)
            foreach (var m in matches)
                foreach (var side in new[] { "home", "away" })
                    if (m?[side] is JsonValue v && v.TryGetValue<int>(out var id) && !teams.ContainsKey(id.ToString()))
                        teams[id.ToString()] = site?.TeamName(id) ?? $"Team {id}";
        node["teams"] = teams;
        return node;
    }

    // An XI in a body field: exactly 11 whole numbers, or null
    public static int[]? Eleven(JsonElement? b, string key)
    {
        if (b is not { ValueKind: JsonValueKind.Object } o || !o.TryGetProperty(key, out var v) || v.ValueKind != JsonValueKind.Array
            || v.GetArrayLength() != 11) return null;
        var ids = new List<int>(11);
        foreach (var x in v.EnumerateArray())
        {
            if (x.ValueKind != JsonValueKind.Number || !x.TryGetInt32(out var id) || id <= 0) return null;
            ids.Add(id);
        }
        return ids.Distinct().Count() == 11 ? [.. ids] : null;
    }

    // Trying it before signing up (T-120): the days asked of site_matches, from the UTC date only, so
    // every signed-out visitor on the same day shares one kept answer (from yesterday, four weeks on)
    public static (string From, string To) PreviewDays(DateTimeOffset now)
    {
        var day = new DateTimeOffset(now.UtcDateTime.Date, TimeSpan.Zero);
        return (day.AddDays(-1).ToString("yyyy-MM-ddTHH:mm:ssZ"), day.AddDays(28).ToString("yyyy-MM-ddTHH:mm:ssZ"));
    }

    // The round being played or next, as btm_round finds it: the one holding the earliest unfinished
    // match among rounds with at least 5 matches listed; its matches, oldest first. Only what the
    // fixture list shows: no model figures, nothing about any account.
    public static (int Round, List<Match> Matches)? PreviewRound(IEnumerable<Match> all, DateTimeOffset now)
    {
        static int? RoundOf(string? r) =>
            r is not null && System.Text.RegularExpressions.Regex.Match(r, @"(\d+)\s*$") is { Success: true } m ? int.Parse(m.Groups[1].Value) : null;
        bool Open(Match m) => !ClubData.Finished.Contains(m.Status) && !ClubData.CalledOff.Contains(m.Status)
            && DateTimeOffset.TryParse(m.Kickoff, out var k) && k > now.AddDays(-1);
        var best = all.Where(m => m.League == League && RoundOf(m.Round) is not null)
            .GroupBy(m => RoundOf(m.Round)!.Value)
            .Select(g => (Round: g.Key, List: g.OrderBy(m => m.Kickoff, StringComparer.Ordinal).ThenBy(m => m.Id).ToList()))
            .Where(g => g.List.Count >= 5 && g.List.Any(Open))
            .OrderBy(g => g.List.Where(Open).Min(m => m.Kickoff), StringComparer.Ordinal)
            .FirstOrDefault();
        return best.List is null ? null : (best.Round, best.List);
    }

    // The model's chances for a match to try, as whole percentages [home, draw, away] (owner
    // 2026-12-22: a visitor sees what they're up against before signing up). The same figures the
    // public Matches page shows; never the model's most likely score, which a player sees only once
    // their own pick is saved
    public static int[]? Chances(Match m) =>
        m is { PHome: { } h, PDraw: { } d, PAway: { } a } && h + d + a > 0
            ? [(int)Math.Round(h * 100), (int)Math.Round(d * 100), (int)Math.Round(a * 100)] : null;

    public static void Map(WebApplication app)
    {
        // The round's fixtures for a visitor who isn't signed in (T-120): shared by every one of them
        app.MapGet("/btm/preview", async (HttpContext c, Database db, TimeProvider clock) =>
        {
            c.Response.Headers.CacheControl = "no-cache";
            try
            {
                var now = clock.GetUtcNow();
                var (from, to) = PreviewDays(now);
                var siteTask = db.KeptDoc<SiteDoc>("site");
                var answerTask = db.KeptAsk<MatchesAnswer>("site_matches", new { p_from = from, p_to = to, p_leagues = new[] { League } }, TimeSpan.FromMinutes(10));
                await Task.WhenAll(siteTask, answerTask);
                if (siteTask.Result is not { } site || answerTask.Result?.Matches is null) return Json(new { ok = false, error = Unreachable });
                if (PreviewRound(ClubData.MatchRows(site, answerTask.Result), now) is not var (round, ms))
                    return Json(new { ok = true, round = (int?)null, matches = Array.Empty<object>(), teams = new { } });
                var teams = ms.SelectMany(m => new[] { m.Home, m.Away }).Distinct().ToDictionary(id => id.ToString(), id => site.TeamName(id));
                return Json(new
                {
                    ok = true, round,
                    matches = ms.Select(m => new { id = m.Id, kickoff = m.Kickoff, home = m.Home, away = m.Away, status = m.Status, chances = Chances(m) }),
                    teams,
                });
            }
            catch (Exception e) when (Failed(e) || e is AggregateException) { return Json(new { ok = false, error = Unreachable }); }
        });

        app.MapGet("/btm/round", async (HttpContext c, Database db) =>
        {
            c.Response.Headers.CacheControl = NoStore;
            if (Visitor.Of(c).Token is not { } token) return SignIn();
            try
            {
                var siteTask = db.KeptDoc<SiteDoc>("site");
                var roundTask = db.SiteAsk<JsonElement>("btm_round", new { p_round = Round(c), p_comp = Comp(c) }, token);
                try { await Task.WhenAll(siteTask, roundTask); } catch (Exception) when (roundTask.IsCompletedSuccessfully) { }
                return Json(WithTeams(roundTask.Result, siteTask.IsCompletedSuccessfully ? siteTask.Result : null));
            }
            catch (Exception e) when (Failed(e) || e is AggregateException) { return Json(new { ok = false, error = Unreachable }); }
        });

        // The league's table now (?c=40, the Premier League's without), for "the table if your picks come true" (drawn in the browser
        // from it and the player's picks): the League page's own kept copy of site_league (the same
        // type and parameters, so one copy for both), sent as the table's numbers only
        app.MapGet("/btm/standings", async (HttpContext c, Database db) =>
        {
            c.Response.Headers.CacheControl = "no-cache";
            try
            {
                var lg = await db.AskAs<LeagueFile?>(null, "site_league", new { p_id = Comp(c) });
                return Json(new { ok = true, table = lg is null ? [] : StandRows(LeagueFiles.TableRows(lg)) });
            }
            catch (Exception e) when (Failed(e)) { return Json(new { ok = false, error = Unreachable }); }
        });

        app.MapGet("/btm/table", async (HttpContext c, Database db) =>
        {
            c.Response.Headers.CacheControl = NoStore;
            if (Visitor.Of(c).Token is not { } token) return SignIn();
            try { return Json(await db.SiteAsk<JsonElement>("btm_table", new { p_round = Round(c) }, token)); }
            catch (Exception e) when (Failed(e)) { return Json(new { ok = false, error = Unreachable }); }
        });

        // A pick: {"fixture": 1, "home": 2, "away": 1}. Final once saved; answers the model's score
        app.MapPost("/btm/pick", async (HttpContext c, Database db) =>
        {
            c.Response.Headers.CacheControl = NoStore;
            if (Visitor.Of(c).Token is not { } token) return SignIn();
            var b = await Body(c.Request);
            if (Whole(b, "fixture") is not { } fixture || Whole(b, "home") is not { } home || Whole(b, "away") is not { } away)
                return Json(new { ok = false, error = "Not a valid score" }, 400);
            try { return Json(await db.SiteAsk<JsonElement>("btm_pick", new { p_fixture = fixture, p_home = home, p_away = away }, token)); }
            catch (Exception e) when (Failed(e)) { return Json(new { ok = false, error = "Couldn't reach the database: the pick wasn't saved." }); }
        });

        // Line-ups (T-117): the round, a club's squad, an XI, the table
        app.MapGet("/btm/xi/round", async (HttpContext c, Database db) =>
        {
            c.Response.Headers.CacheControl = NoStore;
            if (Visitor.Of(c).Token is not { } token) return SignIn();
            try
            {
                var siteTask = db.KeptDoc<SiteDoc>("site");
                var roundTask = db.SiteAsk<JsonElement>("btm_xi_round", new { p_round = Round(c), p_comp = Comp(c) }, token);
                try { await Task.WhenAll(siteTask, roundTask); } catch (Exception) when (roundTask.IsCompletedSuccessfully) { }
                return Json(WithTeams(roundTask.Result, siteTask.IsCompletedSuccessfully ? siteTask.Result : null));
            }
            catch (Exception e) when (Failed(e) || e is AggregateException) { return Json(new { ok = false, error = Unreachable }); }
        });

        // A club's squad: the same for everyone and nothing paid in it (no ranks), so one copy is
        // kept for half an hour (the squads change nightly at most). With the club's usual formation
        // (the picker's first shape, T-135) and kit colours, from the club's own file as the club
        // page keeps it: no question of its own.
        app.MapGet("/btm/xi/squad", async (HttpContext c, Database db) =>
        {
            c.Response.Headers.CacheControl = NoStore;
            if (!int.TryParse(c.Request.Query["team"], out var team) || team <= 0) return Json(new { ok = false, error = "Not a club" }, 400);
            try
            {
                var squadTask = db.KeptAsk<JsonElement>("btm_xi_squad", new { p_team = team }, TimeSpan.FromMinutes(30));
                var docTask = db.KeptDocOrNull<ClubDoc>($"clubs/{team}");
                try { await Task.WhenAll(squadTask, docTask); } catch (Exception) when (squadTask.IsCompletedSuccessfully) { }
                var doc = docTask.IsCompletedSuccessfully ? docTask.Result : null;
                return Json(new { ok = true, players = squadTask.Result, formation = UsualFormation(doc?.Starts?.XiFormation), kit = Kit(doc?.Colors) });
            }
            catch (Exception e) when (Failed(e) || e is AggregateException) { return Json(new { ok = false, error = Unreachable }); }
        });

        // An XI: {"fixture": 1, "team": 40, "players": [11 ids], "formation": "4-3-3"}, the ids in
        // their places (keeper, then each line from the back). Can be changed until picks close
        app.MapPost("/btm/xi/pick", async (HttpContext c, Database db) =>
        {
            c.Response.Headers.CacheControl = NoStore;
            if (Visitor.Of(c).Token is not { } token) return SignIn();
            var b = await Body(c.Request);
            if (Whole(b, "fixture") is not { } fixture || Whole(b, "team") is not { } team) return Json(new { ok = false, error = "Not a team in the game" }, 400);
            if (Eleven(b, "players") is not { } players) return Json(new { ok = false, error = "Pick 11 different players" }, 400);
            var formation = Formation(Text(b, "formation"));
            try { return Json(await db.SiteAsk<JsonElement>("btm_xi_pick", new { p_fixture = fixture, p_team = team, p_players = players, p_formation = formation }, token)); }
            catch (Exception e) when (Failed(e)) { return Json(new { ok = false, error = "Couldn't reach the database: the XI wasn't saved." }); }
        });

        // The one leaderboard (db/migrations/20261130_btm_board.sql): the most accurate guesser
        app.MapGet("/btm/board", async (HttpContext c, Database db) =>
        {
            c.Response.Headers.CacheControl = NoStore;
            if (Visitor.Of(c).Token is not { } token) return SignIn();
            try { return Json(await db.SiteAsk<JsonElement>("btm_board", new { p_round = Round(c), p_comp = Comp(c) }, token)); }
            catch (Exception e) when (Failed(e)) { return Json(new { ok = false, error = Unreachable }); }
        });

        app.MapGet("/btm/xi/table", async (HttpContext c, Database db) =>
        {
            c.Response.Headers.CacheControl = NoStore;
            if (Visitor.Of(c).Token is not { } token) return SignIn();
            try { return Json(await db.SiteAsk<JsonElement>("btm_xi_table", new { p_round = Round(c) }, token)); }
            catch (Exception e) when (Failed(e)) { return Json(new { ok = false, error = Unreachable }); }
        });

        // The name shown in the table: {"name": "..."}
        app.MapPost("/btm/name", async (HttpContext c, Database db) =>
        {
            c.Response.Headers.CacheControl = NoStore;
            if (Visitor.Of(c).Token is not { } token) return SignIn();
            var b = await Body(c.Request);
            var name = b is { ValueKind: JsonValueKind.Object } o && o.TryGetProperty("name", out var n) && n.ValueKind == JsonValueKind.String ? n.GetString() : null;
            if (name is null || name.Length > 40) return Json(new { ok = false, error = "Not a valid name" }, 400);
            try { return Json(await db.SiteAsk<JsonElement>("btm_set_name", new { p_name = name }, token)); }
            catch (Exception e) when (Failed(e)) { return Json(new { ok = false, error = "Couldn't reach the database: the name wasn't saved." }); }
        });

        // ---- Private leagues (T-121, db/migrations/20261204_btm_leagues.sql) ----
        // The visitor's leagues, a league's table, and making, joining and leaving one: all as the
        // visitor. Only an invite's name and size (peek) is asked without an account, for the page a
        // shared link opens.
        app.MapGet("/btm/leagues", async (HttpContext c, Database db) =>
        {
            c.Response.Headers.CacheControl = NoStore;
            if (Visitor.Of(c).Token is not { } token) return SignIn();
            try { return Json(await db.SiteAsk<JsonElement>("btm_leagues_mine", new { }, token)); }
            catch (Exception e) when (Failed(e)) { return Json(new { ok = false, error = Unreachable }); }
        });

        app.MapGet("/btm/league", async (HttpContext c, Database db) =>
        {
            c.Response.Headers.CacheControl = NoStore;
            if (Visitor.Of(c).Token is not { } token) return SignIn();
            if (!long.TryParse(c.Request.Query["id"], out var id) || id <= 0) return Json(new { ok = false, error = "Not a league" }, 400);
            try { return Json(await db.SiteAsk<JsonElement>("btm_league_table", new { p_league = id, p_round = Round(c), p_comp = Comp(c) }, token)); }
            catch (Exception e) when (Failed(e)) { return Json(new { ok = false, error = Unreachable }); }
        });

        app.MapGet("/btm/league/peek", async (HttpContext c, Database db) =>
        {
            c.Response.Headers.CacheControl = NoStore;
            if (InviteCode(c.Request.Query["invite"]) is not { } code) return Json(new { ok = false, error = "No league has that invite" });
            try { return Json(await db.SiteAsk<JsonElement>("btm_league_peek", new { p_code = code })); }
            catch (Exception e) when (Failed(e)) { return Json(new { ok = false, error = Unreachable }); }
        });

        app.MapPost("/btm/league/create", async (HttpContext c, Database db) =>
        {
            c.Response.Headers.CacheControl = NoStore;
            if (Visitor.Of(c).Token is not { } token) return SignIn();
            var name = Text(await Body(c.Request), "name");
            if (name is null || name.Length > 40) return Json(new { ok = false, error = "A name of 3 to 30 letters or numbers" }, 400);
            try { return Json(await db.SiteAsk<JsonElement>("btm_league_create", new { p_name = name }, token)); }
            catch (Exception e) when (Failed(e)) { return Json(new { ok = false, error = "Couldn't reach the database: the league wasn't made." }); }
        });

        app.MapPost("/btm/league/join", async (HttpContext c, Database db) =>
        {
            c.Response.Headers.CacheControl = NoStore;
            if (Visitor.Of(c).Token is not { } token) return SignIn();
            if (InviteCode(Text(await Body(c.Request), "code")) is not { } code) return Json(new { ok = false, error = "No league has that invite" });
            try { return Json(await db.SiteAsk<JsonElement>("btm_league_join", new { p_code = code }, token)); }
            catch (Exception e) when (Failed(e)) { return Json(new { ok = false, error = "Couldn't reach the database: you haven't joined yet." }); }
        });

        app.MapPost("/btm/league/leave", async (HttpContext c, Database db) =>
        {
            c.Response.Headers.CacheControl = NoStore;
            if (Visitor.Of(c).Token is not { } token) return SignIn();
            var b = await Body(c.Request);
            if (b is not { ValueKind: JsonValueKind.Object } o || !o.TryGetProperty("league", out var v) || !v.TryGetInt64(out var id) || id <= 0)
                return Json(new { ok = false, error = "Not a league" }, 400);
            try { return Json(await db.SiteAsk<JsonElement>("btm_league_leave", new { p_league = id }, token)); }
            catch (Exception e) when (Failed(e)) { return Json(new { ok = false, error = Unreachable }); }
        });

        // ---- Challenges (T-124, db/migrations/20261207_btm_challenges.sql) ----
        // A player's challenge link carries their own code (?vs=CODE); a friend who opens it and saves
        // a pick takes it, and the two are rivals in the results and news emails. The sender's name
        // (peek) is the only part asked without an account, for the page the link opens.
        // The scores typed before signing up, as the sign-up carried them (T-132, SignupDraft.cs): read
        // from the visitor's own session, nothing asked of the database
        app.MapGet("/btm/draft", (HttpContext c) =>
        {
            c.Response.Headers.CacheControl = NoStore;
            if (Visitor.Of(c).Token is not { } token) return SignIn();
            return Json(new { ok = true, draft = (object?)SignupDraft.FromToken(token) ?? new { } });
        });
        // ...and let go once saved or dropped: cleared from the account's sign-up details
        app.MapPost("/btm/draft/clear", async (HttpContext c, AuthClient auth) =>
        {
            c.Response.Headers.CacheControl = NoStore;
            if (Visitor.Of(c).Token is not { } token) return SignIn();
            var a = await auth.ClearDraft(token);
            return Json(new { ok = a.Ok });
        });

        app.MapGet("/btm/challenge/code", async (HttpContext c, Database db) =>
        {
            c.Response.Headers.CacheControl = NoStore;
            if (Visitor.Of(c).Token is not { } token) return SignIn();
            try { return Json(await db.SiteAsk<JsonElement>("btm_challenge_code", new { }, token)); }
            catch (Exception e) when (Failed(e)) { return Json(new { ok = false, error = Unreachable }); }
        });

        app.MapGet("/btm/challenge/peek", async (HttpContext c, Database db) =>
        {
            c.Response.Headers.CacheControl = NoStore;
            if (InviteCode(c.Request.Query["vs"]) is not { } code) return Json(new { ok = false, error = "No challenge has that link" });
            try { return Json(await db.SiteAsk<JsonElement>("btm_challenge_peek", new { p_code = code })); }
            catch (Exception e) when (Failed(e)) { return Json(new { ok = false, error = Unreachable }); }
        });

        app.MapPost("/btm/challenge/take", async (HttpContext c, Database db) =>
        {
            c.Response.Headers.CacheControl = NoStore;
            if (Visitor.Of(c).Token is not { } token) return SignIn();
            if (InviteCode(Text(await Body(c.Request), "code")) is not { } code) return Json(new { ok = false, error = "No challenge has that link" });
            try { return Json(await db.SiteAsk<JsonElement>("btm_challenge_take", new { p_code = code }, token)); }
            catch (Exception e) when (Failed(e)) { return Json(new { ok = false, error = Unreachable }); }
        });
    }

    // The league table as [team, played, won, drawn, lost, for, against, points], in its own order;
    // the first group only, where a competition has several
    public static int[][] StandRows(List<TableRow> table)
    {
        var group = table.FirstOrDefault()?.Group;
        return table.Where(r => r.Group == group).OrderBy(r => r.Rank)
            .Select(r => new[] { r.Team, r.Played ?? 0, r.Win ?? 0, r.Draw ?? 0, r.Lose ?? 0, r.Gf ?? 0, r.Ga ?? 0, r.Points ?? 0 }).ToArray();
    }

    // A formation as the picker sends it ("4-2-3-1": two to five lines of 1 to 6, ten outfield
    // players), or null
    public static string? Formation(string? text)
    {
        if (text is null || !System.Text.RegularExpressions.Regex.IsMatch(text, "^[1-6](-[1-6]){1,4}$")) return null;
        return text.Split('-').Sum(int.Parse) == 10 ? text : null;
    }

    // The club's usual formation: the most used in its last ten line-ups this season (oldest first
    // in its file), the latest of those tied; null with none
    public static string? UsualFormation(string?[]? formations)
    {
        var last = (formations ?? []).Select(Formation).Where(f => f is not null).TakeLast(10).ToList();
        return last.Count == 0 ? null : last.Select((f, i) => (f, i)).GroupBy(x => x.f)
            .OrderByDescending(g => g.Count()).ThenByDescending(g => g.Max(x => x.i)).First().Key;
    }

    // The club's home kit for the pitch: [shirt, second] as six-figure hex, or null
    public static string[]? Kit(string[]? colors)
    {
        static bool Hex(string? h) => h is not null && System.Text.RegularExpressions.Regex.IsMatch(h, "^[0-9a-fA-F]{6}$");
        return colors is { Length: > 0 } && Hex(colors[0]) ? [colors[0], colors.Length > 1 && Hex(colors[1]) ? colors[1] : "ffffff"] : null;
    }

    // a text field of a body, or null
    static string? Text(JsonElement? b, string key) =>
        b is { ValueKind: JsonValueKind.Object } o && o.TryGetProperty(key, out var v) && v.ValueKind == JsonValueKind.String ? v.GetString() : null;

    // An invite code as the database keeps it (10 capital letters and numbers), or null
    public static string? InviteCode(string? text)
    {
        var t = text?.Trim().ToUpperInvariant();
        return t is { Length: 10 } && t.All(ch => ch is >= 'A' and <= 'Z' or >= '0' and <= '9') ? t : null;
    }
}
