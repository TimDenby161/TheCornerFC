using System.Text.Json;
using TheCornerFC.Web.Data;

namespace TheCornerFC.Web.Site;

// Who starts (owner 2026-12-13: FC becomes a fantasy team helper; one page with Predicted line-ups
// since 2026-12-14, under its pitches): every Premier League
// player's chance of starting and of playing 60 minutes or more in the next round, with expected
// minutes, goals, assists and points, from the fantasy model (fpl_predictions, the owner's decision). Never written
// into a page: the visitor's browser
// asks /fantasy/starts. Signed out: nothing. Signed in: every player in order, figures for the top
// FreeRows only. Subscribers (or no paywall): every figure. No prices, FPL statuses or FPL positions go out here (those stay free on
// Fantasy points). The document is the one Fantasy points keeps (FantasyPointsCache).
public static class WhoStarts
{
    // the old address, sent on to Predicted line-ups
    public const string Path = "/who-starts";
    public const int FreeRows = 3;

    public sealed record Row(string Name, string Team, string Short, string Opponent, bool Home, string Position,
                             double? Start, double? Sixty, int? Minutes, double? Points, string? News,
                             int? Pid = null, int? TeamId = null,
                             double? Goals = null, double? Assists = null);
    public sealed record Answer(bool Ok, int? Round, string? Kickoff, bool Entitled, int Total, List<Row> Rows);

    // The rows for the first round in the document, best expected points first; a player with two
    // games in the round is shown once per game
    public static (int? Round, string? Kickoff, List<Row> Rows) Read(JsonElement doc)
    {
        var rows = new List<Row>();
        if (!doc.TryGetProperty("gameweeks", out var gws) || gws.GetArrayLength() == 0) return (null, null, rows);
        var first = gws[0];
        int? round = first.TryGetProperty("id", out var id) && id.TryGetInt32(out var r) ? r : null;
        string? kickoff = first.TryGetProperty("first_kickoff", out var k) ? k.GetString() : null;
        var f = Index(doc, "fields");
        var cf = Index(doc, "cell_fields");
        if (!cf.ContainsKey("p_start")) return (round, kickoff, rows);   // an export from before 2026-12-13
        var teams = doc.GetProperty("teams");
        var players = doc.GetProperty("players");
        var cells = doc.GetProperty("cells");
        for (var i = 0; i < players.GetArrayLength(); i++)
        {
            var p = players[i];
            foreach (var c in cells[i].EnumerateArray())
            {
                if (Int(c, cf, "gw") != 0) continue;
                var team = Str(p, f, "team") ?? "";
                var opp = Str(c, cf, "opponent") ?? "";
                rows.Add(new Row(Str(p, f, "name") ?? "", TeamName(teams, team, 0), TeamName(teams, team, 1),
                                 TeamName(teams, opp, 0), c[cf["home"]].ValueKind == JsonValueKind.True,
                                 Str(p, f, "position") ?? "", Num(c, cf, "p_start"), Num(c, cf, "p60"),
                                 Int(c, cf, "minutes"), Num(c, cf, "xp"), News(p, f),
                                 Int(p, f, "player"), int.TryParse(team, out var tid) ? tid : null,
                                 Num(c, cf, "goals"), Num(c, cf, "assists")));
            }
        }
        rows.Sort((a, b) => (b.Points ?? 0).CompareTo(a.Points ?? 0));
        return (round, kickoff, rows);
    }

    // A free account's list: every player in the subscriber's order (the paywall rule: never reorder
    // or drop a locked list), the figures kept for the first FreeRows only
    public static List<Row> Locked(List<Row> rows) =>
        rows.Select((r, i) => i < FreeRows ? r : r with { Start = null, Sixty = null, Minutes = null, Points = null, News = null, Goals = null, Assists = null }).ToList();

    static Dictionary<string, int> Index(JsonElement doc, string key) =>
        doc.TryGetProperty(key, out var names)
            ? names.EnumerateArray().Select((n, i) => (n.GetString() ?? "", i)).ToDictionary(x => x.Item1, x => x.i)
            : [];
    static string? Str(JsonElement row, Dictionary<string, int> at, string key) =>
        at.TryGetValue(key, out var i) && i < row.GetArrayLength() && row[i].ValueKind != JsonValueKind.Null
            ? (row[i].ValueKind == JsonValueKind.String ? row[i].GetString() : row[i].ToString()) : null;
    static double? Num(JsonElement row, Dictionary<string, int> at, string key) =>
        at.TryGetValue(key, out var i) && i < row.GetArrayLength() && row[i].ValueKind == JsonValueKind.Number ? row[i].GetDouble() : null;
    static int? Int(JsonElement row, Dictionary<string, int> at, string key) =>
        Num(row, at, key) is { } d ? (int)Math.Round(d) : null;
    static string TeamName(JsonElement teams, string id, int part) =>
        teams.TryGetProperty(id, out var t) && t.ValueKind == JsonValueKind.Array && t.GetArrayLength() > part ? t[part].GetString() ?? "" : "";
    // our own injury evidence (availability), never FPL's status
    static string? News(JsonElement p, Dictionary<string, int> f) =>
        f.TryGetValue("availability", out var i) && i < p.GetArrayLength() && p[i].ValueKind != JsonValueKind.Null
            ? (p[i].ValueKind == JsonValueKind.String ? p[i].GetString() : p[i].ToString()) : null;

    public static void Map(WebApplication app)
    {
        app.MapGet(Path, () => Results.Redirect(PredictedLineups.Path));
        app.MapGet("/fantasy/starts", async (HttpContext c, Database db, FantasyPointsCache cache) =>
        {
            c.Response.Headers.CacheControl = "private, no-store";
            if (Visitor.Of(c).Token is not { } token)
                return Results.Json(new { ok = false, error = "Sign in to see this" }, Database.Json, statusCode: 401);
            try
            {
                var check = await db.SiteAsk<JsonElement>("fantasy_points_stamp", new { }, token);
                if (!check.TryGetProperty("ok", out var ok) || ok.ValueKind != JsonValueKind.True)
                    return Results.Json(new { ok = false, error = check.TryGetProperty("error", out var why) ? why.GetString() : "Sign in to see this" }, Database.Json);
                var stamp = check.TryGetProperty("updated_at", out var u) ? u.ToString() : "";
                var copy = await cache.For(stamp, () => db.SiteAskText("fantasy_points_doc", new { }, token));
                var sub = await db.SiteAsk<JsonElement>("my_subscription", new { }, token);
                var entitled = !(sub.TryGetProperty("paywall", out var pw) && pw.ValueKind == JsonValueKind.True)
                               || (sub.TryGetProperty("subscriber", out var s) && s.ValueKind == JsonValueKind.True);
                using var parsed = JsonDocument.Parse(copy.Plain);
                var doc = parsed.RootElement.TryGetProperty("doc", out var d) ? d : parsed.RootElement;
                var (round, kickoff, rows) = Read(doc);
                return Results.Json(new Answer(true, round, kickoff, entitled, rows.Count, entitled ? rows : Locked(rows)), Database.Json);
            }
            catch (Exception e) when (e is DatabaseException or HttpRequestException or TaskCanceledException or JsonException or KeyNotFoundException or InvalidOperationException)
            {
                return Results.Json(new { ok = false, error = "Couldn't reach the database just now." }, Database.Json);
            }
        });
    }
}
