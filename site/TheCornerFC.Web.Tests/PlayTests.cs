using Microsoft.Extensions.DependencyInjection;
using System.IO.Compression;
using System.Net;
using System.Text;
using System.Text.Json;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Tests;

// The two things free with an account (T-095, T-104): Beat the Model and the Fantasy points page,
// against a stand-in database. Both are asked of the database with the visitor's own token, and
// neither puts its data into a page the server writes.
public class PlayTests
{
    static string Cookie() =>
        $"{Sessions.Cookie}={Convert.ToBase64String(JsonSerializer.SerializeToUtf8Bytes(new Session("access-9", "refresh-9", DateTimeOffset.UtcNow.AddHours(1).ToUnixTimeSeconds(), "user-9", "fan@example.com")))}";
    static HttpRequestMessage Ask(HttpMethod method, string path, bool signedIn = true, string? json = null, bool gzip = false)
    {
        var m = new HttpRequestMessage(method, path);
        if (signedIn) m.Headers.Add("Cookie", Cookie());
        if (gzip) m.Headers.Add("Accept-Encoding", "gzip");
        if (json is not null) m.Content = new StringContent(json, Encoding.UTF8, "application/json");
        if (method == HttpMethod.Post) m.Headers.Add("Origin", "https://thecornerfc.com");
        return m;
    }
    static HttpClient Client(SiteFactory site) =>
        site.CreateClient(new() { AllowAutoRedirect = false, BaseAddress = new Uri("https://thecornerfc.com"), HandleCookies = false });
    static string Fn(HttpRequestMessage r) => r.RequestUri!.AbsolutePath.Replace("/rest/v1/rpc/", "");

    [Fact]
    public async Task Planner_writes_only_for_the_current_session_and_reports_conflicts()
    {
        var writes = 0;
        using var site = new SiteFactory("production", r =>
        {
            if (Fn(r) == "my_subscription")
                return StubHandler.Json("""{"paywall":true,"signed_in":true,"subscriber":true,"status":null,"plan":null,"renews_at":null,"ends":false}""");
            Assert.Equal("club_plan_save", Fn(r));
            Assert.Equal("Bearer access-9", r.Headers.Authorization!.ToString());
            var body = JsonDocument.Parse(r.Content!.ReadAsStringAsync().Result).RootElement;
            Assert.Equal(42, body.GetProperty("p_club").GetInt32());
            Assert.Equal("Sell", body.GetProperty("p_plan").GetProperty("1460").GetProperty("move").GetString());
            Assert.False(body.TryGetProperty("account", out _));
            return StubHandler.Json(++writes == 1 ? "true" : "false");
        });
        const string body = """{"account":"user-9","plan":{"1460":{"move":"Sell"}},"revision":"5526da06-cb05-47ac-845e-48175bdf5326"}""";
        using var client = Client(site);
        Task<HttpResponseMessage> Save(string json, bool signedIn = true) =>
            client.SendAsync(Ask(HttpMethod.Post, "/club-planner/42/save", signedIn, json));
        Assert.Equal(HttpStatusCode.Unauthorized, (await Save(body, false)).StatusCode);
        Assert.Equal(HttpStatusCode.Unauthorized, (await Save(body.Replace("user-9", "user-8"))).StatusCode);
        Assert.Equal(HttpStatusCode.OK, (await Save(body)).StatusCode);
        Assert.Equal(HttpStatusCode.Conflict, (await Save(body)).StatusCode);
        Assert.Equal(2, writes);
    }

    [Fact]
    public async Task Planner_saves_nothing_for_an_account_without_a_subscription()
    {
        using var site = new SiteFactory("production", r =>
        {
            Assert.Equal("my_subscription", Fn(r));                    // club_plan_save is never asked
            return StubHandler.Json("""{"paywall":true,"signed_in":true,"subscriber":false,"status":null,"plan":null,"renews_at":null,"ends":false}""");
        });
        using var client = Client(site);
        var response = await client.SendAsync(Ask(HttpMethod.Post, "/club-planner/42/save", true,
            """{"account":"user-9","plan":{"1460":{"move":"Sell"}},"revision":"5526da06-cb05-47ac-845e-48175bdf5326"}"""));
        Assert.Equal(HttpStatusCode.Forbidden, response.StatusCode);
    }

