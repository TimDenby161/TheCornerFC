using Microsoft.AspNetCore.Mvc.RazorPages;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages;

// Who starts (owner 2026-12-13): the shell only. A signed-in visitor's browser asks /fantasy/starts
// for the figures (Site/WhoStarts.cs); a signed-out one is shown the way in.
public sealed class WhoStartsModel : PageModel
{
    public void OnGet() => ViewData["TabHead"] = TabHead.For("Who starts", "whostarts");
}
