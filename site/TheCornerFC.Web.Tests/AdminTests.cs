using System.Net;
using System.Text.Json;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Tests;

// The Admin area on the C# site: the gate before any of it runs, Model Changes (the tracker) drawn from
// the administrator's documents, and the switch (against a stand-in database: nothing sent anywhere)
public class AdminTests
{
    static string Cookie() =>
        $"{Sessions.Cookie}={Convert.ToBase64String(JsonSerializer.SerializeToUtf8Bytes(new Session("access-1", "refresh-1", DateTimeOffset.UtcNow.AddHours(1).ToUnixTimeSeconds(), "user-1", "admin@example.com")))}";
    static HttpRequestMessage Get(string path, bool signedIn = true)
    {
        var m = new HttpRequestMessage(HttpMethod.Get, path);
        if (signedIn) m.Headers.Add("Cookie", Cookie());
        return m;
    }
    static HttpClient Client(SiteFactory site) =>
        site.CreateClient(new() { AllowAutoRedirect = false, BaseAddress = new Uri("https://thecornerfc.com"), HandleCookies = false });
    static string Fn(HttpRequestMessage r) => r.RequestUri!.AbsolutePath.Replace("/rest/v1/rpc/", "");

    const string Changes = """
        {"generated_at":"2026-10-19T02:00:00+00:00","environment":"production","stored":true,"differs":[],
         "current":{"version":"match-prediction 9afa9ed","n":3359,"log_loss":0.9781,"brier":0.5803,"accuracy":0.512},"series":[],
         "changes":[
           {"id":"MC-0031","title":"Shots in the attack rating","model":"match","status":"Testing","stage":"Being tested","deployed":false,
            "expected":{"improves":"log loss","metrics":[{"metric":"log_loss","delta":-0.0007,"source":"DESIGN.md"}]},
            "results":[{"type":"result","date":"2026-10-12","evaluation":"backtest","unseen":"partly","label":"Final period","metric":"log_loss","delta":-0.0011,"n":20000,
              "baseline":0.99,"after":0.9889,"interval":[-0.002,-0.0002],"interval_level":0.95,"meaningful":"Small","source":"experiments/x/REPORT.md"}],
            "date":"2026-10-12","recorded":"2026-10-13","retrospective":true,"component":"Match probabilities","kind":"experiment",
            "what":"Adds shots","why":"Shots carry signal","how":"A new input","hypothesis":"Shots help","success_criteria":"Lower log loss",
            "code":{"commit":null,"experiment":"experiments/shots","model_version":null},
            "events":[{"type":"status","date":"2026-10-12","status":"Testing"},{"type":"live_test","date":"2026-10-14","protocol":"P17","start":"2026-10-14","target":6200}],
            "live":[{"protocol":"P17","start":"2026-10-14","target":6200,"matches":310}]}],
         "ideas":[{"id":"I-001","model":"player","title":"Non-penalty goals","why":"Penalty takers rank too high","test":"Next-season goals","source":"S","added":"2026-12-21","rank":1}]}
        """;
    const string Live = """
        {"protocol":"P17","generated_at":"2026-10-18T04:00:00+00:00","start":"2026-10-14","minimum":{"matches":500,"weeks":8},"n":310,"weeks":1,"to":"2026-10-18",
         "changes":{"MC-0031":{"n":310,"weeks":1,"gain":0.0012,"low":-0.01,"high":0.012,"verdict":null,
           "series":[{"week":202642,"n":120,"gain":0.002,"low":-0.02,"high":0.024},{"week":202643,"n":310,"gain":0.0012,"low":-0.01,"high":0.012}]}},"not_run":{},
         "scores":{"MC-0031":{"n":310,"log_loss":0.97,"right":0.53,"against_log_loss":0.9712,"against_right":0.52}}}
        """;

    const string SiteDocJson = """{"generated_at":"2026-10-18T01:40:00+00:00","competitions":{"39":{"name":"Premier League","country":"England","type":"League"}},"teams":{}}""";
    const string Stats = """
        {"generated_at":"2026-10-19T02:00:00+00:00",
         "ranges":{"365d":{
           "all":{"n":900,"correct":0.52,"log_loss":0.98,"market":{"n":600,"model_ll":0.99,"market_ll":0.97,"model_correct":0.51,"market_correct":0.53},
             "calibration":[[100,0.05,0.04],[200,0.15,0.17],[0,null,null],[0,null,null],[0,null,null],[0,null,null],[0,null,null],[0,null,null],[0,null,null],[50,0.95,0.9]]},
           "39":{"n":300,"correct":0.55,"log_loss":0.95,"market":{"n":300,"model_ll":0.96,"market_ll":0.95,"model_correct":0.55,"market_correct":0.56},"calibration":[]}}},
         "month_columns":["month","n","correct","log_loss","brier","market_n","model_ll","market_ll","model_correct","market_correct"],
         "monthly":{"all":[["2026-09",400,0.5,0.99,0.59,250,1.0,0.98,0.5,0.52],["2026-10",500,0.54,0.97,0.58,0,null,null,null,null]]}}
        """;

