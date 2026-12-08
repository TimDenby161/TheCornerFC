using Microsoft.AspNetCore.Mvc.RazorPages;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages;

// Beat the Model (T-095): the shell only; the game is asked for as the visitor (Site/BeatTheModel.cs).
// Offer: a signed-in player without a subscription, while the paywall is on, is offered the
// predicted line-ups once they have picked (T-134). (Subscription.Of is the question the layout's
// account box asks anyway: asked once a request, so this adds nothing.)
public sealed class BeatTheModelModel(Database db) : PageModel
{
    public bool Offer { get; private set; }
    public async Task OnGet()
    {
        ViewData["TabHead"] = TabHead.For("Beat the Model", "btm");
        Offer = await Subscription.Of(db, HttpContext) is { Paywall: true, Subscriber: false };
    }
}
