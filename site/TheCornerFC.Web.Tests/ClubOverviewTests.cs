using System.Net;

namespace TheCornerFC.Web.Tests;

// A club's Overview against a stand-in database: its injured and suspended list links a player
// only when he has a page (he is among the club's listed players). The site sweep of 2026-10-22
// found six such links to long-term absentees who had dropped out of the ranks, each a 404.
public class ClubOverviewTests
{
    const string Site = """
        {"generated_at":"2026-10-22T01:40:00+00:00","competitions":{"39":{"name":"Premier League","country":"England","type":"League"}},
         "teams":{"42":"Arsenal"},"match_fields":["id","kickoff","league","home","away","status"],
         "player_fields":["id","name","position","rank","team","league","nationality","age","seasons","estimated","lg_rank","lg_n","position_ranks","season"],
         "player_season_fields":["minutes","goals","assists"],"player_seasons":[2026,2025,2024],"player_future_seasons":[2027]}
        """;
    const string Rankings = """
        {"fields":["team","league","current","st","lt","played","form","in_league","attack","defence","home","away"],
         "rankings":[[42,39,1093.9,1094.1,1095.7,333,15.1,1,1071.9,1115.9,1089.8,1097.9]]}
        """;
    const string Players = """{"total":1,"rows":[[1460,"B. Saka","RW",88.1,42,39,"England",25,[88.1,86,84],[],2,600,{"W":88.1},[500,3,2]]]}""";
    const string Injuries = """
        {"teams":{"42":{"kickoff":"2026-10-25T14:00:00+00:00","upcoming":true,
          "players":[[1460,"B. Saka","Missing Fixture",null,1],[26095,"M. Sverko","Missing Fixture",null,30]]}}}
        """;

    [Fact]
    public void Chesterfield_reports_cover_missing_players_and_expire_without_changing_other_squads()
    {
        var players = new List<TheCornerFC.Web.Data.Player>
        {
            new(402633, "Cook", null, null, 1345, null, null, null, null, false),
            new(496955, "Elliott", null, null, 1345, null, null, null, null, false),
            new(365660, "Dyer", "CM", null, 1345, null, null, null, null, false),
            new(19915, "Grigg", "ST", null, 1345, null, null, null, null, false)
        };
        var loans = new Dictionary<int, TheCornerFC.Web.Data.ClubLoan>();
        TheCornerFC.Web.Site.ChesterfieldSquad.Apply(players, loans, new(2026, 12, 18));
        Assert.Contains(players, p => p.Name == "Cook" && p.Position == "CM");
        Assert.Contains(players, p => p.Name == "Elliott" && p.Position == "ST");
        Assert.Equal("Chelsea", loans[365660].ParentName);
        Assert.Equal("Solihull Moors", loans[19542].HostName);
        Assert.DoesNotContain(players, p => p.Id == 19915);
        Assert.Contains(players, p => p.Name == "Sissons" && p.Age == 19 && p.Nationality == "Malta");
        Assert.Contains(players, p => p.Name == "Whitney" && p.Age == 18 && p.Nationality == "England");
        loans.Clear();
        TheCornerFC.Web.Site.ChesterfieldSquad.Apply(players, loans, new(2026, 12, 27));
        Assert.False(loans.ContainsKey(19542));
        Assert.Single(players.Where(p => p.Name == "Whitney"));
    }

    [Fact]
    public void Planner_estimates_are_explicit_and_never_replace_locked_ratings()
    {
        var youth = new TheCornerFC.Web.Data.Player(-134501, "Sissons", "GK", null, 1345, null, null, null, null, false);
        var other = youth with { Id = -134502, Position = "CB" };
        Assert.NotNull(TheCornerFC.Web.Site.ClubPlans.Assess(youth).Basis);
        Assert.NotNull(TheCornerFC.Web.Site.ClubPlans.Assess(other).Score);
        var gap = youth with { Id = 496955, Seasons = [47.2], Position = "ST" };
        Assert.Equal(47.2, TheCornerFC.Web.Site.ClubPlans.Assess(gap).Score);
        Assert.Null(TheCornerFC.Web.Site.ClubPlans.Assess(gap with { Locked = true }).Score);
        Assert.Equal(59.1, TheCornerFC.Web.Site.ClubPlans.Assess(gap with { Rank = 59.1 }).Score);
    }

