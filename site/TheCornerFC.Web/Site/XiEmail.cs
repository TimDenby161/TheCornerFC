using System.Text.Json;
using TheCornerFC.Web.Data;

namespace TheCornerFC.Web.Site;

// The deadline-day email list (db/migrations/20261222_xi_email_and_sources.sql): the box on the home
// page, Predicted line-ups and Beat the Model (Pages/Shared/_XiEmailBox.cshtml) takes an email
// address, signed in or not. Double opt-in: the job (thecornerfc/pipeline/xi_email.py) sends one
// confirmation email; its link opens /email/xi?t=..., a page with one button (so a mail scanner that
// opens links confirms nothing) that posts here. Confirmed addresses get two free predicted XIs about
// 24 hours before each FPL deadline; the unsubscribe link is the other emails' (/email/stop?k=xi).
// Both posts come from the site's own pages.
public static class XiEmail
{
    public const string JoinPath = "/email/xi/join";
    public const string ConfirmPath = "/email/xi/confirm";
    public const string PagePath = "/email/xi";

    static bool Failed(Exception e) => e is DatabaseException or HttpRequestException or TaskCanceledException or JsonException;

    // The address as the database takes it; anything clearly not one is refused before asking
    public static string? Address(string? email)
    {
        var e = email?.Trim();
        if (e is null || e.Length < 6 || e.Length > 254 || e.Any(char.IsWhiteSpace)) return null;
        var at = e.IndexOf('@');
        if (at <= 0 || at != e.LastIndexOf('@')) return null;
        var dot = e.LastIndexOf('.');
        return dot > at + 1 && dot < e.Length - 2 ? e.ToLowerInvariant() : null;
    }

    public static void Map(WebApplication app)
    {
        app.MapPost(JoinPath, async (HttpContext c, Database db) =>
        {
            c.Response.Headers.CacheControl = "private, no-store";
            if (!c.Request.HasFormContentType) return Results.Redirect($"{PagePath}?bad=1");
            var form = await c.Request.ReadFormAsync();
            // the hidden field people leave empty and form-filling robots don't: told it worked
            if (!string.IsNullOrEmpty(form["website"])) return Results.Redirect($"{PagePath}?sent=1");
            if (Address(form["email"]) is not { } email) return Results.Redirect($"{PagePath}?bad=1");
            try { await db.SiteAsk<JsonElement>("xi_list_join", new { p_email = email, p_src = SourceTag.Kept(c.Request) }); }
            catch (Exception e) when (Failed(e)) { return Results.Redirect($"{PagePath}?failed=1"); }
            return Results.Redirect($"{PagePath}?sent=1");
        });

        app.MapPost(ConfirmPath, async (HttpContext c, Database db) =>
        {
            c.Response.Headers.CacheControl = "private, no-store";
            if (RoundEmail.Token(c) is not { } t) return Results.Redirect($"{PagePath}?gone=1");
            bool ok;
            try { ok = await db.SiteAsk<bool>("xi_list_confirm", new { p_token = t }); }
            catch (Exception e) when (Failed(e)) { return Results.Redirect($"{PagePath}?t={t}&failed=1"); }
            return Results.Redirect(ok ? $"{PagePath}?done=1" : $"{PagePath}?gone=1");
        });
    }
}
