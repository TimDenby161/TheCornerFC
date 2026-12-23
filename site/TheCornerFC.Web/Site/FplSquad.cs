using System.Collections.Concurrent;
using System.Net;
using System.Text.Json;
using TheCornerFC.Web.Data;

namespace TheCornerFC.Web.Site;

// My team on the FPL and Fantasy points pages (owner's decision 2026-12-13): any signed-in visitor
// types their FPL team ID once (kept in their own browser) and the table shows their 15 players.
// The site asks FPL's public API for that team, the one place the website itself talks to FPL:
// the team (for its latest gameweek), that gameweek's picks, and the transfers already made for
// the next one, so the squad is as it stands now. Only FPL's player ids go back to the browser,
// which matches them to the table by the fpl_id each player carries in the points document.
// Kept an hour per team, so a visitor tapping My team again doesn't ask FPL again.
public sealed class FplSquadClient(HttpClient http)
{
    public const int MaxEntry = 99_999_999;
    static readonly TimeSpan Keep = TimeSpan.FromHours(1);
    const int MaxKept = 5_000;
    readonly ConcurrentDictionary<int, (DateTimeOffset At, Squad Squad)> kept = new();

    public sealed record Squad(string Name, int[] Players);

    // At most Allowed lookups per visitor in each Window, so one account can't run through team IDs
    // and get the site's address turned away by FPL (cost-checker, 2026-12-13)
    public const int Allowed = 10;
    public static readonly TimeSpan Window = TimeSpan.FromMinutes(10);
    readonly ConcurrentDictionary<string, (DateTimeOffset Start, int Count)> asked = new();
    public bool MayAsk(string visitor, DateTimeOffset now)
    {
        if (asked.Count >= MaxKept) asked.Clear();
        var (start, count) = asked.TryGetValue(visitor, out var a) && now - a.Start < Window ? a : (now, 0);
        if (count >= Allowed) return false;
        asked[visitor] = (start, count + 1);
        return true;
    }
    public sealed class NoSuchTeam : Exception;

    public async Task<Squad> For(int entry, DateTimeOffset now)
    {
        if (kept.TryGetValue(entry, out var k) && now - k.At < Keep) return k.Squad;
        var team = await Get($"entry/{entry}/");
        var current = team.TryGetProperty("current_event", out var ce) && ce.ValueKind == JsonValueKind.Number ? ce.GetInt32() : 0;
        var name = team.TryGetProperty("name", out var n) && n.ValueKind == JsonValueKind.String ? n.GetString() ?? "" : "";
        Squad squad;
        if (current == 0) squad = new Squad(name, []);       // no gameweek played yet: no squad to show
        else
        {
            var picks = await Get($"entry/{entry}/event/{current}/picks/");
            // a Free Hit week: the squad goes back to the week before's
            if (Read.ActiveChip(picks) == "freehit" && current > 1) picks = await Get($"entry/{entry}/event/{current - 1}/picks/");
            var transfers = await Get($"entry/{entry}/transfers/");
            squad = new Squad(name, Read.Players(picks, transfers, current + 1));
        }
        if (kept.Count >= MaxKept) kept.Clear();
        kept[entry] = (now, squad);
        return squad;
    }

    // The planner's team (FplTeam.Build) for any FPL team: FPL's game-wide answer (bootstrap-static,
    // a megabyte or two) is kept an hour and shared by every visitor; each team's own answers an hour.
    readonly ConcurrentDictionary<int, (DateTimeOffset At, FplTeam.Doc? Doc)> teams = new();
    (DateTimeOffset At, JsonElement Doc)? bootstrap;
    readonly SemaphoreSlim bootstrapGate = new(1, 1);

    async Task<JsonElement> Bootstrap(DateTimeOffset now)
    {
        if (bootstrap is { } b && now - b.At < Keep) return b.Doc;
        await bootstrapGate.WaitAsync();
        try
        {
            if (bootstrap is { } again && now - again.At < Keep) return again.Doc;
            var doc = await Get("bootstrap-static/");
            bootstrap = (now, doc);
            return doc;
        }
        finally { bootstrapGate.Release(); }
    }