    [Fact]
    public async Task A_shirt_we_have_not_checked_takes_its_colours_from_kits_json_or_else_the_clubs_own_file()
    {
        static async Task<string> Hero(string kits)
        {
            using var site = new SiteFactory("production", r =>
            {
                var q = r.RequestUri!.Query;
                if (r.RequestUri.AbsolutePath.EndsWith("site_players")) return StubHandler.Json(Players);
                return StubHandler.Json(q.Contains("p_key=site&") ? Site.Replace("\"Arsenal\"", "\"Anytown\"") : q.Contains("p_key=rankings") ? Rankings : q.Contains("p_key=kits") ? kits
                    : """{"id":42,"fields":[],"matches":[],"colors":["ef0107","ffffff"]}""");
            });
            return await site.CreateClient(new() { BaseAddress = new Uri("https://thecornerfc.com") }).GetStringAsync("/club/42/planner");
        }
        Assert.Contains("fill=\"#ea0006\"", await Hero("null"));                        // its own file's colours
        Assert.Contains("fill=\"#fdb913\"", await Hero("""{"kits":{"42":["fdb913","231f20"]}}"""));
    }

    [Fact]
    public async Task Planner_shows_both_loan_directions_without_treating_a_borrower_as_the_owner()
    {
        const string club = """
            {"id":42,"fields":[],"matches":[],"positions":{"1460":[["LW",180],["RB",179],["SUB",300]]},
             "starts":{"xi":[[1460,"RW"],[123,"GK"]],"xi_league":[39,39]},"loans":[
              {"player":1460,"parent":50,"host":42,"parentName":"City","hostName":"Arsenal","since":"2026-08-01"},
              {"player":123,"parent":42,"host":51,"parentName":"Arsenal","hostName":"Rovers","since":"2026-08-02",
               "name":"A. Keeper","position":"GK","age":19}]}
            """;
        using var site = new SiteFactory("production", r =>
        {
            if (r.RequestUri!.AbsolutePath.EndsWith("site_players"))
                return StubHandler.Json(r.Content!.ReadAsStringAsync().Result.Contains("p_ids")
                    ? """{"total":1,"rows":[[123,"A. Keeper","GK",62.4,51,39,"England",19,[62.4],[],1,10,{},[300,0,0]]]}"""
                    : Players);
            var q = r.RequestUri.Query;
            return StubHandler.Json(q.Contains("p_key=site&") ? Site : q.Contains("p_key=rankings") ? Rankings
                : q.Contains("p_key=born") ? "{\"years\":{\"1460\":2005}}" : club);
        });
        var client = site.CreateClient(new() { BaseAddress = new Uri("https://thecornerfc.com") });
        var html = await client.GetStringAsync("/club/42/planner");
        Assert.Contains("On loan from City", html);
        Assert.Contains("Out on loan", html);
        Assert.Contains("On loan at Rovers", html);
        Assert.Contains("/player/123", html);
        Assert.Contains("\"ability\":62.4", html);
        Assert.Contains("\"cover\":[\"LW\"]", html);
        Assert.Contains("\"starts\":1,\"games\":2", html);
        Assert.Contains("\"born\":[2005,2005]", html);                   // for the squad list's under-21s
        Assert.DoesNotContain("300,000", html);
        Assert.Contains("No verified contract dates", html);
        // (the plan's old list view, from a saved link)
        var editor = await client.GetAsync("/club/42/planner?edit=true");
        Assert.Equal("/club/42/planner", editor.RequestMessage!.RequestUri!.PathAndQuery);
        Assert.Contains("\"canPlan\":false", html);
        Assert.Contains("What subscribers get", html);
    }