    [Fact]
    public async Task Planner_preference_is_private_and_overrides_the_last_saved_club()
    {
        using var site = new SiteFactory("production", r =>
        {
            if (Fn(r) == "site_doc")
                return StubHandler.Json("""{"fields":["team","league","current","st","lt","played","form","in_league","attack","defence","home","away"],"rankings":[[42,39,1093,1094,1095,333,15,1,1,1,1,1],[1345,39,1093,1094,1095,333,15,1,1,1,1,1]]}""");
            Assert.Equal("Bearer access-9", r.Headers.Authorization!.ToString());
            if (Fn(r) == "club_plan_get") return StubHandler.Json("[42]");
            Assert.Equal("/auth/v1/user", Fn(r));
            return StubHandler.Json("""{"user_metadata":{"planner_club":1345}}""");
        });
        using var client = Client(site);
        const string path = "/club-planner/preference";
        const string body = """{"account":"user-9","club":1345}""";
        Assert.Equal(HttpStatusCode.Unauthorized, (await client.SendAsync(Ask(HttpMethod.Post, path, false, body))).StatusCode);
        Assert.Equal(HttpStatusCode.Unauthorized, (await client.SendAsync(Ask(HttpMethod.Post, path, true, body.Replace("user-9", "user-8")))).StatusCode);
        Assert.Equal(HttpStatusCode.BadRequest, (await client.SendAsync(Ask(HttpMethod.Post, path, true, body.Replace("1345", "999")))).StatusCode);
        Assert.Equal(HttpStatusCode.OK, (await client.SendAsync(Ask(HttpMethod.Post, path, true, body))).StatusCode);
        var write = Assert.Single(site.Handler.Sent, r => r.Method == HttpMethod.Put);
        Assert.Equal("""{"data":{"planner_club":1345}}""", site.Handler.Bodies[write]);
        var page = await client.SendAsync(Ask(HttpMethod.Get, "/club-planner"));
        Assert.Equal("/club/1345/planner", page.Headers.Location?.OriginalString);
        Assert.True(page.Headers.CacheControl?.NoStore);
    }

    const string Round = """{"ok":true,"season":2026,"round":13,"name":null,"matches":[{"id":5,"kickoff":"2026-11-28T15:00:00Z","home":40,"away":50,"status":"NS","hg":null,"ag":null,"pick":null,"points":null,"model":null,"model_points":null}]}""";
    const string XiRound = """{"ok":true,"season":2026,"round":13,"name":null,"matches":[{"id":5,"kickoff":"2026-11-28T15:00:00Z","close":"2026-11-28T13:30:00Z","home":40,"away":50,"status":"NS","sides":{"40":{"pick":null,"model":null,"started":null,"mine":null,"model_points":null}}}]}""";
    static string stamp = "2026-11-23T01:00:00+00:00";
    static string Doc(string at) => $$$"""{"ok":true,"updated_at":"{{{at}}}","doc":{"model":"fantasy v1.6","players":[[1,"Secret Player"]]}}""";
    static SiteFactory Make(Func<string>? at = null) => new("production", r => Fn(r) switch
    {
        "fantasy_points_stamp" => StubHandler.Json($$"""{"ok":true,"updated_at":"{{(at ?? (() => stamp))()}}"}"""),
        "fantasy_points_doc" => StubHandler.Json(Doc((at ?? (() => stamp))())),
        "btm_round" => StubHandler.Json(Round),
        "btm_table" => StubHandler.Json("""{"ok":true,"season":2026,"round":null,"players":0,"top":[],"me":null,"model":[0,0,0,0]}"""),
        "btm_pick" => StubHandler.Json("""{"ok":true,"pick":[2,1],"model":"1-1"}"""),
        "btm_set_name" => StubHandler.Json("""{"ok":true,"name":"Fan"}"""),
        "btm_xi_round" => StubHandler.Json(XiRound),
        "btm_xi_squad" => StubHandler.Json("""[[1,"A Keeper","G"],[2,"A Back","D"]]"""),
        "btm_xi_pick" => StubHandler.Json("""{"ok":true,"pick":[[1,"A Keeper"]]}"""),
        "btm_xi_table" => StubHandler.Json("""{"ok":true,"season":2026,"round":null,"players":0,"top":[],"me":null}"""),
        "email_prefs_get" => StubHandler.Json("""{"ok":true,"asked":false,"weekly":false}"""),
        "email_prefs_set" => StubHandler.Json("""{"ok":true,"asked":true,"weekly":true}"""),
        "email_unsubscribe" => StubHandler.Json("""{"ok":true}"""),
        "email_results_stop" => StubHandler.Json("""{"ok":true}"""),
        "email_site_news_get" => StubHandler.Json("""{"ok":true,"asked":false,"news":false}"""),
        "email_site_news_set" => StubHandler.Json("""{"ok":true,"asked":true,"news":true}"""),
        "email_site_news_stop" => StubHandler.Json("""{"ok":true}"""),
        "btm_board" => StubHandler.Json("""{"ok":true,"season":2026,"round":14,"players":1,"top":[[1,"Fan",70.5,11,1,9,2,2,2,1,1,1,true]],"me":null,"model":[36,4,1,1,2,4],"bots":[["Home Banker Hal","Backs the home side 1-0 every time.",63.0,20,2,18,0,1,2,1,1,2]]}"""),
        "site_doc" when r.RequestUri!.Query.Contains("p_key=site&") => StubHandler.Json("""{"generated_at":"","competitions":{},"teams":{"40":"Liverpool","50":"Manchester City"}}"""),
        _ => StubHandler.Json("null"),
    });