    public async Task<FplTeam.Doc?> TeamFor(int entry, DateTimeOffset now)
    {
        if (teams.TryGetValue(entry, out var k) && now - k.At < Keep) return k.Doc;
        var boot = await Bootstrap(now);
        var team = await Get($"entry/{entry}/");
        var current = team.TryGetProperty("current_event", out var ce) && ce.ValueKind == JsonValueKind.Number ? ce.GetInt32() : 0;
        FplTeam.Doc? doc = null;
        if (current > 0)       // no gameweek played yet: no squad to plan from
        {
            var picks = await Get($"entry/{entry}/event/{current}/picks/");
            if (Read.ActiveChip(picks) == "freehit" && current > 1) picks = await Get($"entry/{entry}/event/{current - 1}/picks/");
            var history = await Get($"entry/{entry}/history/");
            var transfers = await Get($"entry/{entry}/transfers/");
            doc = FplTeam.Build(boot, team, history, transfers, picks, now);
        }
        if (teams.Count >= MaxKept) teams.Clear();
        teams[entry] = (now, doc);
        return doc;
    }

    // Past transfers and how they turned out (FplHistory.Build). Every gameweek's points are asked for
    // once and shared by every visitor: a finished one's kept a day, the one being played five minutes.
    readonly ConcurrentDictionary<int, (DateTimeOffset At, IReadOnlyList<FplHistory.Week> Weeks)> histories = new();
    readonly ConcurrentDictionary<int, (DateTimeOffset At, bool Final, Dictionary<int, int> Points)> weekPoints = new();
    readonly SemaphoreSlim pointsGate = new(1, 1);
    static readonly TimeSpan KeepFinal = TimeSpan.FromDays(1), KeepLive = TimeSpan.FromMinutes(5);

    async Task<Dictionary<int, int>> PointsFor(int gw, bool finished, DateTimeOffset now)
    {
        bool Good(out Dictionary<int, int> p)
        {
            var have = weekPoints.TryGetValue(gw, out var k) && k.Final == finished && now - k.At < (finished ? KeepFinal : KeepLive);
            p = k.Points;
            return have;
        }
        if (Good(out var kept)) return kept;
        await pointsGate.WaitAsync();
        try
        {
            if (Good(out var again)) return again;
            var fresh = FplHistory.Points(await Get($"event/{gw}/live/"));
            weekPoints[gw] = (now, finished, fresh);
            return fresh;
        }
        finally { pointsGate.Release(); }
    }

    public async Task<IReadOnlyList<FplHistory.Week>> HistoryFor(int entry, DateTimeOffset now)
    {
        if (histories.TryGetValue(entry, out var k) && now - k.At < KeepLive) return k.Weeks;
        var boot = await Bootstrap(now);
        var history = await Get($"entry/{entry}/history/");
        var transfers = await Get($"entry/{entry}/transfers/");
        var played = FplHistory.Played(boot, now);
        var first = transfers.ValueKind == JsonValueKind.Array && transfers.GetArrayLength() > 0
            ? transfers.EnumerateArray().Min(t => t.TryGetProperty("event", out var e) && e.TryGetInt32(out var gw) ? gw : int.MaxValue) : int.MaxValue;
        var points = new Dictionary<int, Dictionary<int, int>>();
        foreach (var (gw, finished) in played.Where(p => p.Id >= first)) points[gw] = await PointsFor(gw, finished, now);
        var weeks = FplHistory.Build(boot, history, transfers, played, points);
        if (histories.Count >= MaxKept) histories.Clear();
        histories[entry] = (now, weeks);
        return weeks;
    }

    // TheCorner FC's own team is the owner's to see: no other visitor can look it up (owner, 2026-12-23)
    public const string OurTeamError = "That's TheCorner FC's own team. Type your own team ID.";
    static async Task<bool> OurTeam(int entry, Database db, HttpContext c) => entry == FantasyEndpoints.FplEntry && !await Admin.IsAdmin(db, c);

    async Task<JsonElement> Get(string path)
    {
        using var res = await http.GetAsync(path);
        if (res.StatusCode == HttpStatusCode.NotFound) throw new NoSuchTeam();
        res.EnsureSuccessStatusCode();
        return JsonDocument.Parse(await res.Content.ReadAsStringAsync()).RootElement.Clone();
    }

