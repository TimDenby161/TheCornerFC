using Microsoft.AspNetCore.Mvc.RazorPages;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages;

// The round email's (T-116) and results and news emails' (T-123, T-124) unsubscribe page: reads the address only; the button posts to /email/stop.
public sealed class EmailUnsubscribeModel : PageModel
{
    public Guid? Token { get; private set; }
    public bool Done { get; private set; }
    public bool Failed { get; private set; }
    public bool ForResults { get; private set; }
    public string Name => RoundEmail.Name(ForResults);

    public void OnGet()
    {
        Response.Headers.CacheControl = "private, no-store";
        Token = RoundEmail.Token(HttpContext);
        Done = Request.Query["done"] == "1";
        Failed = Request.Query["failed"] == "1";
        ForResults = RoundEmail.IsResults(HttpContext);
    }
}
