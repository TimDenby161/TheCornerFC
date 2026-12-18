using Microsoft.AspNetCore.Mvc;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages.ClubTabs;

public sealed class PlannerModel(Database db) : ClubPageModel(db)
{
    public object? Props { get; private set; }

    protected override async Task<IActionResult?> Load()
    {
        if (SquadPlayers is null) return null;
        ClubPlans.Saved? saved = null;
        List<Player> targets = [];
        if (Visitor.Token is { } token)
        {
            try
            {
                saved = await Db.SiteAsk<ClubPlans.Saved>("club_plan_get", new { p_club = C.Id }, token);
                var ids = saved.Plan.Where(kv => kv.Value.Added != null && kv.Key is > 0 and <= int.MaxValue)
                    .Select(kv => (int)kv.Key).ToArray();
                if (ids.Length > 0)
                {
                    var answer = await Db.SiteAsk<PlayersAnswer>("site_players", new { p_ids = ids, p_limit = ids.Length }, token);
                    targets = ClubData.Players(C.Site, answer.Rows);
                }
            }
            catch (Exception e) when (e is DatabaseException or HttpRequestException or TaskCanceledException or System.Text.Json.JsonException)
            {
                return null; // never replace an unread plan with a blank one
            }
        }
        Props = new
        {
            club = C.Id, account = Visitor.UserId, saved,
            years = C.Site.PlayerFutureSeasons ?? [],
            targets = targets.Select(p => ClubPlans.Profile(p, C.Site)),
            players = SquadPlayers.Select(p => ClubPlans.Profile(p, C.Site))
        };
        return null;
    }
}
