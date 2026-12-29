using System.Net;

namespace TheCornerFC.Web.Tests;

// A match's own page served whole, against a stand-in database
public class MatchPageTests
{
    const string Site = """
        {"generated_at":"2026-10-20T01:40:00+00:00","competitions":{"39":{"name":"Premier League","country":"England","type":"League"}},
         "teams":{"42":"Arsenal","49":"Chelsea"},
         "match_fields":["id","kickoff","league","round","home","away","status","hg","ag","p_home","p_draw","p_away","home_xg","away_xg","likely"]}
        """;
    const string Upcoming = """{"matches":[[1001,"2030-10-26T16:30:00+00:00",39,"Regular Season - 9",42,49,"NS",null,null,0.5,0.27,0.23,1.7,1.1,"2-1"]],"reasons":{"1001":[["strength",0.31]]},"paywall":false}""";
    const string Finished = """{"matches":[[1002,"2026-10-18T14:00:00+00:00",39,"Regular Season - 8",49,42,"FT",0,2,0.4,0.3,0.3,1.3,1.2,"1-1"]],"paywall":false}""";
    const string Locked = """{"matches":[[1003,"2030-10-26T16:30:00+00:00",39,"Regular Season - 9",42,49,"NS",null,null,null,null,null,null,null,null]],"paywall":true}""";

    static async Task<(HttpStatusCode Status, string Body, HttpResponseMessage R, SiteFactory F)> Get(string path, string matches = """{"matches":[]}""", Func<string, string?>? more = null)
    {
        var site = new SiteFactory("production", r =>
        {
            var p = r.RequestUri!.AbsolutePath;
            if (more?.Invoke(r.RequestUri.PathAndQuery) is { } own) return StubHandler.Json(own);
            if (p.EndsWith("site_matches")) return StubHandler.Json(matches);
            if (p.EndsWith("site_match_days")) return StubHandler.Json("""{"days":[["2026-10-18",39],["2030-10-26",39]],"leagues":[39],"intl":[]}""");
            if (r.RequestUri.Query.Contains("p_key=site&")) return StubHandler.Json(Site);
            if (r.RequestUri.Query.Contains("p_key=rankings")) return StubHandler.Json("""{"fields":["team"],"rankings":[]}""");
            if (r.RequestUri.Query.Contains("p_key=kits")) return StubHandler.Json("""{"kits":{"42":["ef0107","ffffff"]}}""");
            return StubHandler.Json("null");
        });
        var r = await site.CreateClient(new() { BaseAddress = new Uri("https://thecornerfc.com") }).GetAsync(path);
        return (r.StatusCode, await r.Content.ReadAsStringAsync(), r, site);
    }

    [Fact]
    public async Task A_match_to_come_shows_our_score_the_chances_and_why_and_names_both_sides_in_its_title()
    {
        var (status, body, r, f) = await Get("/match/1001", Upcoming);
        using var _ = f;
        Assert.Equal(HttpStatusCode.OK, status);
        Assert.Contains("<title>Arsenal vs Chelsea prediction · Premier League, Sat 26 Oct · The Corner FC</title>", body);
        Assert.Contains("<h1 class=\"app-title\">Arsenal v Chelsea</h1>", body);
        Assert.Contains("the model&#x27;s win, draw and loss chances", body);
        Assert.Contains("data-fixture=\"1001\"", body);
        Assert.Contains("<div class=\"mz-score mz-big\"><span>2</span><i>–</i><span>1</span></div>", body);
        Assert.Contains("aria-label=\"Out of 100: Arsenal win 50, draw 27, Chelsea win 23\"", body);
        Assert.Equal(50, body.Split("href=\"#mz-0\"").Length - 1);
        Assert.Equal(27, body.Split("href=\"#mz-1\"").Length - 1);
        Assert.Contains("<a href=\"/league/39\">Premier League</a>", body);
        Assert.Contains("The full working", body);
        Assert.Contains("Arsenal rated the stronger side", body);
        Assert.DoesNotContain(" style=", body[body.IndexOf("<main", StringComparison.Ordinal)..]);   // (the page policy allows none)
        Assert.Contains("public", r.Headers.CacheControl?.ToString());
    }

    [Fact]
    public async Task A_Premier_League_match_to_come_offers_Beat_the_Model_and_a_played_one_does_not()
    {
        var (_, upcoming, _, f1) = await Get("/match/1001", Upcoming);
        using var _1 = f1;
        Assert.Contains("href=\"/beat-the-model\">Predict this score</a>", upcoming);
        var (_, finished, _, f2) = await Get("/match/1002", Finished);
        using var _2 = f2;
        Assert.DoesNotContain("Predict this score", finished);
    }

