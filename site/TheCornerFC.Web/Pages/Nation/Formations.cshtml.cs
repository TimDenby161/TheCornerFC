using Microsoft.AspNetCore.Mvc;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages.NationTabs;

// The current coach's shapes and how each has gone, then match by match with each starting eleven
public sealed class FormationsModel(Database db, IConfiguration settings, SiteEnvironment env, TimeProvider clock) : NationPageModel(db, settings, env)
{
    public const int Few = 10;
    public sealed record Game(string Date, string Opp, string? Flag, string Info, int Gf, int Ga, string? Shape, List<List<Lineups.Starter>> Lines, Dictionary<int, int> Goals);

    public List<ClubPage.FormationUse> Used { get; private set; } = [];
    public int Missing { get; private set; }
    public List<Game> All { get; private set; } = [];

    protected override Task<IActionResult?> Load()
    {
        if (N.Team is not { } team) return Task.FromResult<IActionResult?>(null);
        Used = ClubPage.Formations(Games.Where(m => !string.IsNullOrEmpty(m.Formation)).ToList());
        Missing = Games.Count(m => string.IsNullOrEmpty(m.Formation));
        var year = clock.GetUtcNow().Year.ToString(System.Globalization.CultureInfo.InvariantCulture);
        All = Latest.Select(m =>
        {
            var lines = ClubView.TurnRound(PredictedLineups.Lines(m.Xi.Select(a => new Lineups.Starter(a.Player,
                ClubPage.ShortName(team.PlayerName(a.Player) is { Length: > 0 } n ? n : "Unknown"), a.Role is { Length: > 0 } r ? r : "CM", null)).ToList()));
            return new Game(m.Date[..4] == year ? ClubPage.ShortDate(m.Date) : ClubPage.LongDate(m.Date), m.Opp, Names.FlagCodes.GetValueOrDefault(m.Opp),
                string.Join(", ", new[] { Where(m.Venue), Cup(m.Tournament) }.Where(x => x != "")), m.Gf, m.Ga, m.Formation, lines,
                m.Xi.GroupBy(a => a.Player).ToDictionary(g => g.Key, g => g.Sum(a => a.Goals ?? 0)));
        }).ToList();
        return Task.FromResult<IActionResult?>(null);
    }
}
