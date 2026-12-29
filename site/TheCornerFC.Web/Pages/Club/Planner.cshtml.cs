using System.Text.Json;
using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.RazorPages;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages.ClubTabs;

public sealed class PlannerModel(Database db, TimeProvider clock, IConfiguration settings, SiteEnvironment env) : PageModel
{
    public sealed record Contract(int Club, string Expiry, int Wage, string? Slug, string? Source, string? Url = null)
    {
        public string Link => Url ?? (Source == "Salary Sport" ? "https://salarysport.com/football/league-two/chesterfield/"
            : $"https://www.capology.com/player/{Slug}/");
        public string Ends => Expiry.Length == 7
            ? DateOnly.ParseExact(Expiry + "-01", "yyyy-MM-dd").ToString("MMM yyyy")
            : DateOnly.ParseExact(Expiry, "yyyy-MM-dd").ToString("d MMM yyyy");
    }
    public sealed record Member(int Id, string Name, string? Position, int? Age, double? Ability, Contract? Deal,
        string? Loan = null, string? Term = null, double?[]? Future = null, string? Estimate = null,
        bool Locked = false, double? Order = null, string[]? Cover = null, int? Starts = null, int? Games = null,
        int? Minutes = null, int? Goals = null, int? Assists = null, string? Flag = null, int[]? Born = null);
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
    // Planning (moves, signings, extensions, later seasons) is for subscribers (owner, 2026-12-22);
    // anyone can see the current squad, its contracts and wages
    public bool CanPlan { get; private set; }
    // The way in for a visitor who can't plan: the free trial by creating an account (signed out), or
    // by choosing a plan (an account that has never subscribed); else what subscribers get
    public sealed record Offer(string Text, string Go, string Href);
    public Offer Way { get; private set; } = null!;
    public static Offer WayIn(string club, bool pay, bool signedIn, string? status) =>
        !pay || (signedIn && status is not null) ? new("Subscribers plan signings and contracts two seasons ahead, and see every rating.", "What subscribers get", AccountModel.Subscribe)
        : new($"Plan {club}'s transfers free for {Payments.TrialDays} days. No card needed.",
            signedIn ? $"Start {Payments.TrialDays} days free" : "Create a free account", signedIn ? AccountModel.Subscribe : "/account?view=signup&then=subscribe");

    // His birth year, for the squad list's under-21s: the exported one, else Chesterfield's given by hand
    BornDoc? born;
    int[]? BornIn(Player p) => born?.For(p.Id)
        ?? (C.Id == ChesterfieldSquad.Club && ChesterfieldSquad.Born(p) is { } day ? [day.Year, day.Year] : null);

    public int Covered { get; private set; }
    public int Total { get; private set; }

    // A player's reported contract, whichever club it is with (the edit view checks the club).
    public static Contract? Reported(int player) => Reports.GetValueOrDefault(player);

    static Contract? Report(int player, int club) =>
        Reports.GetValueOrDefault(player) is { } deal && deal.Club == club ? deal : null;

