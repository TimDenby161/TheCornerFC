using Microsoft.AspNetCore.Mvc.RazorPages;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages;

// The deadline-day email list's page (Site/XiEmail.cs): reads the address only; the button posts.
public sealed class XiEmailModel : PageModel
{
    public Guid? Token { get; private set; }
    public bool Sent { get; private set; }
    public bool Done { get; private set; }
    public bool Bad { get; private set; }
    public bool Failed { get; private set; }

    public void OnGet()
    {
        Response.Headers.CacheControl = "private, no-store";
        Token = RoundEmail.Token(HttpContext);
        Sent = Request.Query["sent"] == "1";
        Done = Request.Query["done"] == "1";
        Bad = Request.Query["bad"] == "1";
        Failed = Request.Query["failed"] == "1";
    }
}
