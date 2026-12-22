using Microsoft.AspNetCore.Mvc.RazorPages;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages;

// The round email's (T-116), the results and news emails' (T-123, T-124) and the site news's (T-127) unsubscribe page: reads the address only; the button posts to /email/stop.
public sealed class EmailUnsubscribeModel : PageModel
{
    public Guid? Token { get; private set; }
    public bool Done { get; private set; }
    public bool Failed { get; private set; }
    public RoundEmail.Kind Kind { get; private set; }
    public bool ForResults => Kind == RoundEmail.Kind.Results;
    public bool ForNews => Kind == RoundEmail.Kind.News;
    public bool ForXi => Kind == RoundEmail.Kind.Xi;
    public string Name => RoundEmail.Name(Kind);

    public void OnGet()
    {
        Response.Headers.CacheControl = "private, no-store";
        Token = RoundEmail.Token(HttpContext);
        Done = Request.Query["done"] == "1";
        Failed = Request.Query["failed"] == "1";
        Kind = RoundEmail.KindOf(HttpContext);
    }
}