    [Fact]
    public async Task Signed_in_planner_reads_the_visitors_saved_decisions_and_clubs_privately()
    {
        using var site = new SiteFactory("production", r =>
        {
            if (r.RequestUri!.AbsolutePath.EndsWith("my_subscription")) return StubHandler.Json(Subscribed(true));
            if (r.RequestUri!.AbsolutePath.EndsWith("club_plan_get"))
            {
                Assert.Equal("Bearer my-token", r.Headers.Authorization!.ToString());
                return StubHandler.Json(r.Content!.ReadAsStringAsync().Result.Contains("p_club")
                    ? """{"plan":{"1460":{"move":"Renew"}},"revision":null}""" : "[42]");
            }
            if (r.RequestUri.AbsolutePath.EndsWith("site_players")) return StubHandler.Json(Players);
            var q = r.RequestUri.Query;
            return StubHandler.Json(q.Contains("p_key=site&") ? Site : q.Contains("p_key=rankings") ? Rankings : "null");
        });
        using var client = site.CreateClient(new() { BaseAddress = new Uri("https://thecornerfc.com"), AllowAutoRedirect = false, HandleCookies = false });
        var session = new TheCorner.Core.Session("my-token", "refresh", DateTimeOffset.UtcNow.AddHours(1).ToUnixTimeSeconds(), "user-1", "fan@example.com");
        client.DefaultRequestHeaders.Add("Cookie", TheCorner.Core.Sessions.Cookie + "=" +
            Convert.ToBase64String(System.Text.Json.JsonSerializer.SerializeToUtf8Bytes(session)));
        var squad = await client.GetStringAsync("/club/42/planner");
        Assert.Contains("aria-current=\"page\">Planner</a>", squad);
        Assert.Contains("id=\"pn-k\"", squad);                        // the squad stands in the club's own shirt
        Assert.Contains("Forwards", squad);
        Assert.Contains("30 Jun 2030", squad);
        Assert.Contains("300,000", squad);
        Assert.Contains("data-island=\"squad-pitch\"", squad);
        Assert.Contains("Renew", squad);
        Assert.DoesNotContain("Renew", await client.GetStringAsync("/club/42/planner?list=true"));
        Assert.DoesNotContain("club-mini-table", squad);
        var page = await client.GetAsync("/club/42/planner?edit=true");
        Assert.Equal("/club/42/planner", page.Headers.Location?.OriginalString);
        var landing = await client.GetAsync("/club-planner");
        Assert.Equal("/club/42/planner", landing.Headers.Location?.OriginalString);
        Assert.True(landing.Headers.CacheControl?.NoStore);
        Assert.Contains("\"saved\":[42]", await client.GetStringAsync("/club-planner?change=true"));
    }

    static string Subscribed(bool yes) =>
        $$"""{"paywall":true,"signed_in":true,"subscriber":{{(yes ? "true" : "false")}},"status":null,"plan":null,"renews_at":null,"ends":false}""";

    [Fact]
    public void The_planners_way_in_promises_the_trial_only_to_those_who_can_have_it()
    {
        static TheCornerFC.Web.Pages.ClubTabs.PlannerModel.Offer Way(bool pay, bool signedIn, string? status) =>
            TheCornerFC.Web.Pages.ClubTabs.PlannerModel.WayIn("Arsenal", pay, signedIn, status);
        var visitor = Way(true, false, null);
        Assert.Equal("Plan Arsenal's transfers free for 7 days. No card needed.", visitor.Text);
        Assert.Equal(("Create a free account", "/account?view=signup&then=subscribe"), (visitor.Go, visitor.Href));
        var account = Way(true, true, null);
        Assert.Equal(("Start 7 days free", "/account?view=subscribe"), (account.Go, account.Href));
        Assert.Equal("What subscribers get", Way(true, true, "canceled").Go);   // has had its trial
        Assert.DoesNotContain("free", Way(false, false, null).Text);            // nothing to buy yet
    }

    [Fact]
    public async Task A_free_account_sees_the_squad_but_plans_nothing()
    {
        using var site = new SiteFactory("production", r =>
        {
            var path = r.RequestUri!.AbsolutePath;
            if (path.EndsWith("my_subscription")) return StubHandler.Json(Subscribed(false));
            Assert.False(path.EndsWith("club_plan_get"), "a free account's plan isn't read");
            if (path.EndsWith("site_players")) return StubHandler.Json(Players);
            var q = r.RequestUri.Query;
            return StubHandler.Json(q.Contains("p_key=site&") ? Site : q.Contains("p_key=rankings") ? Rankings : "null");
        });
        using var client = site.CreateClient(new() { BaseAddress = new Uri("https://thecornerfc.com"), AllowAutoRedirect = false, HandleCookies = false });
        var session = new TheCorner.Core.Session("my-token", "refresh", DateTimeOffset.UtcNow.AddHours(1).ToUnixTimeSeconds(), "user-1", "fan@example.com");
        client.DefaultRequestHeaders.Add("Cookie", TheCorner.Core.Sessions.Cookie + "=" +
            Convert.ToBase64String(System.Text.Json.JsonSerializer.SerializeToUtf8Bytes(session)));
        var squad = await client.GetStringAsync("/club/42/planner");
        Assert.Contains("30 Jun 2030", squad);                      // contracts stay free
        Assert.Contains("300,000", squad);                          // and so do wages
        Assert.Contains("\"canPlan\":false", squad);
        Assert.Contains("\"saved\":null", squad);
        Assert.DoesNotContain("\"future\":[", squad);              // no later seasons' ability
        var edit = await client.GetAsync("/club/42/planner?edit=true");
        Assert.Equal(System.Net.HttpStatusCode.Redirect, edit.StatusCode);
        Assert.Equal("/club/42/planner", edit.Headers.Location?.OriginalString);
    }