    [Fact]
    public async Task The_pages_are_shells_that_show_the_way_in_when_signed_out()
    {
        using var site = Make();
        foreach (var (path, island) in new[] { ("/fantasy-points", "fantasy-points"), ("/beat-the-model", "btm") })
        {
            var html = await (await Client(site).SendAsync(Ask(HttpMethod.Get, path, signedIn: false))).Content.ReadAsStringAsync();
            Assert.Contains($"data-island=\"{island}\"", html);
            if (island == "btm") Assert.Contains("href=\"/account?view=signin\"", html);
            Assert.DoesNotContain("Secret Player", html);
            var signedIn = await Client(site).SendAsync(Ask(HttpMethod.Get, path));
            Assert.True(signedIn.Headers.CacheControl is { Private: true, NoStore: true });
            Assert.Contains("Loading…", await signedIn.Content.ReadAsStringAsync());
        }
        Assert.DoesNotContain(site.Handler.Sent, x => Fn(x).StartsWith("btm_") || Fn(x).StartsWith("fantasy_points"));
    }

    // The paid line-ups offer (owner 2026-12-20): every signed-out visitor to Beat the Model is offered
    // it while subscribing can be bought, with the trial button; without payments, nobody signed out is
    [Fact]
    public async Task Beat_the_Model_offers_the_line_ups_to_signed_out_visitors_while_payments_are_on()
    {
        var pay = new Dictionary<string, string>
        {
            ["STRIPE_SECRET_KEY"] = "sk_test_1", ["STRIPE_WEBHOOK_SECRET"] = "whsec_test", ["STRIPE_PRICE_MONTHLY"] = "price_m",
            ["STRIPE_PRICE_YEARLY"] = "price_y", ["SUPABASE_SERVICE_KEY"] = "service",
            ["STRIPE_PRICE_FOUNDER_MONTHLY"] = "price_fm", ["STRIPE_PRICE_FOUNDER_YEARLY"] = "price_fy",
        };
        using var on = new SiteFactory("production", _ => StubHandler.Json("null"), pay);
        var html = await (await Client(on).SendAsync(Ask(HttpMethod.Get, "/beat-the-model", signedIn: false))).Content.ReadAsStringAsync();
        Assert.Contains("\"offer\":true,\"pay\":true", html);
        using var off = new SiteFactory("production", _ => StubHandler.Json("null"));
        html = await (await Client(off).SendAsync(Ask(HttpMethod.Get, "/beat-the-model", signedIn: false))).Content.ReadAsStringAsync();
        Assert.Contains("\"offer\":false,\"pay\":false,\"record\":null", html);
    }

