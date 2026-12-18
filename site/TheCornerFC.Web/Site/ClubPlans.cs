using TheCornerFC.Web.Data;

namespace TheCornerFC.Web.Site;

public static class ClubPlans
{
    // Only edits travel to storage. Look up ratings afresh with the current visitor's access.
    public sealed record Addition(long Id, string Name, string? Position, int? Team, string? From, int? Age);
    public sealed record Change(string? Move, string? Position, int? Wage, string? Expiry, Addition? Added, bool? NoWage);
    public sealed record Saved(Dictionary<long, Change> Plan, Guid? Revision);
    public sealed record Write(string Account, Dictionary<long, Change> Plan, Guid? Previous, Guid Revision);

    public static object Profile(Player p, SiteDoc site, ClubLoan? loan = null) => new
    {
        id = p.Id, name = p.Name, age = p.Age, position = p.Position, team = p.Team,
        loanFrom = loan?.Host == p.Team ? loan?.ParentName : null,
        loanParent = loan?.Host == p.Team ? loan?.Parent : null, loanTerm = loan?.Term,
        from = p.Team is int id ? site.TeamName(id) : null,
        rating = p.Locked ? null : p.Rank, future = p.Locked ? null : p.Future
    };

    public static void Map(WebApplication app)
    {
        app.MapPost("/club-planner/{club:int}/save", async (int club, HttpContext c, Database db, Write body) =>
        {
            c.Response.Headers.CacheControl = "private, no-store";
            var visitor = Visitor.Of(c);
            if (visitor.Token is not { } token || visitor.UserId != body.Account) return Results.Text("Sign in again", statusCode: 401);
            if (club <= 0 || body.Revision == Guid.Empty || body.Plan is null || body.Plan.Count > 300 ||
                body.Plan.Any(kv => kv.Value is null || kv.Value.Added is { } a &&
                    (a.Id != kv.Key || string.IsNullOrWhiteSpace(a.Name) || a.Name.Length > 100)))
                return Results.Text("Invalid plan", statusCode: 400);
            var ok = await db.SiteAsk<bool>("club_plan_save", new
            {
                p_club = club, p_plan = body.Plan, p_previous = body.Previous, p_revision = body.Revision
            }, token);
            return ok ? Results.Json(new { ok }) : Results.Text("Reload the plan", statusCode: 409);
        }).WithMetadata(new Microsoft.AspNetCore.Mvc.RequestSizeLimitAttribute(49152));
    }
}
