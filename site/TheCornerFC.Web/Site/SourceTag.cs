using TheCornerFC.Web.Data;

namespace TheCornerFC.Web.Site;

// Where visitors come from (db/migrations/20261222_xi_email_and_sources.sql): a link the owner
// posts carries ?src= (x-ad-bd, x-post, x-reply, ig-bio, ig-reel, email), beside a creator's ?ref=
// (CreatorRef.cs, the same rules). A signed-out visitor who arrives with one keeps the first in a
// cookie for 30 days and the landing is counted once (src_landing); an email sign-up takes it in its
// details and a Google sign-up claims it on its first page back (source_claim), then the cookie goes.
// The deadline-day email box sends it too. It holds the post's label and nothing about the visitor.
public static class SourceTag
{
    public const string Cookie = "fc_src";

    // The line-up record's own ?src= (Pages/Lineups.cshtml.cs: live or reconstructed), not a posted link
    static readonly string[] PageTabs = ["history", "live"];

    public static string? Clean(string? src) =>
        CreatorRef.Clean(src) is { } tag && !PageTabs.Contains(tag) ? tag : null;

    public static string? Kept(HttpRequest request) => Clean(request.Cookies[Cookie]);

    static CookieOptions Options(HttpRequest request, TimeSpan life) => new()
    {
        HttpOnly = true, Secure = request.IsHttps, SameSite = SameSiteMode.Lax, Path = "/", MaxAge = life, IsEssential = true,
    };

    static bool Failed(Exception e) =>
        e is DatabaseException or HttpRequestException or TaskCanceledException or System.Text.Json.JsonException;

    // On every page, after the session is known
    public static async Task Note(HttpContext context, Visitor visitor)
    {
        var request = context.Request;
        if (!HttpMethods.IsGet(request.Method)) return;
        var kept = Kept(request);
        var db = context.RequestServices.GetRequiredService<Database>();
        if (!visitor.SignedIn)
        {
            if (kept is null && Clean(request.Query["src"].ToString()) is { } src)
            {
                context.Response.Cookies.Append(Cookie, src, Options(request, CreatorRef.Life));
                context.Response.OnStarting(() => { context.Response.Headers.CacheControl = "private, no-store"; return Task.CompletedTask; });
                try { await db.SiteAsk<System.Text.Json.JsonElement>("src_landing", new { p_src = src }); }
                catch (Exception e) when (Failed(e)) { }
            }
            return;
        }
        if (request.Cookies.ContainsKey(Cookie) && visitor.Token is { } token)
        {
            if (kept is not null)
            {
                try { await db.SiteAsk<bool>("source_claim", new { p_src = kept }, token); }
                catch (Exception e) when (Failed(e)) { return; }
            }
            context.Response.Cookies.Delete(Cookie, Options(request, TimeSpan.Zero));
        }
    }
}
