using Microsoft.AspNetCore.Html;
using TheCornerFC.Web.Data;

namespace TheCornerFC.Web.Site;

// The Premier League clubs' shirts for the two fantasy pages, drawn once each: the page's own script
// draws its players and points to these by the club's number (Shirt in PlannerParts.tsx). Only the
// shirts are written here, never a fantasy figure.
public static class FantasyShirts
{
    const int PremierLeague = 39;

    public static async Task<IHtmlContent> Defs(Database db)
    {
        try
        {
            var siteTask = db.KeptDoc<SiteDoc>("site");
            var ranksTask = db.KeptDoc<Rankings>("rankings");
            var kitsTask = db.KeptDocOrNull<KitsDoc>("kits");
            await Task.WhenAll(siteTask, ranksTask, kitsTask);
            return new HtmlString("<svg class=\"shirt-defs\" width=\"0\" height=\"0\" aria-hidden=\"true\" focusable=\"false\">" + string.Concat(
                Clubs.From(ranksTask.Result).Where(c => c.League == PremierLeague)
                    .Select(c => Shirts.Symbol($"fs-{c.Team}", Shirts.For(siteTask.Result.TeamName(c.Team), kitsTask.Result?.Kit(c.Team))))) + "</svg>");
        }
        // (without them the script draws each club's shirt in its plain colours)
        catch (Exception e) when (e is DatabaseException or HttpRequestException or TaskCanceledException) { return HtmlString.Empty; }
    }
}