    // a stand-in whose am_admin says `admin`, with the two documents and the model switch
    static SiteFactory Site(bool admin) => new("production", r => Fn(r) switch
    {
        "am_admin" => StubHandler.Json(admin ? "true" : "false"),
        _ when r.RequestUri!.Query.Contains("p_key=stats") => StubHandler.Json(Stats),
        _ when r.RequestUri!.Query.Contains("p_key=site") => StubHandler.Json(SiteDocJson),
        "admin_doc" => StubHandler.Json(r.Content!.ReadAsStringAsync().Result.Contains("model_changes") ? $$"""{"ok":true,"doc":{{Changes}}}""" : $$"""{"ok":true,"doc":{{Live}}}"""),
        "admin_match_model" => StubHandler.Json("""{"ok":true,"live":"base","switches":[{"at":"2026-10-14T09:00:00+00:00","live":"base"}]}"""),
        "admin_set_match_model" => StubHandler.Json("""{"ok":true,"live":"a18","switches":[]}"""),
        _ => StubHandler.Json("null"),
    });

    [Fact]
    public async Task A_visitor_who_isnt_signed_in_is_sent_to_sign_in_from_every_admin_address()
    {
        using var site = Site(admin: true);
        foreach (var path in new[] { "/admin", "/admin/changes", "/admin/changes/MC-0031", "/admin/anything/else" })
        {
            var r = await Client(site).SendAsync(Get(path, signedIn: false));
            Assert.Equal(HttpStatusCode.SeeOther, r.StatusCode);
            Assert.Equal("/account", r.Headers.Location!.ToString());
            Assert.True(r.Headers.CacheControl is { Private: true, NoStore: true }, path);
        }
        Assert.DoesNotContain(site.Handler.Sent, x => Fn(x) is "am_admin" or "admin_doc");
    }

    [Fact]
    public async Task A_signed_in_visitor_who_isnt_an_administrator_is_told_there_is_no_such_page()
    {
        using var site = Site(admin: false);
        var r = await Client(site).SendAsync(Get("/admin/changes"));
        Assert.Equal(HttpStatusCode.NotFound, r.StatusCode);
        Assert.Contains("Page not found", await r.Content.ReadAsStringAsync());
        Assert.Equal("Bearer access-1", site.Handler.Sent.First(x => Fn(x) == "am_admin").Headers.Authorization!.ToString());
        // the documents are never asked for
        Assert.DoesNotContain(site.Handler.Sent, x => Fn(x) == "admin_doc");
        // and the menu has no Admin links for them
        var home = await (await Client(site).SendAsync(Get("/privacy"))).Content.ReadAsStringAsync();
        Assert.DoesNotContain("/admin/changes", home);
    }

    [Fact]
    public async Task An_administrator_sees_the_tracker_drawn_from_their_documents_asked_with_their_token()
    {
        using var site = Site(admin: true);
        Assert.Equal("/admin/changes", (await Client(site).SendAsync(Get("/admin"))).Headers.Location!.ToString());
        var r = await Client(site).SendAsync(Get("/admin/changes"));
        Assert.Equal(HttpStatusCode.OK, r.StatusCode);
        Assert.True(r.Headers.CacheControl is { Private: true, NoStore: true });
        var html = await r.Content.ReadAsStringAsync();
        Assert.Contains("Live now: <strong>The base model (club rank with movers, new clubs and shots)</strong>", html);
        Assert.Contains("Make live: The base model with A18’s boosted trees", html);
        Assert.Contains("<a class=\"team-link\" href=\"/admin/changes/MC-0031\">Shots in the attack rating</a>", html);
        // the answer at the top, then the change on the research list with what its test showed
        Assert.Contains("<div class=\"stats-value mc-value\">Yes: 1 change is proven better than what is live.</div>", html);
        Assert.Contains("Best: A31 · Shots in the attack rating (Scores), 0.11% better. Releasing it is your call.", html);
        Assert.Contains("<h2 class=\"mc-h2\">Ready for you (1)</h2>", html);
        Assert.Contains("<li class=\"mc-item mark-ready\" id=\"item-MC-0031\">", html);
        Assert.Contains("Proven 0.11% better: historical backtest on 20,000 matches. Live: too early: needs 500 matches and 8 weeks. Proven on past matches; being confirmed on new ones", html);
        // the research queue, first to test first
        Assert.Contains("<h2 class=\"mc-h2\">Next to test (1)</h2>", html);
        Assert.Contains("<span class=\"mc-no\">I-001</span><b>Non-penalty goals</b><span class=\"mc-pill\">Players</span>", html);
        // the switch and its comparison, folded at the foot; the figures that were at the top are gone
        Assert.Contains("<summary>Match model switch: the base model against A18</summary>", html);
        Assert.Contains("<b>How A18 learns:</b>", html);
        Assert.DoesNotContain("mc-tiles", html);
        Assert.DoesNotContain("Accuracy month by month", html);
        // the menu's Admin links, for them
        Assert.Contains("href=\"/admin/changes\"", html);
        Assert.All(site.Handler.Sent.Where(x => Fn(x).StartsWith("admin_") || Fn(x) == "am_admin"), x => Assert.Equal("Bearer access-1", x.Headers.Authorization!.ToString()));
    }

