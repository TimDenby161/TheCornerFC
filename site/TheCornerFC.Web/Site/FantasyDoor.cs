using System.Security.Cryptography;
using System.Text;
using System.Text.Json;
using TheCornerFC.Web.Data;

namespace TheCornerFC.Web.Site;

// Who may read the fantasy points and look up a team: anyone, signed in or not (owner's decision
// 2026-12-23; db/migrations/20261223_fantasy_points_signed_out.sql). The database still decides:
// until that migration is applied it turns signed-out visitors away, and they are told to sign in.
public static class FantasyDoor
{
    public const string SignIn = "Sign in to see this";
    static IResult Refused(string error, int status = 200) => Results.Json(new { ok = false, error }, Database.Json, statusCode: status);

    // The points document's stamp (when it last changed) for this visitor, or the answer that turns
    // them away. A signed-in visitor is checked with their own token; signed-out ones share one
    // answer, kept a minute.
    public static async Task<(string Stamp, IResult? No)> Open(HttpContext c, Database db)
    {
        c.Response.Headers.CacheControl = "private, no-store";
        var token = Visitor.Of(c).Token;
        try
        {
            var check = await db.AskAs<JsonElement>(token, "fantasy_points_stamp", new { });
            if (check.ValueKind != JsonValueKind.Object || !check.TryGetProperty("ok", out var ok) || ok.ValueKind != JsonValueKind.True)
                return ("", Refused(SignIn, token is null ? 401 : 200));
            return (check.TryGetProperty("updated_at", out var u) ? u.ToString() : "", null);
        }
        catch (DatabaseException e) when (token is null && e.Status is 401 or 403 or 404) { return ("", Refused(SignIn, 401)); }
        catch (Exception e) when (e is DatabaseException or HttpRequestException or TaskCanceledException or JsonException)
        {
            return ("", Refused("Couldn't reach the database just now."));
        }
    }

    // The visitor as the lookups are counted: a hash of their sign-in, or signed out of their
    // address, made with a secret that goes when the server restarts. Neither itself is kept.
    static readonly byte[] Secret = RandomNumberGenerator.GetBytes(32);
    public static string Who(HttpContext c)
    {
        var who = Visitor.Of(c).Token ?? $"ip:{c.Request.Headers["CF-Connecting-IP"].FirstOrDefault() ?? c.Connection.RemoteIpAddress?.ToString()}";
        return Convert.ToHexString(HMACSHA256.HashData(Secret, Encoding.UTF8.GetBytes(who)));
    }
}
