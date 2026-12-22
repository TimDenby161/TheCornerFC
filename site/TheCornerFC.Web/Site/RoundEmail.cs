using System.Text.Json;
using TheCornerFC.Web.Data;

namespace TheCornerFC.Web.Site;

// The round email (T-116, db/migrations/20261130_round_email.sql): an email before each Premier
// League round to the accounts that asked for it, sent by the daily report's workflow
// (thecornerfc/pipeline/round_email.py). Here: the signed-in visitor's answer and switch
// (/email/prefs, asked with their own token), and unsubscribing with the token in the email.
//
// Unsubscribing has two addresses. The email's link opens a page with one button
// (/email/unsubscribe, Pages/EmailUnsubscribe.cshtml), so a mail scanner that opens links can't turn
// it off. The button, and mail apps' one-click unsubscribe (the List-Unsubscribe-Post header, sent
// from the mail provider's servers with no Origin), post to /email/stop: the one address besides
// Stripe's webhook that takes a post from outside the site (Core's Sessions.cs, site/lib/Core). It can only turn the
// email off, and only for the account whose random token it is given.
public static class RoundEmail
{
    public const string StopPath = "/email/stop";
    const string NoStore = "private, no-store";

    static IResult Json(object? o, int status = 200) => Results.Json(o, Database.Json, statusCode: status);
    static bool Failed(Exception e) => e is DatabaseException or HttpRequestException or TaskCanceledException or JsonException;

    public static Guid? Token(HttpContext c) => Guid.TryParse(c.Request.Query["t"], out var t) ? t : null;

    // Which email a link stops: the round email (no k); the emails about the player's own games
    // (k=results): the results email (T-123, thecornerfc/pipeline/results_email.py), the news of
    // their leagues and challenges (T-124, game_news.py) and the season email (T-126), which share a
    // token and an off switch; or the site news (k=news, T-127, site_news.py), with its own
    public enum Kind { Round, Results, News, Xi }
    public static Kind KindOf(HttpContext c) => c.Request.Query["k"].ToString() switch
    {
        "results" => Kind.Results,
        "news" => Kind.News,
        "xi" => Kind.Xi,     // the deadline-day email list (Site/XiEmail.cs)
        _ => Kind.Round,
    };
    public static string Name(Kind k) => k switch
    {
        Kind.Results => "results and news emails",
        Kind.News => "site news",
        Kind.Xi => "deadline-day predicted XIs",
        _ => "round email",
    };
    public static string Query(Kind k) => k switch { Kind.Results => "&k=results", Kind.News => "&k=news", Kind.Xi => "&k=xi", _ => "" };
    static string StopFunction(Kind k) => k switch
    {
        Kind.Results => "email_results_stop",
        Kind.News => "email_site_news_stop",
        Kind.Xi => "xi_list_stop",
        _ => "email_unsubscribe",
    };

    public static void Map(WebApplication app)
    {
        app.MapGet("/email/prefs", async (HttpContext c, Database db) =>
        {
            c.Response.Headers.CacheControl = NoStore;
            if (Visitor.Of(c).Token is not { } token) return Json(new { ok = false, error = "Sign in first" }, 401);
            try { return Json(await db.SiteAsk<JsonElement>("email_prefs_get", new { }, token)); }
            catch (Exception e) when (Failed(e)) { return Json(new { ok = false, error = "Couldn't reach the database just now." }); }
        });

        // {"weekly": true|false}
        app.MapPost("/email/prefs", async (HttpContext c, Database db) =>
        {
            c.Response.Headers.CacheControl = NoStore;
            if (Visitor.Of(c).Token is not { } token) return Json(new { ok = false, error = "Sign in first" }, 401);
            bool? weekly = null;
            try
            {
                var b = (await JsonDocument.ParseAsync(c.Request.Body)).RootElement;
                if (b.ValueKind == JsonValueKind.Object && b.TryGetProperty("weekly", out var w) && w.ValueKind is JsonValueKind.True or JsonValueKind.False)
                    weekly = w.GetBoolean();
            }
            catch (JsonException) { }
            if (weekly is null) return Json(new { ok = false, error = "Say yes or no" }, 400);
            try { return Json(await db.SiteAsk<JsonElement>("email_prefs_set", new { p_weekly = weekly }, token)); }
            catch (Exception e) when (Failed(e)) { return Json(new { ok = false, error = "Couldn't reach the database: nothing was changed." }); }
        });

        // The site news's switch (T-127): {"news": true|false}
        app.MapGet("/email/news", async (HttpContext c, Database db) =>
        {
            c.Response.Headers.CacheControl = NoStore;
            if (Visitor.Of(c).Token is not { } token) return Json(new { ok = false, error = "Sign in first" }, 401);
            try { return Json(await db.SiteAsk<JsonElement>("email_site_news_get", new { }, token)); }
            catch (Exception e) when (Failed(e)) { return Json(new { ok = false, error = "Couldn't reach the database just now." }); }
        });

        app.MapPost("/email/news", async (HttpContext c, Database db) =>
        {
            c.Response.Headers.CacheControl = NoStore;
            if (Visitor.Of(c).Token is not { } token) return Json(new { ok = false, error = "Sign in first" }, 401);
            bool? news = null;
            try
            {
                var b = (await JsonDocument.ParseAsync(c.Request.Body)).RootElement;
                if (b.ValueKind == JsonValueKind.Object && b.TryGetProperty("news", out var w) && w.ValueKind is JsonValueKind.True or JsonValueKind.False)
                    news = w.GetBoolean();
            }
            catch (JsonException) { }
            if (news is null) return Json(new { ok = false, error = "Say yes or no" }, 400);
            try { return Json(await db.SiteAsk<JsonElement>("email_site_news_set", new { p_on = news }, token)); }
            catch (Exception e) when (Failed(e)) { return Json(new { ok = false, error = "Couldn't reach the database: nothing was changed." }); }
        });

        // Turns the email off for the token's account. From the page's button: back to the page,
        // which says so. From a mail app: a plain answer.
        app.MapPost(StopPath, async (HttpContext c, Database db) =>
        {
            c.Response.Headers.CacheControl = NoStore;
            var token = Token(c);
            var kind = KindOf(c);
            var k = Query(kind);
            var fromPage = c.Request.HasFormContentType && c.Request.Form["from"] == "page";
            try
            {
                if (token is { } t)
                    await db.SiteAsk<JsonElement>(StopFunction(kind), new { p_token = t });
            }
            catch (Exception e) when (Failed(e))
            {
                return fromPage ? Results.Redirect($"/email/unsubscribe?t={token}{k}&failed=1") : Results.Text("Couldn't reach the database just now: please try again.", statusCode: 503);
            }
            return fromPage ? Results.Redirect($"/email/unsubscribe?done=1{k}") : Results.Text($"Unsubscribed: you won't get the {Name(kind)} again.");
        });
    }
}
