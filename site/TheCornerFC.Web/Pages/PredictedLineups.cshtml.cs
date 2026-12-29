using Microsoft.AspNetCore.Mvc.RazorPages;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages;

// Predicted line-ups (/predicted-lineups, T-134): the Premier League round with the eleven the model
// expects each club to start. The elevens are a subscriber's, asked with their own sign-in; anyone
// else gets the round, the record and an example from a match already played, all shared answers.
public sealed class PredictedLineupsModel(Database db, IConfiguration settings, SiteEnvironment env, TimeProvider clock) : PageModel
{
    public int? RoundNo { get; private set; }
    public List<PredictedLineups.MatchXi> Matches { get; private set; } = [];
    public PredictedLineups.RecordLine? Record { get; private set; }
    public PredictedLineups.LastRound? Last { get; private set; }
    public Home.XiSlide? Example { get; private set; }
    public bool Subscriber { get; private set; }
    public bool SignedIn { get; private set; }
    // the round's one free predicted XI (PredictedLineups.FreeXi), shown to everyone
    public int? FreeId { get; private set; }
    // the match open: the one asked for (?m=), else the round's biggest; null is all of them (?m=all)
    public int? Open { get; private set; }
    public string Subscribe { get; private set; } = "/account?view=subscribe";
    public bool Pay => Payments.From(settings, env) is not null;
    public AccountModel.PriceWords Prices => AccountModel.PricesAt(clock.GetUtcNow());

    static async Task<T?> Quiet<T>(Task<T> t) where T : class
    {
        try { return await t; }
        catch (Exception e) when (e is DatabaseException or HttpRequestException or TaskCanceledException or System.Text.Json.JsonException) { return null; }
    }

    public async Task OnGet()
    {
        var visitor = Visitor.Of(HttpContext);
        SignedIn = visitor.SignedIn;
        ViewData["TabHead"] = TabHead.For("Predicted line-ups", "predictedlineups");
        Subscribe = PredictedLineups.SubscribeLink(Request.Query);
        var now = clock.GetUtcNow();
        var (from, to) = PredictedLineups.Days(now);
        // (the same kept answers as Beat the Model's round, Home's line-up slide and the Line-up record)
        var siteTask = db.KeptDoc<SiteDoc>("site");
        var docTask = db.KeptDoc<Rankings>("rankings");
        var answerTask = Quiet(db.KeptAsk<MatchesAnswer>("site_matches", new { p_from = from, p_to = to, p_leagues = new[] { BeatTheModel.League } }, TimeSpan.FromMinutes(10)));
        var recTask = Quiet(db.KeptDoc<LiveDoc>("lineups", TimeSpan.FromMinutes(5)));
        var subTask = Subscription.Of(db, HttpContext);
        await Task.WhenAll(siteTask, docTask, answerTask, recTask, subTask);
        var site = siteTask.Result;
        Subscriber = subTask.Result?.Subscriber == true;
        // the record is for those deciding whether to subscribe: a subscriber has the elevens
        Record = Subscriber ? null : PredictedLineups.Record(recTask.Result, now);
        if (!Subscriber)
        {
            try { Example = await Home.Xi(db, site, Data.Clubs.From(docTask.Result), visitor.Zone.Tz, now); }
            catch (Exception e) when (e is DatabaseException or HttpRequestException or TaskCanceledException or System.Text.Json.JsonException) { Example = null; }
        }
        var windowRows = answerTask.Result is { Matches: not null } wa && site is not null ? ClubData.MatchRows(site, wa) : [];
        if (answerTask.Result is { Matches: not null } answer && BeatTheModel.PreviewRound(windowRows, now) is var (round, ms))
        {
            RoundNo = round;
            var answers = new Dictionary<int, PredictedLineups.Answer?>();
            bool Kicked(Match m) => DateTimeOffset.TryParse(m.Kickoff, out var k) && k <= now;
            // a finished match: the elevens that started against the prediction, free for
            // everyone (the record is free): signed out, the kept answer they all share; signed in,
            // asked with the visitor's own sign-in
            var played = ms.Where(m => Kicked(m) && ClubData.Finished.Contains(m.Status))
                .Select(async m => (m.Id, A: await Quiet(db.AskAs<PredictedLineups.Answer>(visitor.Token, "site_lineups", new { p_fixture = m.Id }, TimeSpan.FromMinutes(10)))))
                .ToList();
            // a subscriber's elevens, one question a match not yet started, asked with their own sign-in
            var asked = Subscriber && visitor.Token is { } token
                ? ms.Where(m => !Kicked(m))
                    .Select(async m => (m.Id, A: await Quiet(db.SiteAsk<PredictedLineups.Answer>("site_lineups", new { p_fixture = m.Id }, token))))
                    .ToList()
                : [];
            foreach (var (id, a) in await Task.WhenAll(played.Concat(asked))) answers[id] = a;
            // everyone else: the round's free match, its elevens the same for all (a shared answer
            // signed out, the visitor's own sign-in signed in). Until the migration is applied the
            // question fails and every match stays locked.
            if (!Subscriber
                && PredictedLineups.FreeOf(await Quiet(db.AskAs<PredictedLineups.FreeXi>(visitor.Token, "site_free_xi", new { }, TimeSpan.FromMinutes(10))), ms, now) is { } free
                && await Quiet(db.AskAs<PredictedLineups.Answer>(visitor.Token, "site_lineups", new { p_fixture = free }, TimeSpan.FromMinutes(10))) is { Locked: not true, Xi.Count: > 0 } fa)
            {
                answers[free] = fa;
                FreeId = free;
            }
            // the players in the elevens shown, for each one's Ability in his position: one question. A
            // subscriber's own sign-in for every match; anyone else for the free match, as they may see
            // them (a shared answer signed out), the ranks in a match played being the subscribers'
            var players = new Dictionary<int, Player>();
            var pids = PredictedLineups.Pids(Subscriber ? answers.Values : FreeId is { } fi ? [answers[fi]] : []);
            if (pids.Length > 0
                && await Quiet(db.AskAs<PlayersAnswer>(visitor.Token, "site_players", new { p_ids = pids, p_limit = pids.Length }, TimeSpan.FromMinutes(10))) is { } pa)
                foreach (var p in ClubData.Players(site, pa.Rows)) players[p.Id] = p;
            Matches = PredictedLineups.Round(ms, site, answers, now, players);
            var asks = Request.Query["m"].ToString();
            Open = asks == "all" ? null : int.TryParse(asks, out var wanted) && Matches.Any(m => m.Id == wanted) ? wanted : PredictedLineups.Biggest(Matches, FreeId);
        }
        // the round before, scored from the record already read (no new database question)
        if (site is not null)
        {
            int? lastNo = RoundNo is { } rn ? rn - 1 : null;
            var lastIds = lastNo is { } ln
                ? windowRows.Where(m => m.League == BeatTheModel.League && PredictedLineups.RoundOf(m.Round) == ln).Select(m => m.Id).ToList()
                : [];
            Last = PredictedLineups.Last(recTask.Result, site, lastIds, lastNo, now);
        }
        Response.Headers.CacheControl = SignedIn ? "private, no-store" : "public, max-age=60";
    }
}
