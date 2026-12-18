using System.Text.Json;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.RazorPages;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages.ClubTabs;

public sealed class PlannerModel(Database db) : PageModel
{
    public sealed record Contract(int Club, DateOnly Expiry, int Wage, string Slug);
    public sealed record Member(Player Player, Contract? Deal);
    public sealed record Group(string Name, List<Member> Members);

    static readonly (string Name, string[] Roles)[] Positions =
    [
        ("Goalkeepers", ["GK"]),
        ("Defenders", ["RB", "RWB", "CB", "LB", "LWB"]),
        ("Midfielders", ["DM", "CM", "RM", "LM", "AM"]),
        ("Forwards", ["RW", "LW", "ST"]),
        ("Other positions", [])
    ];

    static readonly Dictionary<int, Contract> Reports = LoadContracts();
    static Dictionary<int, Contract> LoadContracts()
    {
        using var file = typeof(PlannerModel).Assembly.GetManifestResourceStream("contracts.json")!;
        return JsonSerializer.Deserialize<Dictionary<int, Contract>>(file, Database.Json)!;
    }

    public ClubBase C { get; private set; } = null!;
    public List<Group>? Groups { get; private set; }
    public object? Props { get; private set; }
    public bool Editing { get; private set; }

    static List<Group> GroupSquad(List<Player> players, int club)
    {
        var groups = Positions.Select(pos => new Group(pos.Name, [])).ToList();
        foreach (var p in players)
        {
            int index = Array.FindIndex(Positions, pos => pos.Roles.Contains(p.Position));
            var deal = Reports.GetValueOrDefault(p.Id);
            groups[index < 0 ? groups.Count - 1 : index].Members.Add(new(p, deal?.Club == club ? deal : null));
        }
        return groups.Where(g => g.Members.Count > 0).Select(g => new Group(g.Name, g.Members
            .OrderBy(m => m.Player.Position)
            .ThenBy(m => m.Deal?.Expiry ?? DateOnly.MaxValue)
            .ThenBy(m => m.Player.Name, Js.Compare).ToList())).ToList();
    }

    public async Task<IActionResult> OnGetAsync(string id, bool edit = false)
    {
        var club = await ClubBase.Load(db, id);
        if (club is null) return NotFound();
        C = club;
        Editing = edit;
        ViewData["Name"] = C.Name;
        var visitor = Visitor.Of(HttpContext);
        if (!visitor.SignedIn) Response.Headers.CacheControl = "public, max-age=60";
        try
        {
            var players = (await C.Players(db, visitor.Token)).List;
            // The current squad is independent of every saved transfer, renewal and position change.
            if (!edit)
            {
                Groups = GroupSquad(players, C.Id);
                return Page();
            }

            ClubPlans.Saved? saved = null;
            List<Player> targets = [];
            if (visitor.Token is { } token)
            {
                saved = await db.SiteAsk<ClubPlans.Saved>("club_plan_get", new { p_club = C.Id }, token);
                var ids = saved.Plan.Where(kv => kv.Value.Added != null && kv.Key is > 0 and <= int.MaxValue)
                    .Select(kv => (int)kv.Key).ToArray();
                if (ids.Length > 0)
                {
                    var answer = await db.SiteAsk<PlayersAnswer>("site_players", new { p_ids = ids, p_limit = ids.Length }, token);
                    targets = ClubData.Players(C.Site, answer.Rows);
                }
            }
            Props = new
            {
                club = C.Id, account = visitor.UserId, saved,
                years = C.Site.PlayerFutureSeasons ?? [],
                targets = targets.Select(p => ClubPlans.Profile(p, C.Site)),
                players = players.Select(p => ClubPlans.Profile(p, C.Site))
            };
        }
        catch (Exception e) when (e is DatabaseException or HttpRequestException or TaskCanceledException or JsonException)
        {
            // Leave the view unavailable instead of editing an unread plan.
            Response.Headers.CacheControl = "no-store";
        }
        return Page();
    }
}
