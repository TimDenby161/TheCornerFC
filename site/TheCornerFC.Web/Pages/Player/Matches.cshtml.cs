using System.Globalization;
using Microsoft.AspNetCore.Mvc;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages.PlayerTabs;

// His last league appearances by month, newest first
public sealed class MatchesModel(Database db, IConfiguration settings, SiteEnvironment env) : PlayerPageModel(db, settings, env)
{
    public List<(string Month, List<(string Day, Appearance M)> List)> Months { get; private set; } = [];

    protected override Task<IActionResult?> Load()
    {
        var british = CultureInfo.GetCultureInfo("en-GB");
        var rows = Apps.Select(m => (At: DateTime.ParseExact(m.Date, "yyyy-MM-dd", CultureInfo.InvariantCulture), M: m)).ToList();
        // the year only where it isn't the latest match's
        Months = rows.GroupBy(x => (x.At.Year, x.At.Month)).Select(g =>
            (g.First().At.ToString(g.Key.Year == rows[0].At.Year ? "MMMM" : "MMMM yyyy", british), g.Select(x => (x.At.ToString("ddd d", british), x.M)).ToList())).ToList();
        return Task.FromResult<IActionResult?>(null);
    }

    public string About(Appearance m) => $"{(m.Home != 0 ? "Home" : "Away")}, {PlayerView.Count(m.Minutes, "minute")}{(m.Started == 0 ? ", off the bench" : "")}{(m.Red != 0 ? ", sent off" : m.Yellow != 0 ? ", booked" : "")}";
}
