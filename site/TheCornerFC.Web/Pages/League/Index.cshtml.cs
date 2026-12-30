using Microsoft.AspNetCore.Mvc;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages.League;

public sealed class IndexModel(Database db, IConfiguration settings, SiteEnvironment env) : LeaguePage(db, settings, env)
{
    protected override Task<IActionResult?> Load() =>
        Task.FromResult<IActionResult?>(new RedirectResult($"/league/{L.Id}/{(L.Table.Count > 0 ? "table" : "matches")}", permanent: false, preserveMethod: true));
}
