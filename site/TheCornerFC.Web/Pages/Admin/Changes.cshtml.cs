using Microsoft.AspNetCore.Mvc;
using Microsoft.AspNetCore.Mvc.RazorPages;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages.AdminArea;

// The Model Change Tracker: a research list (owner's request 2026-12-21). One answer at the top (is
// anything tested better than what is live?), each model's track record from the changes shipped,
// then every idea in rank order (Site/ResearchBoard.cs), with the queue the nightly research routine
// works through. Folded at the foot: the match model switch with its comparison, and every
// challenger's running score. Accuracy month by month moved to Stats the same day.
// The administrator's only (the gate, Site/Admin.cs, and the database again for the documents).
// (its switch is a form: posts are checked by where they come from, Core's Sessions.cs, site/lib/Core)
[IgnoreAntiforgeryToken]
public sealed class ChangesModel(Database db) : PageModel
{
    // A18's own record, and the results file of its test on past matches against the released club rank
    const string A18 = "MC-0018", A18Past = "experiments/a18_on_release/results.json";

    public sealed record Versus(MatchModels.Scores? Scores, string? Start, MatchModels.Past PastScores, List<MatchModels.Apart> Apart);

    public bool Ready { get; private set; }
    public ModelDoc Doc { get; private set; } = null!;
    public ResearchBoard.Board Board { get; private set; } = null!;
    public TheCornerFC.Web.Site.Admin.MatchModel? Model { get; private set; }
    public Versus? Vs { get; private set; }
    public string Refused { get; private set; } = "";
    public List<Research.Challenger> Challengers { get; private set; } = [];
    public string? LiveNote { get; private set; }

    async Task<IActionResult> Load()
    {
        ViewData["TabHead"] = TabHead.For("Model Change Tracker", "changes");
        var token = Visitor.Of(HttpContext).Token;
        var docTask = TheCornerFC.Web.Site.Admin.Doc<ModelDoc>(db, token, "model_changes");
        var liveTask = TheCornerFC.Web.Site.Admin.Doc<ModelDoc.LiveDoc>(db, token, "live_tracking");
        var modelTask = TheCornerFC.Web.Site.Admin.LiveModel(db, token);
        var compareTask = TheCornerFC.Web.Site.Admin.Compare(db, token);
        await Task.WhenAll(docTask, liveTask, modelTask, compareTask);
        // (anyone the database won't hand the documents to is told the page isn't there)
        if (docTask.Result.Refused || liveTask.Result.Refused) return NotFound();
        if (docTask.Result.Doc is not { } doc) return Page();
        Ready = true;
        Doc = doc;
        var live = liveTask.Result.Doc;
        Board = ResearchBoard.Of(doc, live, DateTimeOffset.UtcNow);
        Model = modelTask.Result;
        var compare = compareTask.Result;
        // The model comparison above the switch: the bookmakers, the base model and A18 on A18's test
        // on past matches (its change record) and on the same finished live matches, and where the two
        // models part on the fixtures to come.
        if (Model is not null)
            Vs = new(compare is { } c ? MatchModels.ScoreRows(c.GetProperty("finished")) : null,
                compare is { } c2 && c2.TryGetProperty("start", out var st) ? st.GetString() : null,
                MatchModels.PastRows((doc.Changes.FirstOrDefault(x => x.Id == A18)?.Results ?? []).Where(r => r.Source == A18Past).ToList()),
                compare is { } c3 ? c3.GetProperty("apart").EnumerateArray().Select(MatchModels.ApartRow).ToList() : []);
        Challengers = Research.Challengers(live, doc.Changes);
        if (live is not null)
            LiveNote = $"{Js.Num(live.N)} finished matches since {live.Start}, over {live.Weeks} week{(live.Weeks == 1 ? "" : "s")} ({live.Protocol}). Nothing is called before {live.Minimum.Matches} matches and {live.Minimum.Weeks} weeks.";
        return Page();
    }

    public Task<IActionResult> OnGet() => Load();

    // The switch: which match model the site and the paper bets use, from the next run of the
    // predictions. The database checks the caller is an administrator and logs every switch.
    public async Task<IActionResult> OnPostSwitch()
    {
        var live = Request.Form["live"].ToString();
        if (!TheCornerFC.Web.Site.Admin.MatchModels.Contains(live)) { Refused = "That is not one of the two models."; Response.StatusCode = 400; return await Load(); }
        if (await TheCornerFC.Web.Site.Admin.SwitchModel(db, Visitor.Of(HttpContext).Token, live) is null) { Refused = "The switch was refused, or is not there yet."; Response.StatusCode = 403; return await Load(); }
        return Redirect("/admin/changes");
    }
}