    [Fact]
    public async Task Both_are_in_the_menu_for_everyone()
    {
        using var site = Make();
        var html = await (await Client(site).SendAsync(Ask(HttpMethod.Get, "/clubs", signedIn: false))).Content.ReadAsStringAsync();
        Assert.Contains("href=\"/beat-the-model\"", html);
        Assert.Contains("href=\"/fantasy-points\"", html);
    }

    [Fact]
    public async Task The_points_are_checked_per_visitor_and_the_document_kept_until_it_changes()
    {
        var at = stamp;
        using var site = Make(() => at);
        var first = await Client(site).SendAsync(Ask(HttpMethod.Get, "/fantasy/points"));
        Assert.True(first.Headers.CacheControl is { Private: true, NoStore: true });
        Assert.Contains("Secret Player", await first.Content.ReadAsStringAsync());
        // gzipped once on the server for a browser (or Cloudflare) that takes it
        var packed = await Client(site).SendAsync(Ask(HttpMethod.Get, "/fantasy/points", gzip: true));
        Assert.Equal("gzip", packed.Content.Headers.ContentEncoding.Single());
        using (var gz = new GZipStream(await packed.Content.ReadAsStreamAsync(), CompressionMode.Decompress))
        using (var read = new StreamReader(gz)) Assert.Equal(Doc(at), await read.ReadToEndAsync());
        // every ask checks the visitor; the document is asked for once while the stamp stands
        Assert.Equal(2, site.Handler.Sent.Count(x => Fn(x) == "fantasy_points_stamp"));
        Assert.Single(site.Handler.Sent, x => Fn(x) == "fantasy_points_doc");
        Assert.All(site.Handler.Sent.Where(x => Fn(x).StartsWith("fantasy_points")), x => Assert.Equal("Bearer access-9", x.Headers.Authorization!.ToString()));
        // the nightly export changes it: asked for again
        at = "2026-11-24T01:00:00+00:00";
        Assert.Contains(at, await (await Client(site).SendAsync(Ask(HttpMethod.Get, "/fantasy/points"))).Content.ReadAsStringAsync());
        Assert.Equal(2, site.Handler.Sent.Count(x => Fn(x) == "fantasy_points_doc"));
        // signed out (owner, 2026-12-23): the same copy, the stamp asked once between them with no sign-in
        for (var i = 0; i < 3; i++)
        {
            var outside = await Client(site).SendAsync(Ask(HttpMethod.Get, "/fantasy/points", signedIn: false));
            Assert.True(outside.Headers.CacheControl is { Private: true, NoStore: true });
            Assert.Contains("Secret Player", await outside.Content.ReadAsStringAsync());
        }
        Assert.Single(site.Handler.Sent, x => Fn(x) == "fantasy_points_stamp" && x.Headers.Authorization is null);
        Assert.Equal(2, site.Handler.Sent.Count(x => Fn(x) == "fantasy_points_doc"));
    }

    // Until the migration that opens them is applied the database turns a signed-out visitor away:
    // told to sign in, whether it says so or won't run the function, and FPL is never asked
    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public async Task A_signed_out_visitor_the_database_refuses_is_told_to_sign_in(bool forbidden)
    {
        using var site = new SiteFactory("production", _ => forbidden ? new HttpResponseMessage(HttpStatusCode.Unauthorized) { Content = new StringContent("{}") }
            : StubHandler.Json("""{"ok":false,"error":"Sign in to see this"}"""));
        foreach (var path in new[] { "/fantasy/points", "/fantasy/team?entry=5", "/fantasy/squad?entry=5", "/fantasy/transfers?entry=5" })
        {
            var r = await Client(site).SendAsync(Ask(HttpMethod.Get, path, signedIn: false));
            Assert.Equal(HttpStatusCode.Unauthorized, r.StatusCode);
            Assert.Contains("Sign in to see this", await r.Content.ReadAsStringAsync());
        }
    }

