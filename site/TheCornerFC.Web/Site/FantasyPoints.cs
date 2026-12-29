using System.IO.Compression;
using System.Text;
using System.Text.Json;
using TheCornerFC.Web.Data;

namespace TheCornerFC.Web.Site;

// The Fantasy points page's data (/fantasy-points, T-104): every Premier League player's expected
// points by gameweek, for anyone, signed in or not (owner's decisions 2026-11-23 and 2026-12-23). It is never written
// into a page: the visitor's browser asks /fantasy/points. Each ask checks the visitor with the
// database (FantasyDoor.Open: fantasy_points_stamp, about 100 bytes); the document itself
// (about 1 MB) is the same for everyone, so the server keeps one copy, gzipped once, and asks for
// it again only when the stamp says the nightly export has changed it
// (db/migrations/20261223_fantasy_points_signed_out.sql).
public sealed class FantasyPointsCache
{
    public sealed record Copy(string Stamp, byte[] Plain, byte[] Gzipped);
    readonly SemaphoreSlim one = new(1, 1);
    Copy? kept;

    public Copy? Kept => kept;

    // After a restart the copy is empty, and the first visitor to Fantasy points (or Who starts)
    // would wait while it is fetched. So the first signed-in visit to any page fetches it in the
    // background, with that visitor's own token, the same two asks the page itself would make
    // (owner's decision 2026-12-22). Once kept, this does nothing; a failed fetch lets the next visit try.
    int priming;
    public void Prime(Database db, string token)
    {
        if (kept is not null || Interlocked.CompareExchange(ref priming, 1, 0) != 0) return;
        _ = Task.Run(async () =>
        {
            try
            {
                var check = await db.SiteAsk<JsonElement>("fantasy_points_stamp", new { }, token);
                if (check.TryGetProperty("ok", out var ok) && ok.ValueKind == JsonValueKind.True)
                    await For(check.TryGetProperty("updated_at", out var u) ? u.ToString() : "",
                        () => db.SiteAskText("fantasy_points_doc", new { }, token));
            }
            catch (Exception e) when (e is DatabaseException or HttpRequestException or TaskCanceledException or JsonException) { }
            finally { Volatile.Write(ref priming, 0); }
        });
    }

    // The document for this stamp: the one kept, or asked for (by one request at a time)
    public async Task<Copy> For(string stamp, Func<Task<string>> fetch)
    {
        if (kept is { } k && k.Stamp == stamp) return k;
        await one.WaitAsync();
        try
        {
            if (kept is { } again && again.Stamp == stamp) return again;
            var text = await fetch();
            var plain = Encoding.UTF8.GetBytes(text);
            using var packed = new MemoryStream();
            using (var gz = new GZipStream(packed, CompressionLevel.Optimal, leaveOpen: true)) gz.Write(plain);
            var copy = new Copy(StampOf(text) ?? stamp, plain, packed.ToArray());
            // (a document answered as not ok isn't kept: the next ask tries again)
            if (OkOf(text)) kept = copy;
            return copy;
        }
        finally { one.Release(); }
    }

    static string? StampOf(string text)
    {
        try { return JsonDocument.Parse(text).RootElement.TryGetProperty("updated_at", out var u) ? u.ToString() : null; }
        catch (JsonException) { return null; }
    }
    static bool OkOf(string text)
    {
        try { return JsonDocument.Parse(text).RootElement.TryGetProperty("ok", out var ok) && ok.ValueKind == JsonValueKind.True; }
        catch (JsonException) { return false; }
    }

    // Home's captain: the player with the most expected points in the next round, asked for by the
    // browser once Home is up (fantasy figures are never written into a page), with his club's shirt
    public static object? Captain(JsonElement doc, KitsDoc? kits) =>
        WhoStarts.Read(doc).Rows.FirstOrDefault(r => r.Points is > 0) is not { } top ? null : new
        {
            ok = true, name = top.Name, points = Js.ToFixed(top.Points!.Value, 1), home = top.Home, opponent = FrontPage.Brief(top.Opponent),
            shirt = Shirts.BigText(Shirts.For(top.Team, top.TeamId is { } id ? kits?.Kit(id) : null)),
        };

    public static void Map(WebApplication app)
    {
        app.MapGet("/fantasy/captain", async (HttpContext c, Database db, FantasyPointsCache cache) =>
        {
            var (stamp, no) = await FantasyDoor.Open(c, db);
            if (no is not null) return no;
            try
            {
                var copy = await cache.For(stamp, () => db.SiteAskText("fantasy_points_doc", new { }, Visitor.Of(c).Token));
                using var doc = JsonDocument.Parse(copy.Plain);
                return Results.Json((doc.RootElement.TryGetProperty("doc", out var d) ? Captain(d, await db.KeptDocOrNull<KitsDoc>("kits")) : null) ?? new { ok = false }, Database.Json);
            }
            catch (Exception e) when (e is DatabaseException or HttpRequestException or TaskCanceledException or JsonException or KeyNotFoundException)
            {
                return Results.Json(new { ok = false }, Database.Json);
            }
        });
        app.MapGet("/fantasy/points", async (HttpContext c, Database db, FantasyPointsCache cache) =>
        {
            var (stamp, no) = await FantasyDoor.Open(c, db);
            c.Response.Headers.Vary = "Accept-Encoding";
            if (no is not null) return no;
            try
            {
                var copy = await cache.For(stamp, () => db.SiteAskText("fantasy_points_doc", new { }, Visitor.Of(c).Token));
                if (c.Request.Headers.AcceptEncoding.ToString().Contains("gzip", StringComparison.OrdinalIgnoreCase))
                {
                    c.Response.Headers.ContentEncoding = "gzip";
                    return Results.Bytes(copy.Gzipped, "application/json");
                }
                return Results.Bytes(copy.Plain, "application/json");
            }
            catch (Exception e) when (e is DatabaseException or HttpRequestException or TaskCanceledException or JsonException)
            {
                return Results.Json(new { ok = false, error = "Couldn't reach the database just now." }, Database.Json);
            }
        });
    }
}