    [Fact]
    public async Task Matches_invites_visitors_to_Beat_the_Model_only_when_a_Premier_League_match_is_to_come()
    {
        var (status, body, _, f1) = await Get("/matches?c=39", Upcoming);
        using var _1 = f1;
        Assert.Equal(HttpStatusCode.OK, status);
        Assert.Contains("class=\"play-banner\"", body);
        Assert.Contains("href=\"/beat-the-model\">Play Beat the Model</a>", body);
        var (_, played, _, f2) = await Get("/matches?c=39", Finished);
        using var _2 = f2;
        Assert.DoesNotContain("class=\"play-banner\"", played);
    }

    [Fact]
    public async Task A_finished_match_says_so_in_its_description_and_shows_the_score()
    {
        var (status, body, _, f) = await Get("/match/1002", Finished);
        using var _f = f;
        Assert.Equal(HttpStatusCode.OK, status);
        Assert.Contains("<title>Chelsea vs Arsenal result and prediction · Premier League, Sun 18 Oct · The Corner FC</title>", body);
        Assert.Contains("the result, the model&#x27;s prediction before kick-off", body);
        Assert.Contains("<div class=\"mz-score mz-big\"><span>0</span><i>–</i><span>2</span></div>", body);
        Assert.Contains("<b>We got this one wrong</b>We went for Chelsea. Arsenal won.", body);
        Assert.Contains("Arsenal won 30 of our 100 goes, and this was one of them.", body);
        Assert.DoesNotContain("Side by side", body);
    }

    [Fact]
    public async Task What_the_database_holds_back_stays_held_back()
    {
        var (status, body, _, f) = await Get("/match/1003", Locked);
        using var _f = f;
        Assert.Equal(HttpStatusCode.OK, status);
        Assert.Contains("are for subscribers", body);
        Assert.Contains("Both predicted line-ups are for subscribers.", body);
        Assert.Contains("href=\"/account?view=subscribe\"", body);
        Assert.Contains("mz-dark", body);
        Assert.DoesNotContain("mz-100", body);
        Assert.DoesNotContain("The full working", body);
        Assert.DoesNotContain("data-man", body);
        // nor is it asked for: only the free match's line-ups are
        Assert.DoesNotContain(f.Handler.Sent, x => x.RequestUri!.AbsolutePath.EndsWith("site_lineups"));
    }

    // "See an example": the newest finished match that had a prediction, on its own page, which
    // says what it is an example of and is kept out of search engines
    [Fact]
    public async Task See_an_example_goes_on_to_the_newest_finished_match_that_had_a_prediction()
    {
        const string season = """
            {"matches":[[1002,"2026-10-18T14:00:00+00:00",39,"Regular Season - 8",49,42,"FT",0,2,0.4,0.3,0.3,1.3,1.2,"1-1"],
             [1004,"2026-10-25T14:00:00+00:00",39,"Regular Season - 9",42,49,"FT",1,1,0.5,0.27,0.23,1.7,1.1,"2-1"],
             [1005,"2026-10-26T14:00:00+00:00",39,"Regular Season - 9",49,42,"FT",3,0,null,null,null,null,null,null],
             [1001,"2030-10-26T16:30:00+00:00",39,"Regular Season - 10",42,49,"NS",null,null,0.5,0.27,0.23,1.7,1.1,"2-1"]],"paywall":true}
            """;
        async Task<HttpResponseMessage> Go(string matches)
        {
            using var site = new SiteFactory("production", r => r.RequestUri!.AbsolutePath.EndsWith("site_matches") ? StubHandler.Json(matches)
                : r.RequestUri.Query.Contains("p_key=site&") ? StubHandler.Json(Site) : StubHandler.Json("null"));
            var r = await site.CreateClient(new() { AllowAutoRedirect = false, BaseAddress = new Uri("https://thecornerfc.com") }).GetAsync("/match/example");
            Assert.Contains("\"p_leagues\":[39]", site.Handler.Bodies[site.Handler.Sent.Single(x => x.RequestUri!.AbsolutePath.EndsWith("site_matches"))]);
            return r;
        }
        var to = await Go(season);
        Assert.Equal(HttpStatusCode.Redirect, to.StatusCode);
        Assert.Equal("/match/1004?example=1", to.Headers.Location!.ToString());
        Assert.Equal("noindex", to.Headers.GetValues("X-Robots-Tag").Single());
        // nothing played yet: the matches
        Assert.Equal("/matches", (await Go(Upcoming)).Headers.Location!.ToString());

        var (_, body, _, f) = await Get("/match/1002?example=1", Finished);
        using var _f = f;
        Assert.Contains("An example of what subscribers get.", body);
        Assert.Contains("<meta name=\"robots\" content=\"noindex\" />", body);
        // the same match at its own address, and a match to come, say nothing of it
        var (_, plain, _, f2) = await Get("/match/1002", Finished);
        using var _f2 = f2;
        Assert.DoesNotContain("An example of what subscribers get.", plain);
        Assert.DoesNotContain("content=\"noindex\"", plain);
        var (_, later, _, f3) = await Get("/match/1001?example=1", Upcoming);
        using var _f3 = f3;
        Assert.DoesNotContain("An example of what subscribers get.", later);
    }

