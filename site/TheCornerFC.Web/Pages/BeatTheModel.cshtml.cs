using Microsoft.AspNetCore.Mvc.RazorPages;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages;

// Beat the Model (T-095): the shell only; the game is asked for as the visitor (Site/BeatTheModel.cs).
// Offer: the predicted line-ups, to a signed-in player without a subscription while the paywall is
// on, once they have picked (T-134); and to every signed-out visitor while subscribing can be bought
// (owner 2026-12-20: the paid offer goes where the traffic is), under the round to try, as Predicted
// line-ups decides it. Pay: subscribing can be bought here, so the button starts the free trial.
// Record: the model's line-up record, the same kept document Predicted line-ups shows (no new ask).
// (Subscription.Of is the question the layout's account box asks anyway: asked once a request.)
public sealed class BeatTheModelModel(Database db, IConfiguration settings, SiteEnvironment env, TimeProvider clock) : PageModel
{
    public bool Offer { get; private set; }
    public bool Pay => Payments.From(settings, env) is not null;
    public PredictedLineups.RecordLine? Record { get; private set; }

    public async Task OnGet()
    {
        ViewData["TabHead"] = TabHead.For("Beat the Model", "btm");
        var signedIn = Visitor.Of(HttpContext).SignedIn;
        var sub = await Subscription.Of(db, HttpContext);
        Offer = signedIn ? sub is { Paywall: true, Subscriber: false } : Pay;
        if (!Offer) return;
        try { Record = PredictedLineups.Record(await db.KeptDoc<LiveDoc>("lineups", TimeSpan.FromMinutes(5)), clock.GetUtcNow()); }
        catch (Exception e) when (e is DatabaseException or HttpRequestException or TaskCanceledException or System.Text.Json.JsonException) { Record = null; }
    }
}