    [Fact]
    public async Task The_tracker_folds_each_challenger_away_and_stats_sets_out_the_months_reliability_and_the_market()
    {
        using var site = Site(admin: true);
        var r = await Client(site).SendAsync(Get("/admin/changes"));
        Assert.Equal(HttpStatusCode.OK, r.StatusCode);
        var html = await r.Content.ReadAsStringAsync();
        Assert.Contains("<summary>Every challenger's running score on live matches</summary>", html);
        Assert.Contains("<article class=\"mc-card mark-none\" id=\"rs-MC-0031\">", html);
        Assert.Contains("Gain <b>&#x2B;0.00120</b> on 310 matches over 1 week", html);
        // accuracy month by month is on Stats now, for anyone, following its competition filter
        var stats = await (await Client(site).SendAsync(Get("/stats", signedIn: false))).Content.ReadAsStringAsync();
        Assert.Contains("Accuracy month by month: All competitions", stats);
        Assert.DoesNotContain("id=\"rs-pick\"", stats);
        Assert.Contains("<tr><td>2026-09</td><td>400</td><td>50.0%</td><td>0.990</td><td>250</td><td>1.000</td><td>0.980</td>", stats);
        Assert.Contains("<span class=\"neg\">&#x2B;0.020</span>", stats);                  // behind the bookmakers that month
        Assert.Contains("aria-label=\"Reliability: chance said against how often it happened\"", stats);
        Assert.Contains("<td>10–20%</td><td>200</td><td>15.0%</td><td>17.0%</td>", stats);
        Assert.Contains("<a class=\"team-link\" href=\"/stats?c=39#accuracy\">Premier League</a>", stats);
        var pl = await (await Client(site).SendAsync(Get("/stats?c=39", signedIn: false))).Content.ReadAsStringAsync();
        Assert.Contains("Accuracy month by month: Premier League", pl);
        Assert.Contains("No finished matches with a prediction in this competition", pl);
        // and nobody else gets the tracker
        using var other = Site(admin: false);
        Assert.Equal(HttpStatusCode.NotFound, (await Client(other).SendAsync(Get("/admin/changes"))).StatusCode);
    }

    [Fact]
    public async Task One_changes_page_sets_out_its_registration_results_live_record_and_events()
    {
        using var site = Site(admin: true);
        var html = await (await Client(site).SendAsync(Get("/admin/changes/MC-0031"))).Content.ReadAsStringAsync();
        Assert.Contains("<h2 class=\"mc-title\" id=\"mc-title\">Shots in the attack rating</h2>", html);
        Assert.Contains("Ready to implement", html);
        Assert.Contains("<td>−0.00200 to −0.00020 (95%)</td>", html);
        Assert.Contains("Live test registered: protocol P17, on matches from 2026-10-14, read once at 6,200", html);
        Assert.Contains("<figure class=\"mc-chart\">", html);
        Assert.Contains("2026-W42", html);
        Assert.Contains("<td>P17</td><td>2026-10-14</td><td>310</td><td>6,200</td><td>5%</td>", html);
        Assert.Equal(HttpStatusCode.NotFound, (await Client(site).SendAsync(Get("/admin/changes/MC-9999"))).StatusCode);
    }

    [Fact]
    public async Task The_switch_asks_the_database_as_the_administrator_and_refuses_anything_but_the_two_models()
    {
        using var site = Site(admin: true);
        HttpRequestMessage Post(string live)
        {
            var m = new HttpRequestMessage(HttpMethod.Post, "/admin/changes?/switch") { Content = new FormUrlEncodedContent(new Dictionary<string, string> { ["live"] = live }) };
            m.Headers.Add("Cookie", Cookie());
            m.Headers.Add("Origin", "https://thecornerfc.com");
            return m;
        }
        var r = await Client(site).SendAsync(Post("a18"));
        Assert.Equal("/admin/changes", r.Headers.Location!.ToString());
        var asked = site.Handler.Sent.Single(x => Fn(x) == "admin_set_match_model");
        Assert.Contains("\"p_live\":\"a18\"", site.Handler.Bodies[asked]);
        Assert.Equal("Bearer access-1", asked.Headers.Authorization!.ToString());
        var bad = await Client(site).SendAsync(Post("something-else"));
        Assert.Equal(HttpStatusCode.BadRequest, bad.StatusCode);
        Assert.Contains("That is not one of the two models.", await bad.Content.ReadAsStringAsync());
        Assert.Single(site.Handler.Sent, x => Fn(x) == "admin_set_match_model");
    }
}