    [Theory]
    [InlineData("/match/999")]          // no such match
    [InlineData("/match/abc")]
    [InlineData("/match/12345678901")]
    public async Task An_unknown_match_is_not_found(string path)
    {
        var (status, _, _, f) = await Get(path);
        using var _f = f;
        Assert.Equal(HttpStatusCode.NotFound, status);
    }

    [Fact]
    public async Task A_match_page_says_in_words_what_its_card_shows()
    {
        var (_, body, _, f) = await Get("/match/1001", Upcoming);
        using var _f = f;
        Assert.Contains("<div class=\"match-preview\">", body);
        Assert.Contains("Arsenal play Chelsea in the Premier League on Sat 26 Oct, kick-off 17:30 UK time.", body);
        Assert.Contains("The model gives Arsenal 50%, the draw 27% and Chelsea 23%, which makes it Arsenal favourites.", body);
        Assert.Contains("Its projected score is 1.7–1.1, and the single most likely score 2–1.", body);
    }

    [Fact]
    public async Task The_words_keep_out_what_the_paywall_holds_back()
    {
        var (_, body, _, f) = await Get("/match/1003", Locked);
        using var _f = f;
        Assert.Contains("appear here free 7 days before kick-off", body);
        Assert.DoesNotContain("The model gives", body);
        Assert.DoesNotContain("projected score is", body);
    }

    [Fact]
    public async Task A_played_match_says_the_result_and_whether_the_model_called_it()
    {
        var (_, body, _, f) = await Get("/match/1002", Finished);
        using var _f = f;
        Assert.Contains("Arsenal won 2–0 away at Chelsea in the Premier League on Sun 18 Oct.", body);
        Assert.Contains("Before kick-off the model gave Chelsea 40%, the draw 30% and Arsenal 30%, so the result was not the one it rated most likely.", body);
    }

    // Two elevens as the database gives them: [player, name, role, rank]
    static string Eleven(int from, string names, int? swap = null)
    {
        string[] roles = ["GK", "RB", "CB", "CB", "LB", "DM", "CM", "AM", "RW", "LW", "ST"];
        return "[" + string.Join(",", names.Split(' ').Select((n, i) => $"[{(i == swap ? 900 + from : from + i)},\"{n}\",\"{roles[i]}\",70]")) + "]";
    }
    const string ArsenalXi = "Raya White Saliba Gabriel Calafiori Rice Merino Ødegaard Saka Tzolis Havertz";
    const string ChelseaXi = "Sánchez James Fofana Colwill Cucurella Caicedo Lavia Palmer Neto Garnacho Delap";

    [Fact]
    public async Task A_played_match_marks_both_line_ups_and_says_who_we_named_instead()
    {
        var (_, body, _, f) = await Get("/match/1002", Finished, q => q.Contains("site_lineups")
            ? $$$"""{"actual":{"42":{{{Eleven(1, ArsenalXi)}}},"49":{{{Eleven(21, ChelseaXi)}}}},"prematch":{"42":{{{Eleven(1, ArsenalXi.Replace("Havertz", "Gyökeres"), 10)}}},"49":{{{Eleven(21, ChelseaXi)}}}}}""" : null);
        using var _f = f;
        Assert.Contains("Our line-ups: 21 of 22 right", body);
        Assert.Contains("10 of 11 right", body);
        Assert.Contains("11 of 11 right", body);
        Assert.Contains("aria-label=\"we missed him\">✗</em><b>Havertz</b><small>not Gyökeres</small>", body);
        Assert.Contains("<b>1 we missed</b>", body);
        // the home side plays down the page: its keeper first; the away side up it: its keeper last
        Assert.True(body.IndexOf("<b>Sánchez</b>", StringComparison.Ordinal) < body.IndexOf("<b>Delap</b>", StringComparison.Ordinal));
        Assert.True(body.IndexOf("<b>Havertz</b>", StringComparison.Ordinal) < body.IndexOf("<b>Raya</b>", StringComparison.Ordinal));
    }