    [Fact]
    public async Task Planner_suggests_other_clubs_players_and_respects_hidden_ability()
    {
        using var site = new SiteFactory("production", r =>
        {
            if (r.RequestUri!.AbsolutePath.EndsWith("site_players"))
                return StubHandler.Json(Players.Replace("[88.1,86,84]", "null"));
            return StubHandler.Json(r.RequestUri.Query.Contains("p_key=site&") ? Site : Rankings);
        });
        var client = site.CreateClient(new() { BaseAddress = new Uri("https://thecornerfc.com") });
        var ours = await client.GetStringAsync("/club-planner?handler=Suggestions&club=42&position=RW");
        Assert.Equal("[]", ours);
        var theirs = await client.GetStringAsync("/club-planner?handler=Suggestions&club=50&position=RW");
        Assert.Contains("1460", theirs);
        Assert.DoesNotContain("88.1", theirs);
    }

    [Theory]
    [InlineData("/club-planner", "club-picker")]
    [InlineData("/club/42/planner", "cp-roster")]
    [InlineData("/club-planner?handler=Search&q=saka", "Arsenal")]
    public async Task Planner_lists_clubs_and_available_ratings(string path, string expected)
    {
        using var site = new SiteFactory("production", r =>
        {
            if (r.RequestUri!.AbsolutePath.EndsWith("site_players")) return StubHandler.Json(Players);
            var q = r.RequestUri.Query;
            return StubHandler.Json(q.Contains("p_key=site&") ? Site : q.Contains("p_key=rankings") ? Rankings : "null");
        });
        var html = await site.CreateClient(new() { BaseAddress = new Uri("https://thecornerfc.com") }).GetStringAsync(path);
        Assert.Contains(expected, html);
        if (path != "/club-planner")
        {
            Assert.Contains("1460", html);
            Assert.Contains("88.1", html);
        }
    }

    [Fact]
    public async Task The_injury_list_links_only_the_players_who_have_a_page()
    {
        using var site = new SiteFactory("production", r =>
        {
            var path = r.RequestUri!.AbsolutePath;
            var q = r.RequestUri.Query;
            if (path.EndsWith("site_players")) return StubHandler.Json(Players);
            if (path.EndsWith("site_matches")) return StubHandler.Json("""{"matches":[]}""");
            return StubHandler.Json(q.Contains("p_key=site&") ? Site : q.Contains("p_key=rankings") ? Rankings : q.Contains("p_key=injuries") ? Injuries : "null");
        });
        var r = await site.CreateClient(new() { BaseAddress = new Uri("https://thecornerfc.com") }).GetAsync("/club/42");
        Assert.Equal(HttpStatusCode.OK, r.StatusCode);
        var html = await r.Content.ReadAsStringAsync();
        Assert.Contains("<b class=\"inj-surname\"><a href=\"/player/1460\">", html);
        Assert.DoesNotContain("href=\"/player/26095\"", html);              // no page: his name, not a link
        Assert.Contains("Sverko", html);
    }

    [Fact]
    public void A_plan_keeps_a_january_move_apart_from_a_summer_one()
    {
        const string plan = "{\"1\":{\"start\":2026.5,\"move\":\"Sell\"},\"2\":{\"start\":2027,\"move\":\"Sell\"}}";
        var read = System.Text.Json.JsonSerializer.Deserialize<Dictionary<long, TheCornerFC.Web.Site.ClubPlans.Change>>(plan, TheCornerFC.Web.Data.Database.Json)!;
        Assert.Equal(2026.5, read[1].Start);
        var sent = System.Text.Json.JsonSerializer.Serialize(read, TheCornerFC.Web.Data.Database.Json);
        Assert.Contains("2026.5", sent);
        Assert.Contains(":2027,", sent.Replace("}", ","));
    }

    [Fact]
    public void The_planner_sends_skill_scores_only_where_the_database_gave_them()
    {
        var player = new TheCornerFC.Web.Data.Player(1, "Back", "RB", 80, 42, 1, null, null, null, false,
            Skills: new() { ["duels"] = 71.8, ["recent_mins"] = 1408 });
        Assert.Equal(new Dictionary<string, int> { ["duels"] = 72 }, TheCornerFC.Web.Site.ClubPlans.SkillsOf(player));
        Assert.Null(TheCornerFC.Web.Site.ClubPlans.SkillsOf(player with { Locked = true }));
        Assert.Null(TheCornerFC.Web.Site.ClubPlans.SkillsOf(player with { Skills = null }));
    }
}