    async Task<List<Group>> GroupSquad(List<Player> players, Dictionary<int, ClubLoan> loans, string? token)
    {
        var groups = Positions.Select(pos => new Group(pos.Name, [])).ToList();
        var away = new Group("Out on loan", []);
        var outgoing = loans.Values.Where(l => l.Parent == C.Id).ToArray();
        if (outgoing.Length > 0)
        {
            var ids = outgoing.Select(l => l.Player).ToArray();
            Dictionary<int, Player> profiles = [];
            try
            {
                var answer = await db.AskAs<PlayersAnswer>(token, "site_players", new { p_ids = ids, p_limit = ids.Length });
                profiles = ClubData.Players(C.Site, answer.Rows).ToDictionary(p => p.Id);
            }
            catch (Exception e) when (e is DatabaseException or HttpRequestException or TaskCanceledException or JsonException)
            {
                // Keep the roster and loan destinations available if the additional lookup fails.
            }
            foreach (var loan in outgoing)
            {
                if (profiles.TryGetValue(loan.Player, out var profile))
                    players.Add(profile with { Position = profile.Position ?? loan.Position, Age = profile.Age ?? loan.Age });
                else if (!string.IsNullOrWhiteSpace(loan.Name))
                    players.Add(new(loan.Player, ClubData.PlayerName(loan.Name), loan.Position, null, loan.Host,
                        null, null, null, null, false, Age: loan.Age));
            }
        }
        var starts = C.Doc?.Starts;
        var recent = (starts?.Xi ?? []).Where((_, i) => C.Rank != null && starts?.XiLeague?.ElementAtOrDefault(i) == C.Rank.League)
            .TakeLast(5).ToList();
        foreach (var p in players)
        {
            var loan = loans.GetValueOrDefault(p.Id);
            var incoming = loan?.Host == C.Id;
            var outOnLoan = loan?.Parent == C.Id;
            var ability = ClubPlans.Assess(p);
            var cover = Depth.CanPlay(new(p.Id, p.Name, p.Position, p.Rank, p.PositionRanks, p.Positions12m), C.Doc?.Positions)
                .OfType<string>().Where(r => r != p.Position && Positions.Any(pos => pos.Roles.Contains(r))).Order().ToArray();
            var games = recent.Count(xi => xi.Any(id => id.ValueKind == JsonValueKind.Number && id.GetInt32() == p.Id));
            int index = Array.FindIndex(Positions, pos => pos.Roles.Contains(p.Position));
            var group = outOnLoan ? away : groups[index >= 0 ? index : groups.Count - 1];
            group.Members.Add(new(p.Id, p.Name, p.Position, p.Age, ability.Score,
                Report(p.Id, incoming ? loan!.Parent : C.Id),
                incoming ? $"On loan from {loan!.ParentName}" : outOnLoan ? $"On loan at {loan!.HostName}" : null,
                loan?.Term, p.Locked || !CanPlan ? null : p.Future, ability.Basis, p.Locked, p.Ord, cover,
                outOnLoan || recent.Count == 0 ? null : games, outOnLoan ? null : recent.Count,
                p.Season?.Minutes, p.Season?.Goals, p.Season?.Assists, ClubPlans.FlagCode(p.Nationality), BornIn(p)));
        }
        groups.Add(away);
        Total = groups.Sum(g => g.Members.Count);
        Covered = groups.Sum(g => g.Members.Count(m => m.Deal != null));
        return groups.Where(g => g.Members.Count > 0).Select(g =>
        {
            var hidden = g.Members.Any(m => m.Locked);
            return new Group(g.Name, g.Members.OrderBy(m => hidden ? m.Order ?? double.MaxValue : 0)
                .ThenByDescending(m => m.Ability).ThenBy(m => m.Name, Js.Compare).ToList());
        }).ToList();
    }

    // Whether this visitor may plan: the paywall is off, or they subscribe (the owner counts)
    public static bool Plans(Subscription? sub) => sub is { } s && (!s.Paywall || s.Subscriber);

    public async Task<IActionResult> OnGetAsync(string id, bool edit = false, bool list = false)
    {
        var club = await ClubBase.Load(db, id);
        if (club is null) return NotFound();
        C = club;
        Editing = edit;
        ViewData["Name"] = C.Name;
        var visitor = Visitor.Of(HttpContext);
        if (!visitor.SignedIn) Response.Headers.CacheControl = "public, max-age=60";
        var sub = await Subscription.Of(db, HttpContext);
        CanPlan = Plans(sub);
        // (an account whose subscription couldn't be read is not promised a trial)
        Way = WayIn(C.Name, Payments.From(settings, env) is not null && (sub is not null || !visitor.SignedIn), visitor.SignedIn, sub?.Status);
        if (edit && !CanPlan) return Redirect($"/club/{C.Id}/planner");
        try
        {
            born = await db.KeptDocOrNull<BornDoc>("born");
            var players = (await C.Players(db, visitor.Token)).List;
            var loans = (C.Doc?.Loans ?? []).ToDictionary(l => l.Player);
            var today = DateOnly.FromDateTime(clock.GetUtcNow().UtcDateTime);
            if (C.Id == ChesterfieldSquad.Club)
                ChesterfieldSquad.Apply(players, loans, today);
            players.RemoveAll(p => loans.GetValueOrDefault(p.Id)?.Parent == C.Id);
            if (!edit)
            {
                Groups = await GroupSquad(players, loans, visitor.Token);
                if (list || Groups.Count == 0) return Page();
            }

            ClubPlans.Saved? saved = null;
            List<Player> targets = [];
            if (CanPlan && visitor.Token is { } token)
            {
                saved = await db.SiteAsk<ClubPlans.Saved>("club_plan_get", new { p_club = C.Id }, token);
            }
            if (!edit)
            {
                Props = new
                {
                    club = C.Id, account = visitor.UserId, saved, canPlan = CanPlan, offer = CanPlan ? null : Way, groups = Groups, years = C.Site.PlayerFutureSeasons ?? [],
                    formation = BeatTheModel.UsualFormation(C.Doc?.Starts?.XiFormation),
                    league = C.Rank?.League,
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
                targets = targets.Select(p => ClubPlans.Profile(p, C.Site, born: born?.For(p.Id))),
                players = players.Select(p => ClubPlans.Profile(p, C.Site, loans.GetValueOrDefault(p.Id), BornIn(p)))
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