    [Fact]
    public void Signed_out_lookups_are_limited_by_visitor_and_all_together()
    {
        var fpl = new FplSquadClient(new HttpClient());
        var now = DateTimeOffset.Parse("2026-12-23T12:00:00Z");
        Assert.Equal(FplSquadClient.Allowed, Enumerable.Range(0, 30).Count(_ => fpl.MayAsk("one", now, signedOut: true)));
        Assert.Equal(FplSquadClient.AllowedSignedOut - FplSquadClient.Allowed, Enumerable.Range(0, 500).Count(i => fpl.MayAsk($"v{i}", now, signedOut: true)));
        Assert.True(fpl.MayAsk("signed in", now));                                   // an account isn't held back by them
        Assert.True(fpl.MayAsk("one", now + FplSquadClient.Window, signedOut: true));
    }

    // After a restart the first signed-in page a browser opens fetches the points in the background,
    // as that visitor; the Fantasy points page then finds them kept (owner 2026-12-22)
    [Fact]
    public async Task A_signed_in_page_fetches_the_points_ahead_after_a_restart()
    {
        using var site = Make();
        var page = Ask(HttpMethod.Get, "/beat-the-model");
        page.Headers.Add("Accept", "text/html");
        await Client(site).SendAsync(page);
        for (var i = 0; i < 100 && site.Services.GetRequiredService<FantasyPointsCache>().Kept is null; i++) await Task.Delay(20);
        Assert.Single(site.Handler.Sent, x => Fn(x) == "fantasy_points_doc");
        Assert.All(site.Handler.Sent.Where(x => Fn(x).StartsWith("fantasy_points")), x => Assert.Equal("Bearer access-9", x.Headers.Authorization!.ToString()));
        Assert.Contains("Secret Player", await (await Client(site).SendAsync(Ask(HttpMethod.Get, "/fantasy/points"))).Content.ReadAsStringAsync());
        Assert.Single(site.Handler.Sent, x => Fn(x) == "fantasy_points_doc");
        // signed out, nothing is fetched
        using var other = Make();
        var outside = Ask(HttpMethod.Get, "/beat-the-model", signedIn: false);
        outside.Headers.Add("Accept", "text/html");
        await Client(other).SendAsync(outside);
        await Task.Delay(100);
        Assert.DoesNotContain(other.Handler.Sent, x => Fn(x).StartsWith("fantasy_points"));
    }

    [Fact]
    public async Task A_round_comes_with_its_clubs_names_and_is_asked_as_the_visitor()
    {
        using var site = Make();
        var r = await Client(site).SendAsync(Ask(HttpMethod.Get, "/btm/round?r=13"));
        Assert.True(r.Headers.CacheControl is { Private: true, NoStore: true });
        var body = JsonDocument.Parse(await r.Content.ReadAsStringAsync()).RootElement;
        Assert.Equal("Liverpool", body.GetProperty("teams").GetProperty("40").GetString());
        Assert.Equal("Manchester City", body.GetProperty("teams").GetProperty("50").GetString());
        var asked = site.Handler.Sent.Single(x => Fn(x) == "btm_round");
        Assert.Equal("Bearer access-9", asked.Headers.Authorization!.ToString());
        Assert.Contains("\"p_round\":13", site.Handler.Bodies[asked]);
        // a round that can't be one is left to the database to choose
        await Client(site).SendAsync(Ask(HttpMethod.Get, "/btm/round?r=99"));
        Assert.DoesNotContain("\"p_round\":99", site.Handler.Bodies[site.Handler.Sent.Last(x => Fn(x) == "btm_round")]);
        Assert.Equal(HttpStatusCode.Unauthorized, (await Client(site).SendAsync(Ask(HttpMethod.Get, "/btm/round", signedIn: false))).StatusCode);
        Assert.Equal(HttpStatusCode.Unauthorized, (await Client(site).SendAsync(Ask(HttpMethod.Get, "/btm/table", signedIn: false))).StatusCode);
    }