    // FPL's answers read apart from asking for them, so they can be tested
    public static class Read
    {
        public static string? ActiveChip(JsonElement picks) =>
            picks.TryGetProperty("active_chip", out var c) && c.ValueKind == JsonValueKind.String ? c.GetString() : null;

        // The gameweek's picks in order, with the transfers made since for the next gameweek swapped in
        public static int[] Players(JsonElement picks, JsonElement transfers, int nextEvent)
        {
            var squad = picks.TryGetProperty("picks", out var ps) && ps.ValueKind == JsonValueKind.Array
                ? ps.EnumerateArray().Select(p => p.GetProperty("element").GetInt32()).ToList() : [];
            if (transfers.ValueKind != JsonValueKind.Array) return [.. squad];
            foreach (var t in transfers.EnumerateArray()
                         .Where(t => t.TryGetProperty("event", out var e) && e.ValueKind == JsonValueKind.Number && e.GetInt32() == nextEvent)
                         .OrderBy(t => t.TryGetProperty("time", out var at) ? at.GetString() : ""))
            {
                var i = squad.IndexOf(t.GetProperty("element_out").GetInt32());
                if (i >= 0) squad[i] = t.GetProperty("element_in").GetInt32();
            }
            return [.. squad];
        }
    }

    public static void Map(WebApplication app)
    {
        app.MapGet("/fantasy/squad", async (HttpContext c, Database db, FplSquadClient fpl, TimeProvider clock) =>
        {
            c.Response.Headers.CacheControl = "private, no-store";
            if (Visitor.Of(c).Token is not { } token)
                return Results.Json(new { ok = false, error = "Sign in to see this" }, Database.Json, statusCode: 401);
            if (!int.TryParse(c.Request.Query["entry"], out var entry) || entry < 1 || entry > MaxEntry)
                return Results.Json(new { ok = false, error = "That isn't a team ID: it's a number, up to 8 digits." }, Database.Json);
            try
            {
                // signed in for real (the database checks the token), so the site isn't a free way into FPL
                var check = await db.SiteAsk<JsonElement>("fantasy_points_stamp", new { }, token);
                if (!check.TryGetProperty("ok", out var ok) || ok.ValueKind != JsonValueKind.True)
                    return Results.Json(new { ok = false, error = "Sign in to see this" }, Database.Json);
            }
            catch (Exception e) when (e is DatabaseException or HttpRequestException or TaskCanceledException or JsonException)
            {
                return Results.Json(new { ok = false, error = "Couldn't reach the database just now." }, Database.Json);
            }
            if (await OurTeam(entry, db, c)) return Results.Json(new { ok = false, error = OurTeamError }, Database.Json);
            // the visitor, by a hash of their token: the token itself isn't kept
            var who = Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(System.Text.Encoding.UTF8.GetBytes(token)));
            if (!fpl.MayAsk(who, clock.GetUtcNow()))
                return Results.Json(new { ok = false, error = "Too many team lookups just now. Try again in a few minutes." }, Database.Json);
            try
            {
                var squad = await fpl.For(entry, clock.GetUtcNow());
                return Results.Json(new { ok = true, entry, name = squad.Name, players = squad.Players }, Database.Json);
            }
            catch (NoSuchTeam) { return Results.Json(new { ok = false, error = "No team with that ID." }, Database.Json); }
            catch (Exception e) when (e is HttpRequestException or TaskCanceledException or JsonException or KeyNotFoundException or InvalidOperationException)
            {
                app.Logger.LogWarning(e, "Team lookup failed for an entry");
                return Results.Json(new { ok = false, error = "Couldn't reach the fantasy game just now. Try again in a minute." }, Database.Json);
            }
        });

