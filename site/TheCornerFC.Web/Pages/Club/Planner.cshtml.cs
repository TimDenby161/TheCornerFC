using System.Text.Json;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.RazorPages;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages.ClubTabs;

public sealed class PlannerModel(Database db, TimeProvider clock) : PageModel
{
    public sealed record Contract(int Club, string Expiry, int Wage, string? Slug, string? Source)
    {
        public string Link => Source == "Salary Sport" ? "https://salarysport.com/football/league-two/chesterfield/"
            : $"https://www.capology.com/player/{Slug}/";
        public string Ends => Expiry.Length == 7
            ? DateOnly.ParseExact(Expiry + "-01", "yyyy-MM-dd").ToString("MMM yyyy")
            : DateOnly.ParseExact(Expiry, "yyyy-MM-dd").ToString("d MMM yyyy");
    }
    public sealed record Member(int Id, string Name, string? Position, int? Age, double? Ability, Contract? Deal,
        string? Loan = null, string? Term = null, double?[]? Future = null);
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

    public int Covered { get; private set; }
    public int Total { get; private set; }

    static Contract? Report(int player, int club) =>
        Reports.GetValueOrDefault(player) is { } deal && deal.Club == club ? deal : null;

    List<Group> GroupSquad(List<Player> players, Dictionary<int, ClubLoan> loans)
    {
        var groups = Positions.Select(pos => new Group(pos.Name, [])).ToList();
        var current = players.Select(p => p.Id).ToHashSet();
        foreach (var p in players)
        {
            int index = Array.FindIndex(Positions, pos => pos.Roles.Contains(p.Position));
            var loan = loans.GetValueOrDefault(p.Id);
            var incoming = loan?.Host == C.Id;
            // The borrowing club's loan term and wage share are not the parent contract.
            groups[index < 0 ? groups.Count - 1 : index].Members.Add(new(p.Id, p.Name, p.Position, p.Age,
                p.Locked ? null : p.Rank, Report(p.Id, incoming ? loan!.Parent : C.Id),
                incoming ? $"On loan from {loan!.ParentName}" : null, loan?.Term, p.Locked ? null : p.Future));
        }
        var away = new Group("Out on loan", []);
        foreach (var loan in loans.Values.Where(l => l.Parent == C.Id && !current.Contains(l.Player)))
        {
            if (string.IsNullOrWhiteSpace(loan.Name)) continue;
            away.Members.Add(new(loan.Player, ClubData.PlayerName(loan.Name), loan.Position, loan.Age, null,
                Report(loan.Player, C.Id), $"On loan at {loan.HostName}", loan.Term));
        }
        groups.Add(away);
        Total = groups.Sum(g => g.Members.Count);
        Covered = groups.Sum(g => g.Members.Count(m => m.Deal != null));
        return groups.Where(g => g.Members.Count > 0).Select(g => new Group(g.Name, g.Members
            .OrderBy(m => m.Position)
            .ThenBy(m => m.Deal?.Expiry ?? "9999", StringComparer.Ordinal)
            .ThenBy(m => m.Name, Js.Compare).ToList())).ToList();
    }

    public async Task<IActionResult> OnGetAsync(string id, bool edit = false, bool list = false)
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
            var loans = (C.Doc?.Loans ?? []).ToDictionary(l => l.Player);
            var today = DateOnly.FromDateTime(clock.GetUtcNow().UtcDateTime);
            if (C.Id == ChesterfieldSquad.Club)
                ChesterfieldSquad.Apply(players, loans, today);
            players.RemoveAll(p => loans.GetValueOrDefault(p.Id)?.Parent == C.Id);
            if (!edit)
            {
                Groups = GroupSquad(players, loans);
                if (list || Groups.Count == 0) return Page();
            }

            ClubPlans.Saved? saved = null;
            List<Player> targets = [];
            if (visitor.Token is { } token)
            {
                saved = await db.SiteAsk<ClubPlans.Saved>("club_plan_get", new { p_club = C.Id }, token);
            }
            if (!edit)
            {
                Props = new
                {
                    club = C.Id, account = visitor.UserId, saved, groups = Groups, years = C.Site.PlayerFutureSeasons ?? [],
                    seasonEnd = today.Year + (today.Month > 6 ? 1 : 0)
                };
                return Page();
            }
            if (saved != null)
            {
                var ids = saved.Plan.Where(kv => kv.Value.Added != null && kv.Key is > 0 and <= int.MaxValue)
                    .Select(kv => (int)kv.Key).ToArray();
                if (ids.Length > 0)
                {
                    var answer = await db.SiteAsk<PlayersAnswer>("site_players", new { p_ids = ids, p_limit = ids.Length }, visitor.Token!);
                    targets = ClubData.Players(C.Site, answer.Rows);
                }
            }
            Props = new
            {
                club = C.Id, account = visitor.UserId, saved,
                years = C.Site.PlayerFutureSeasons ?? [],
                targets = targets.Select(p => ClubPlans.Profile(p, C.Site)),
                players = players.Select(p => ClubPlans.Profile(p, C.Site, loans.GetValueOrDefault(p.Id)))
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