    [Fact]
    public async Task A_pick_and_a_name_are_saved_as_the_visitor_and_bad_ones_refused()
    {
        using var site = Make();
        Assert.Equal(HttpStatusCode.Unauthorized, (await Client(site).SendAsync(Ask(HttpMethod.Post, "/btm/pick", signedIn: false, json: """{"fixture":5,"home":2,"away":1}"""))).StatusCode);
        Assert.Equal(HttpStatusCode.BadRequest, (await Client(site).SendAsync(Ask(HttpMethod.Post, "/btm/pick", json: """{"fixture":5,"home":"2","away":1}"""))).StatusCode);
        Assert.Equal(HttpStatusCode.BadRequest, (await Client(site).SendAsync(Ask(HttpMethod.Post, "/btm/pick", json: """{"fixture":5,"home":1.5,"away":1}"""))).StatusCode);
        var pick = await Client(site).SendAsync(Ask(HttpMethod.Post, "/btm/pick", json: """{"fixture":5,"home":2,"away":1}"""));
        Assert.Contains("\"model\":\"1-1\"", await pick.Content.ReadAsStringAsync());
        var picked = site.Handler.Sent.Single(x => Fn(x) == "btm_pick");
        Assert.Contains("\"p_fixture\":5,\"p_home\":2,\"p_away\":1", site.Handler.Bodies[picked]);
        Assert.Equal("Bearer access-9", picked.Headers.Authorization!.ToString());

        Assert.Equal(HttpStatusCode.BadRequest, (await Client(site).SendAsync(Ask(HttpMethod.Post, "/btm/name", json: """{"name":7}"""))).StatusCode);
        await Client(site).SendAsync(Ask(HttpMethod.Post, "/btm/name", json: """{"name":"Fan"}"""));
        Assert.Contains("\"p_name\":\"Fan\"", site.Handler.Bodies[site.Handler.Sent.Single(x => Fn(x) == "btm_set_name")]);
        // a post from anywhere but the site's own pages goes no further
        var elsewhere = new HttpRequestMessage(HttpMethod.Post, "/btm/pick") { Content = new StringContent("""{"fixture":5,"home":2,"away":1}""", Encoding.UTF8, "application/json") };
        elsewhere.Headers.Add("Cookie", Cookie());
        elsewhere.Headers.Add("Origin", "https://evil.example");
        await Client(site).SendAsync(elsewhere);
        Assert.Single(site.Handler.Sent, x => Fn(x) == "btm_pick");
    }

    [Fact]
    public async Task Line_ups_are_asked_as_the_visitor_and_an_xi_must_be_eleven_different_players()
    {
        using var site = Make();
        Assert.Equal(HttpStatusCode.Unauthorized, (await Client(site).SendAsync(Ask(HttpMethod.Get, "/btm/xi/round", signedIn: false))).StatusCode);
        var round = await Client(site).SendAsync(Ask(HttpMethod.Get, "/btm/xi/round?r=13"));
        Assert.True(round.Headers.CacheControl is { Private: true, NoStore: true });
        Assert.Contains("\"teams\":{\"40\":\"Liverpool\",\"50\":\"Manchester City\"}", await round.Content.ReadAsStringAsync());
        Assert.Equal("Bearer access-9", site.Handler.Sent.Single(x => Fn(x) == "btm_xi_round").Headers.Authorization!.ToString());

        var eleven = string.Join(",", Enumerable.Range(1, 11));
        Assert.Equal(HttpStatusCode.BadRequest, (await Client(site).SendAsync(Ask(HttpMethod.Post, "/btm/xi/pick", json: $$"""{"fixture":5,"team":40,"players":[{{string.Join(",", Enumerable.Range(1, 10))}}]}"""))).StatusCode);
        Assert.Equal(HttpStatusCode.BadRequest, (await Client(site).SendAsync(Ask(HttpMethod.Post, "/btm/xi/pick", json: $$"""{"fixture":5,"team":40,"players":[1,1,2,3,4,5,6,7,8,9,10]}"""))).StatusCode);
        await Client(site).SendAsync(Ask(HttpMethod.Post, "/btm/xi/pick", json: $$"""{"fixture":5,"team":40,"players":[{{eleven}}]}"""));
        var picked = site.Handler.Sent.Single(x => Fn(x) == "btm_xi_pick");
        Assert.Contains($"\"p_fixture\":5,\"p_team\":40,\"p_players\":[{eleven}]", site.Handler.Bodies[picked]);
        Assert.Equal("Bearer access-9", picked.Headers.Authorization!.ToString());
    }

