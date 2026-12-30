using Microsoft.AspNetCore.Mvc;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages.NationTabs;

// The eleven we expect, read off the current coach's recent team sheets
public sealed class XiModel(Database db, IConfiguration settings, SiteEnvironment env) : NationPageModel(db, settings, env)
{
    public sealed record Out(int Id, string Name, bool Link);
    public List<List<Lineups.XiRow>> Lines { get; private set; } = [];
    public List<Out> Outs { get; private set; } = [];

    protected override async Task<IActionResult?> Load()
    {
        if (N.Team is not { } team || Nation.PredictedXi(team, await NationBase.InjuredPlayers(Db)) is not { } pred) return null;
        string Name(int pid) => ClubPage.ShortName(team.PlayerName(pid) is { Length: > 0 } n ? n : N.Known.GetValueOrDefault(pid)?.Name is { Length: > 0 } k ? k : "Unknown");
        Lines = ClubView.AttackFirst(pred.Picks.Select(c => new Lineups.XiRow(c.Pid, Name(c.Pid), c.Role, null)));
        Outs = pred.Out.Select(pid => new Out(pid, Name(pid), N.Known.ContainsKey(pid))).ToList();
        return null;
    }
}
