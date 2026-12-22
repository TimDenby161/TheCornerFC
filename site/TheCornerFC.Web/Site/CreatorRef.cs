using System.Text.RegularExpressions;
using TheCornerFC.Web.Data;

namespace TheCornerFC.Web.Site;

// Creator links (the owner's creator deal, 2026-12-10; db/migrations/20261222_creator_refs.sql): a
// creator is paid only for the people who sign up from their own link (thecornerfc.com/?ref=name)
// and stay paying past the free trial. A signed-out visitor who arrives with ?ref= keeps that name in
// a cookie for 30 days, the first one only (a later link doesn't replace it). An email sign-up takes
// it in its details, which the database records as the account is made; a Google sign-up claims it
// on its first page back (referral_claim, which only a new account can do), and the cookie goes.
// The checkout reads it back for Stripe's metadata (my_referral). It holds the creator's name and
// nothing about the visitor.
public static partial class CreatorRef
{
    public const string Cookie = "fc_ref";
    public static readonly TimeSpan Life = TimeSpan.FromDays(30);

    [GeneratedRegex("^[a-z0-9_-]{1,32}$")]
    private static partial Regex NameRule();

    // A creator's name as kept: lower case, letters, digits, - and _, up to 32; anything else is none
    public static string? Clean(string? name) =>
        name?.Trim().ToLowerInvariant() is { } n && NameRule().IsMatch(n) ? n : null;

    public static string? Kept(HttpRequest request) => Clean(request.Cookies[Cookie]);

    static CookieOptions Options(HttpRequest request, TimeSpan life) => new()
    {
        HttpOnly = true, Secure = request.IsHttps, SameSite = SameSiteMode.Lax, Path = "/", MaxAge = life, IsEssential = true,
    };

    // On every page, after the session is known
    public static async Task Note(HttpContext context, Visitor visitor)
    {
        var request = context.Request;
        if (!HttpMethods.IsGet(request.Method)) return;
        var kept = Kept(request);
        if (!visitor.SignedIn)
        {
            // first touch wins; the answer that sets it isn't kept by Cloudflare or the browser
            if (kept is null && Clean(request.Query["ref"].ToString()) is { } name)
            {
                context.Response.Cookies.Append(Cookie, name, Options(request, Life));
                context.Response.OnStarting(() => { context.Response.Headers.CacheControl = "private, no-store"; return Task.CompletedTask; });
            }
            return;
        }
        // Signed in with a name kept: a new account takes it (the database refuses an old one), and
        // either way the cookie has done its work. Kept if the database couldn't be asked.
        if (request.Cookies.ContainsKey(Cookie) && visitor.Token is { } token)
        {
            if (kept is not null)
            {
                try { await context.RequestServices.GetRequiredService<Database>().SiteAsk<bool>("referral_claim", new { p_ref = kept }, token); }
                catch (Exception e) when (e is DatabaseException or HttpRequestException or TaskCanceledException or System.Text.Json.JsonException) { return; }
            }
            context.Response.Cookies.Delete(Cookie, Options(request, TimeSpan.Zero));
        }
    }

    // The account's creator, for the checkout's metadata; none if it has none or can't be asked
    public static async Task<string?> Of(Database db, string token)
    {
        try { return Clean(await db.SiteAsk<string?>("my_referral", new { }, token)); }
        catch (Exception e) when (e is DatabaseException or HttpRequestException or TaskCanceledException or System.Text.Json.JsonException) { return null; }
    }
}