        // The transfer planner's team (My FPL team) for any signed-in visitor, by the team ID they typed.
        // Same checks and the same allowance of lookups as /fantasy/squad.
        app.MapGet("/fantasy/team", async (HttpContext c, Database db, FplSquadClient fpl, TimeProvider clock) =>
        {
            c.Response.Headers.CacheControl = "private, no-store";
            if (Visitor.Of(c).Token is not { } token)
                return Results.Json(new { ok = false, error = "Sign in to see this" }, Database.Json, statusCode: 401);
            if (!int.TryParse(c.Request.Query["entry"], out var entry) || entry < 1 || entry > MaxEntry)
                return Results.Json(new { ok = false, error = "That isn't a team ID: it's a number, up to 8 digits." }, Database.Json);
            try
            {
                var check = await db.SiteAsk<JsonElement>("fantasy_points_stamp", new { }, token);
                if (!check.TryGetProperty("ok", out var ok) || ok.ValueKind != JsonValueKind.True)
                    return Results.Json(new { ok = false, error = "Sign in to see this" }, Database.Json);
            }
            catch (Exception e) when (e is DatabaseException or HttpRequestException or TaskCanceledException or JsonException)
            {
                return Results.Json(new { ok = false, error = "Couldn't reach the database just now." }, Database.Json);
            }
            if (await OurTeam(entry, db, c)) return Results.Json(new { ok = false, error = OurTeamError }, Database.Json);
            var who = Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(System.Text.Encoding.UTF8.GetBytes(token)));
            if (!fpl.MayAsk(who, clock.GetUtcNow()))
                return Results.Json(new { ok = false, error = "Too many team lookups just now. Try again in a few minutes." }, Database.Json);
            try
            {
                var team = await fpl.TeamFor(entry, clock.GetUtcNow());
                return team is null
                    ? Results.Json(new { ok = false, error = "That team has no squad to plan from yet." }, Database.Json)
                    : Results.Json(new { ok = true, team }, FplTeam.Json);
            }
            catch (NoSuchTeam) { return Results.Json(new { ok = false, error = "No team with that ID." }, Database.Json); }
            catch (Exception e) when (e is HttpRequestException or TaskCanceledException or JsonException or KeyNotFoundException or InvalidOperationException)
            {
                app.Logger.LogWarning(e, "Planner team lookup failed for an entry");
                return Results.Json(new { ok = false, error = "Couldn't reach the fantasy game just now. Try again in a minute." }, Database.Json);
            }
        });

        // How that team's past transfers turned out (FplHistory.cs): the same checks and allowance
        app.MapGet("/fantasy/transfers", async (HttpContext c, Database db, FplSquadClient fpl, TimeProvider clock) =>
        {
            c.Response.Headers.CacheControl = "private, no-store";
            if (Visitor.Of(c).Token is not { } token)
                return Results.Json(new { ok = false, error = "Sign in to see this" }, Database.Json, statusCode: 401);
            if (!int.TryParse(c.Request.Query["entry"], out var entry) || entry < 1 || entry > MaxEntry)
                return Results.Json(new { ok = false, error = "That isn't a team ID: it's a number, up to 8 digits." }, Database.Json);
            try
            {
                var check = await db.SiteAsk<JsonElement>("fantasy_points_stamp", new { }, token);
                if (!check.TryGetProperty("ok", out var ok) || ok.ValueKind != JsonValueKind.True)
                    return Results.Json(new { ok = false, error = "Sign in to see this" }, Database.Json);
            }
            catch (Exception e) when (e is DatabaseException or HttpRequestException or TaskCanceledException or JsonException)
            {
                return Results.Json(new { ok = false, error = "Couldn't reach the database just now." }, Database.Json);
            }
            if (await OurTeam(entry, db, c)) return Results.Json(new { ok = false, error = OurTeamError }, Database.Json);
            var who = Convert.ToHexString(System.Security.Cryptography.SHA256.HashData(System.Text.Encoding.UTF8.GetBytes(token)));
            if (!fpl.MayAsk(who, clock.GetUtcNow()))
                return Results.Json(new { ok = false, error = "Too many team lookups just now. Try again in a few minutes." }, Database.Json);
            try
            {
                return Results.Json(new { ok = true, weeks = await fpl.HistoryFor(entry, clock.GetUtcNow()) }, FplTeam.Json);
            }
            catch (NoSuchTeam) { return Results.Json(new { ok = false, error = "No team with that ID." }, Database.Json); }
            catch (Exception e) when (e is HttpRequestException or TaskCanceledException or JsonException or KeyNotFoundException or InvalidOperationException)
            {
                app.Logger.LogWarning(e, "Past transfers lookup failed for an entry");
                return Results.Json(new { ok = false, error = "Couldn't reach the fantasy game just now. Try again in a minute." }, Database.Json);
            }
        });
    }
}
