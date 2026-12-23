using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.RazorPages;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages;

public sealed class ClubPlannerModel(Database db) : PageModel
{
    public int[] Saved { get; private set; } = [];
    // the highest-ranked players, as Home lists them (the same kept answer): what a plan could sign
    public List<Home.PlayerRow>? Stars { get; private set; }

    public int? Preferred { get; private set; }
    public string? Account { get; private set; }

    public async Task<IActionResult> OnGetAsync(bool change = false)
    {
        var visitor = Visitor.Of(HttpContext);
        if (visitor.Token is not { } token) { await Load(); return Page(); }
        Response.Headers.CacheControl = "private, no-store";
        Account = visitor.UserId;
        Preferred = await db.PlannerClub(token, HttpContext.RequestAborted);
        Saved = await db.SiteAsk<int[]>("club_plan_get", new { }, token);
        if (!change)
        {
            var clubs = Clubs.From(await db.KeptDoc<Rankings>("rankings")).Select(c => c.Team).ToHashSet();
            var club = Preferred is int id && clubs.Contains(id) ? id : Saved.FirstOrDefault(clubs.Contains);
            if (club > 0) return Redirect($"/club/{club}/planner");
        }
        await Load();
        return Page();

        async Task Load() => Stars = (await Home.Players(db, await db.KeptDoc<SiteDoc>("site")))?.Take(3).ToList();
    }

    public async Task<IActionResult> OnGetTargetsAsync(string? ids)
    {
        var players = ids?.Split(',') ?? [];
        if (players.Length is 0 or > 300 || players.Any(id => !int.TryParse(id, out var n) || n <= 0))
            return BadRequest();
        var site = await db.KeptDoc<SiteDoc>("site");
        var answer = await db.SiteAsk<PlayersAnswer>("site_players",
            new { p_ids = players.Select(int.Parse).ToArray(), p_limit = players.Length }, Visitor.Of(HttpContext).Token);
        var born = await db.KeptDocOrNull<BornDoc>("born");
        return new JsonResult(ClubData.Players(site, answer.Rows).Select(p => ClubPlans.Profile(p, site, born: born?.For(p.Id))));
    }

    public async Task<IActionResult> OnGetSuggestionsAsync(int club, string? position, int season = 0)
    {
        if (season is < 0 or > 4 || club <= 0 || position is not { Length: >= 2 and <= 4 } || !position.All(char.IsAsciiLetterUpper))
            return BadRequest();
        var site = await db.KeptDoc<SiteDoc>("site");
        var clubs = Clubs.From(await db.KeptDoc<Rankings>("rankings")).OrderByDescending(c => c.Current).ToList();
        var place = clubs.FindIndex(c => c.Team == club) + 1;
        var answer = await db.AskAs<PlayersAnswer>(Visitor.Of(HttpContext).Token, "site_players", new
        {
            p_age = new[] { 16, 25 }, p_positions = new[] { position },
            p_crank = new int?[] { Math.Max(1, place - 10), null }, p_limit = 30, p_sort = $"f{season}"
        });
        var born = await db.KeptDocOrNull<BornDoc>("born");
        return new JsonResult(ClubData.Players(site, answer.Rows).Where(p => p.Team != club)
            .Select(p => ClubPlans.Profile(p, site, born: born?.For(p.Id))));
    }

    public async Task<IActionResult> OnGetSearchAsync(string? q)
    {
        var query = q?.Trim().ToLowerInvariant();
        if (query is not { Length: >= 2 and <= 80 }) return BadRequest();
        var site = await db.KeptDoc<SiteDoc>("site");
        var answer = await db.AskAs<PlayersAnswer>(Visitor.Of(HttpContext).Token, "site_players",
            new { p_q = query, p_limit = 12 });
        var born = await db.KeptDocOrNull<BornDoc>("born");
        return new JsonResult(ClubData.Players(site, answer.Rows).Select(p => ClubPlans.Profile(p, site, born: born?.For(p.Id))));
    }
}