    [Fact]
    public async Task A_squad_is_kept_once_for_everyone_and_asked_without_a_token()
    {
        using var site = Make();
        for (var i = 0; i < 3; i++)
            Assert.Contains("A Keeper", await (await Client(site).SendAsync(Ask(HttpMethod.Get, "/btm/xi/squad?team=40", signedIn: i == 0))).Content.ReadAsStringAsync());
        var asked = site.Handler.Sent.Single(x => Fn(x) == "btm_xi_squad");
        Assert.Null(asked.Headers.Authorization is { Scheme: "Bearer" } a && a.Parameter == "access-9" ? a : null);
        Assert.Equal(HttpStatusCode.BadRequest, (await Client(site).SendAsync(Ask(HttpMethod.Get, "/btm/xi/squad?team=x"))).StatusCode);
    }

    [Fact]
    public async Task The_email_switch_is_the_visitors_own_and_unsubscribing_needs_only_the_token()
    {
        using var site = Make();
        Assert.Equal(HttpStatusCode.Unauthorized, (await Client(site).SendAsync(Ask(HttpMethod.Get, "/email/prefs", signedIn: false))).StatusCode);
        Assert.Equal(HttpStatusCode.BadRequest, (await Client(site).SendAsync(Ask(HttpMethod.Post, "/email/prefs", json: """{"weekly":"yes"}"""))).StatusCode);
        await Client(site).SendAsync(Ask(HttpMethod.Post, "/email/prefs", json: """{"weekly":true}"""));
        var set = site.Handler.Sent.Single(x => Fn(x) == "email_prefs_set");
        Assert.Contains("\"p_weekly\":true", site.Handler.Bodies[set]);
        Assert.Equal("Bearer access-9", set.Headers.Authorization!.ToString());

        // the email's link: a page with a button, and nothing changed by opening it
        const string token = "11111111-2222-3333-4444-555555555555";
        var page = await (await Client(site).SendAsync(Ask(HttpMethod.Get, $"/email/unsubscribe?t={token}", signedIn: false))).Content.ReadAsStringAsync();
        Assert.Contains($"action=\"/email/stop?t={token}\"", page);
        Assert.DoesNotContain(site.Handler.Sent, x => Fn(x) == "email_unsubscribe");
        // a mail app's one-click post comes from its own servers, with no Origin: let through
        var oneClick = new HttpRequestMessage(HttpMethod.Post, $"/email/stop?t={token}") { Content = new StringContent("List-Unsubscribe=One-Click", Encoding.UTF8, "application/x-www-form-urlencoded") };
        var answer = await Client(site).SendAsync(oneClick);
        Assert.Equal(HttpStatusCode.OK, answer.StatusCode);
        Assert.Contains($"\"p_token\":\"{token}\"", site.Handler.Bodies[site.Handler.Sent.Single(x => Fn(x) == "email_unsubscribe")]);
        // other posts from outside are still refused
        var elsewhere = new HttpRequestMessage(HttpMethod.Post, "/email/prefs") { Content = new StringContent("""{"weekly":true}""", Encoding.UTF8, "application/json") };
        elsewhere.Headers.Add("Cookie", Cookie());
        Assert.Equal(HttpStatusCode.Forbidden, (await Client(site).SendAsync(elsewhere)).StatusCode);
    }