    // The round's free match: its line-ups are open to a visitor, its score still isn't
    const string Next = """{"matches":[[1001,"2030-10-26T16:30:00+00:00",39,"Regular Season - 9",42,49,"NS",null,null,0.5,0.27,0.23,null,null,null]],"paywall":true}""";
    static string? FreeRound(string q, int free) => q.Contains("site_free_xi") ? $$"""{"fixture":{{free}}}"""
        : q.Contains("site_lineups") ? $$$"""{"xi":{"42":{{{Eleven(1, ArsenalXi)}}},"49":{{{Eleven(21, ChelseaXi)}}}},"ability":{"9":96}}"""
        : q.Contains("fantasy_points_stamp") ? """{"ok":true,"updated_at":"1"}"""
        : q.Contains("fantasy_points_doc") ? """
            {"ok":true,"updated_at":"1","doc":{"gameweeks":[{"id":9,"first_kickoff":"2030-10-26T16:30:00+00:00"}],"fields":["player","name","team","position"],
             "cell_fields":["gw","opponent","home","xp","minutes","goals","assists","p_start","p60"],"teams":{"42":["Arsenal","ARS"],"49":["Chelsea","CHE"],"50":["Man City","MCI"]},
             "players":[[9,"B. Saka",42,"M"],[31,"L. Delap",49,"F"],[60,"E. Haaland",50,"F"]],
             "cells":[[[0,49,true,5,80,0.4,0.2,0.91,0.8]],[[0,42,false,4,70,0.3,0.1,0.8,0.7]],[[0,42,false,7,80,0.9,0.1,0.9,0.8]]]}}
            """ : null;

    [Fact]
    public async Task The_free_match_opens_its_line_ups_to_everyone_but_not_our_score()
    {
        var (_, body, _, f) = await Get("/match/1001", Next, q => FreeRound(q, 1001));
        using var _f = f;
        Assert.Equal(22, body.Split("data-man=").Length - 1);
        Assert.Contains("Free this round", body);
        Assert.Contains("data-ability=\"96\"", body);
        Assert.Contains("mz-dark", body);
        // no fantasy figure is written into the page
        Assert.DoesNotContain("91%", body);
        // another match of the round stays shut
        var (_, shut, _, f2) = await Get("/match/1001", Next, q => FreeRound(q, 1002));
        using var _f2 = f2;
        Assert.DoesNotContain("data-man", shut);
    }

    [Fact]
    public async Task The_players_figures_go_only_to_someone_who_may_see_the_line_ups()
    {
        var (_, open, r, f) = await Get("/match/1001/figures", Next, q => FreeRound(q, 1001));
        using var _f = f;
        // (no goals figure goes out, only how each compares with the likeliest)
        Assert.Equal("""{"ok":true,"start":{"9":91,"31":80},"scorers":[{"id":9,"name":"Saka","home":true,"of100":100},{"id":31,"name":"Delap","home":false,"of100":75}]}""", open);
        Assert.Contains("no-store", r.Headers.CacheControl?.ToString());
        var (_, shut, _, f2) = await Get("/match/1001/figures", Next, q => FreeRound(q, 1002));
        using var _f2 = f2;
        Assert.Equal("""{"ok":false}""", shut);
        var (_, played, _, f3) = await Get("/match/1002/figures", Finished, q => FreeRound(q, 1002));
        using var _f3 = f3;
        Assert.Equal("""{"ok":false}""", played);
    }

    [Theory]
    [InlineData(new[] { 17, 22, 61 }, new[] { 18, 22, 60 }, "The bookmakers make it 18, 22 and 60, so we almost agree.")]
    [InlineData(new[] { 30, 25, 45 }, new[] { 20, 25, 55 }, "The bookmakers make it 20, 25 and 55. We think Everton have more of a chance than they do.")]
    public void How_we_compare_with_the_bookmakers_is_said_in_words(int[] ours, int[] theirs, string words) =>
        Assert.Equal(words, TheCornerFC.Web.Site.MatchView.Bookmakers(ours, theirs, "Everton", "Man City"));
}
