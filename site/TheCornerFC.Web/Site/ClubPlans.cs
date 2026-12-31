using TheCornerFC.Web.Data;

namespace TheCornerFC.Web.Site;

public static class ClubPlans
{
    // Only edits travel to storage. Look up ratings afresh with the current visitor's access.
    public sealed record Addition(long Id, string Name, string? Position, int? Team, string? From, int? Age);
    // Start: the window a move happens in, 2027 for that summer and 2026.5 for the January before it
    public sealed record Change(string? Move, string? Position, int? Wage, string? Expiry, Addition? Added, bool? NoWage, double? Start = null);
    public sealed record Saved(Dictionary<long, Change> Plan, Guid? Revision);
    public sealed record Write(string Account, Dictionary<long, Change> Plan, Guid? Previous, Guid Revision);

    public sealed record Ability(double? Score, string? Basis);

    public static Ability Assess(Player p)
    {
        if (p.Locked) return new(null, null);
        if (p.Rank is double rank)
            return new(rank, p.Estimated?.Contains(0) == true ? "Season estimate from the age curve" : null);
        if (p.Seasons?.FirstOrDefault() is double season) return new(season, "Season estimate from the age curve");
        // Rough age-group medians for young professionals in League One and League Two.
        // Chesterfield's two academy additions have neither a player history nor a confirmed age.
        if (p.Seasons?.FirstOrDefault(value => value.HasValue) is double past)
            return new(past, "Last available season rating carried forward");
        if (p.Id is -134501 or -134502 || (p.League is 41 or 42 && p.Age is <= 19))
            return new(p.Position == "GK" ? 55 : 54, "Academy estimate based on young League One and League Two players");
        return new(null, null);
    }

    // flagcdn code for a nationality, as the players table finds it.
    public static string? FlagCode(string? nat) => nat is { Length: > 0 }
        ? Names.FlagCodes.GetValueOrDefault(ClubTable.CountryDisplay(nat)) ?? Names.FlagCodes.GetValueOrDefault(nat) : null;

    // His 0 to 100 skill scores, to set the players of one position side by side. The database holds
    // them back from a visitor without a subscription (2026-10-23), so there are none to send.
    public static Dictionary<string, int>? SkillsOf(Player p)
    {
        if (p.Locked || p.Skills is null) return null;
        var scores = Players.AllSkills.Select(s => (s.Key, Score: Players.SkillScore(p.Skills, s.Key))).Where(s => s.Score is not null)
            .ToDictionary(s => s.Key, s => Math.Clamp(Js.RoundInt(s.Score!.Value), 0, 100));
        return scores.Count > 0 ? scores : null;
    }

    public static object Profile(Player p, SiteDoc site, ClubLoan? loan = null, int[]? born = null)
    {
        var ability = Assess(p);
        var deal = Pages.ClubTabs.PlannerModel.Reported(p.Id);
        return new
        {
            contract = deal is null ? null : new { club = deal.Club, expiry = deal.Expiry, wage = deal.Wage, label = deal.Source ?? "Capology", source = deal.Link },
            id = p.Id, name = p.Name, age = p.Age, born, flag = FlagCode(p.Nationality), position = p.Position, team = p.Team,
            loanFrom = loan?.Host == p.Team ? loan?.ParentName : null,
            loanParent = loan?.Host == p.Team ? loan?.Parent : null, loanTerm = loan?.Term,
            from = p.Team is int id ? site.TeamName(id) : null,
            rating = ability.Score, estimate = ability.Basis, locked = p.Locked, order = p.Ord,
            cover = p.Positions12m, future = p.Locked ? null : p.Future, skills = SkillsOf(p)
        };
    }

    public sealed record Preference(string Account, int? Club);

    public static void Map(WebApplication app)
    {
        app.MapPost("/club-planner/preference", async (HttpContext c, Database db, AuthClient auth, Preference body) =>
        {
            c.Response.Headers.CacheControl = "private, no-store";
            var visitor = Visitor.Of(c);
            if (visitor.Token is not { } token || visitor.UserId != body.Account) return Results.Text("Sign in again", statusCode: 401);
            if (body.Club is int club && !Clubs.From(await db.KeptDoc<Rankings>("rankings")).Any(x => x.Team == club))
                return Results.Text("Invalid club", statusCode: 400);
            var result = await auth.UpdateData(token, new { planner_club = body.Club });
            return result.Ok ? Results.Ok() : Results.Text("Could not save preference", statusCode: 503);
        });
        app.MapPost("/club-planner/{club:int}/save", async (int club, HttpContext c, Database db, Write body) =>
        {
            c.Response.Headers.CacheControl = "private, no-store";
            var visitor = Visitor.Of(c);
            if (visitor.Token is not { } token || visitor.UserId != body.Account) return Results.Text("Sign in again", statusCode: 401);
            if (club <= 0 || body.Revision == Guid.Empty || body.Plan is null || body.Plan.Count > 300 ||
                body.Plan.Any(kv => kv.Value is null || kv.Value.Added is { } a &&
                    (a.Id != kv.Key || string.IsNullOrWhiteSpace(a.Name) || a.Name.Length > 100)))
                return Results.Text("Invalid plan", statusCode: 400);
            if (!Pages.ClubTabs.PlannerModel.Plans(await Pages.Subscription.Of(db, c)))
                return Results.Text("Subscribers only", statusCode: 403);
            var ok = await db.SiteAsk<bool>("club_plan_save", new
            {
                p_club = club, p_plan = body.Plan, p_previous = body.Previous, p_revision = body.Revision
            }, token);
            return ok ? Results.Json(new { ok }) : Results.Text("Reload the plan", statusCode: 409);
        }).WithMetadata(new Microsoft.AspNetCore.Mvc.RequestSizeLimitAttribute(49152));
    }
}