    // The site news (T-127): its own switch, asked as the visitor, and its own unsubscribe
    [Fact]
    public async Task The_site_news_has_its_own_switch_and_its_link_stops_only_it()
    {
        using var site = Make();
        Assert.Equal(HttpStatusCode.Unauthorized, (await Client(site).SendAsync(Ask(HttpMethod.Get, "/email/news", signedIn: false))).StatusCode);
        Assert.Equal(HttpStatusCode.BadRequest, (await Client(site).SendAsync(Ask(HttpMethod.Post, "/email/news", json: """{"news":"yes"}"""))).StatusCode);
        var got = await Client(site).SendAsync(Ask(HttpMethod.Get, "/email/news"));
        Assert.True(got.Headers.CacheControl is { Private: true, NoStore: true });
        await Client(site).SendAsync(Ask(HttpMethod.Post, "/email/news", json: """{"news":true}"""));
        var set = site.Handler.Sent.Single(x => Fn(x) == "email_site_news_set");
        Assert.Contains("\"p_on\":true", site.Handler.Bodies[set]);
        Assert.Equal("Bearer access-9", set.Headers.Authorization!.ToString());
        Assert.DoesNotContain(site.Handler.Sent, x => Fn(x) == "email_prefs_set");     // never answers the round email

        const string token = "11111111-2222-3333-4444-555555555555";
        var page = await (await Client(site).SendAsync(Ask(HttpMethod.Get, $"/email/unsubscribe?t={token}&k=news", signedIn: false))).Content.ReadAsStringAsync();
        Assert.Contains($"action=\"/email/stop?t={token}&amp;k=news\"", page);
        Assert.Contains("The site news", page);
        var oneClick = new HttpRequestMessage(HttpMethod.Post, $"/email/stop?t={token}&k=news") { Content = new StringContent("List-Unsubscribe=One-Click", Encoding.UTF8, "application/x-www-form-urlencoded") };
        var answer = await Client(site).SendAsync(oneClick);
        Assert.Contains("site news", await answer.Content.ReadAsStringAsync());
        Assert.Contains($"\"p_token\":\"{token}\"", site.Handler.Bodies[site.Handler.Sent.Single(x => Fn(x) == "email_site_news_stop")]);
        Assert.DoesNotContain(site.Handler.Sent, x => Fn(x) is "email_unsubscribe" or "email_results_stop");
    }

    [Fact]
    public async Task The_results_emails_link_stops_only_the_results_email()
    {
        using var site = Make();
        const string token = "11111111-2222-3333-4444-555555555555";
        var page = await (await Client(site).SendAsync(Ask(HttpMethod.Get, $"/email/unsubscribe?t={token}&k=results", signedIn: false))).Content.ReadAsStringAsync();
        Assert.Contains($"action=\"/email/stop?t={token}&amp;k=results\"", page);
        Assert.Contains("The results and news emails", page);
        Assert.Empty(site.Handler.Sent.Where(x => Fn(x) is "email_results_stop" or "email_unsubscribe"));
        var oneClick = new HttpRequestMessage(HttpMethod.Post, $"/email/stop?t={token}&k=results") { Content = new StringContent("List-Unsubscribe=One-Click", Encoding.UTF8, "application/x-www-form-urlencoded") };
        var answer = await Client(site).SendAsync(oneClick);
        Assert.Equal(HttpStatusCode.OK, answer.StatusCode);
        Assert.Contains("results and news emails", await answer.Content.ReadAsStringAsync());
        Assert.Contains($"\"p_token\":\"{token}\"", site.Handler.Bodies[site.Handler.Sent.Single(x => Fn(x) == "email_results_stop")]);
        Assert.DoesNotContain(site.Handler.Sent, x => Fn(x) == "email_unsubscribe");
    }

    [Fact]
    public async Task The_leaderboard_is_asked_as_the_visitor_for_the_season_or_a_round()
    {
        using var site = Make();
        Assert.Equal(HttpStatusCode.Unauthorized, (await Client(site).SendAsync(Ask(HttpMethod.Get, "/btm/board", signedIn: false))).StatusCode);
        var board = await Client(site).SendAsync(Ask(HttpMethod.Get, "/btm/board?r=14"));
        Assert.True(board.Headers.CacheControl is { Private: true, NoStore: true });
        var text = await board.Content.ReadAsStringAsync();
        Assert.Contains("\"Fan\",70.5", text);
        Assert.Contains("\"Home Banker Hal\"", text);
        var asked = site.Handler.Sent.Single(x => Fn(x) == "btm_board");
        Assert.Contains("\"p_round\":14", site.Handler.Bodies[asked]);
        Assert.Equal("Bearer access-9", asked.Headers.Authorization!.ToString());
    }

    [Fact]
    public void The_react_entry_is_read_from_vites_manifest_and_nothing_odd_is_taken()
    {
        Assert.Equal("islands-AbC_12-x.js", ClientAssets.EntryOf("""{"src/islands.tsx":{"file":"islands-AbC_12-x.js","isEntry":true},"x":{"file":"BeatTheModelPage-1.js"}}"""));
        Assert.Null(ClientAssets.EntryOf("""{"src/islands.tsx":{"file":"../evil.js","isEntry":true}}"""));
        Assert.Null(ClientAssets.EntryOf("not json"));
        Assert.Null(ClientAssets.EntryOf(null));
    }
}
