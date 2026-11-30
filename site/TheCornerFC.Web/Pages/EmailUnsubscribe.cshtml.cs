using Microsoft.AspNetCore.Mvc.RazorPages;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages;

// The round email's unsubscribe page (T-116): reads the address only; the button posts to /email/stop.
public sealed class EmailUnsubscribeModel : PageModel
{
    public Guid? Token { get; private set; }
    public bool Done { get; private set; }
    public bool Failed { get; private set; }

    public void OnGet()
    {
        Response.Headers.CacheControl = "private, no-store";
        Token = RoundEmail.Token(HttpContext);
        Done = Request.Query["done"] == "1";
        Failed = Request.Query["failed"] == "1";
    }
}
