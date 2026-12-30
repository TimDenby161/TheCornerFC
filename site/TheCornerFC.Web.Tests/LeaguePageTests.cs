using System.Net;

namespace TheCornerFC.Web.Tests;

// A competition's page served whole, against a stand-in database
public class LeaguePageTests
{
    const string Site = """{"generated_at":"2026-10-18T01:40:00+00:00","competitions":{"39":{"name":"Premier League","country":"England","type":"League"},"45":{"name":"FA Cup","country":"England","type":"Cup"}},"teams":{"42":"Arsenal","50":"Manchester City","51":"Crystal Palace"}}""";
    const string Rankings = """{"fields":["team","league","current","st","lt","played","form","in_league","attack","defence","home","away"],"rankings":[[50,39,1109.6,1107.7,1091.8,368,null,1,1128.3,1090.9,1105.1,1114.1],[42,39,1093.9,1094.1,1095.7,333,15.1,1,1071.9,1115.9,1089.8,1097.9]]}""";
    const string League = """
        {"id":39,"season":2026,"start":"2026-08-21",
         "table_fields":["group","rank","team","played","win","draw","lose","gf","ga","gd","points","form","description"],
         "table":[["PL",1,50,5,5,0,0,13,5,8,15,"WWWWW","Champions League"],["PL",2,42,5,4,0,1,9,5,4,12,"LWWWW","Promotion - Champions League (League phase)"],["PL",3,51,5,3,1,1,14,3,11,10,"WWDLW","Relegation - Championship"]],
         "fixture_fields":["id","kickoff","round","home","away","status","hg","ag","pen_h","pen_a","home_xg","away_xg","p_home","p_draw","p_away"],
         "fixtures":[[2,"2026-10-10T11:30:00+00:00","Regular Season - 6",42,50,"NS",null,null,null,null,1.6,1.4,0.4,0.26,0.34]],
         "teams":{},"cut":true,"projected_fields":["group","place","team","left","points"],"projected":[["PL",1,42,33,83],["PL",2,50,33,81],["PL",3,51,33,60]]}
        """;

    // what the database sends a subscriber: no cut, so the season is played out here
    static readonly string Whole = League[..League.IndexOf(",\"cut\"", StringComparison.Ordinal)] + "}";
    static HttpResponseMessage AnswerWhole(HttpRequestMessage r) => r.RequestUri!.AbsolutePath.EndsWith("site_league") ? StubHandler.Json(Whole) : Answer(r);

    static HttpResponseMessage Answer(HttpRequestMessage r)
    {
        if (r.RequestUri!.AbsolutePath.EndsWith("site_league"))
            return StubHandler.Json(r.Content!.ReadAsStringAsync().Result.Contains("39") ? League : "null");
        var q = r.RequestUri.Query;
        return StubHandler.Json(q.Contains("p_key=site&") ? Site : q.Contains("p_key=rankings") ? Rankings : "null");
    }

    static async Task<HttpResponseMessage> Get(string path, bool whole = false)
    {
        var site = new SiteFactory("production", whole ? AnswerWhole : Answer);
        return await site.CreateClient(new() { BaseAddress = new Uri("https://thecornerfc.com"), AllowAutoRedirect = false }).GetAsync(path);
    }

    [Fact]
    public async Task A_competitions_own_address_opens_its_standings()
    {
        var r = await Get("/league/39");
        Assert.Equal(HttpStatusCode.TemporaryRedirect, r.StatusCode);
        Assert.Equal("/league/39/table", r.Headers.Location!.ToString());
    }

    [Fact]
    public async Task The_table_has_its_top_three_the_places_in_plain_words_and_the_tabs()
    {
        var html = WebUtility.HtmlDecode(await (await Get("/league/39/table")).Content.ReadAsStringAsync());
        Assert.Contains("<title>Premier League table · The Corner FC</title>", html);
        Assert.Contains("<tr class=\"zone-0\"><td class=\"n\">1</td>", html);
        Assert.Contains("<tr class=\"zone-down\"><td class=\"n\">3</td>", html);
        Assert.Contains("<a href=\"/league/39/table\" aria-current=\"page\">Table</a>", html);
        Assert.Contains(">By May</a>", html);
        Assert.Contains("<i class=\"L\">L</i>", html);
        Assert.Contains("<span><i class=\"zone-0\"></i>Champions League</span><span><i class=\"zone-down\"></i>Going down</span>", html);
        Assert.Contains("<a class=\"lg-s1\" href=\"/club/50\">", html);
        Assert.Contains("<b>Man City</b><span><b class=\"mz-big\">15</b>points</span>", html);
        Assert.Contains(", 5 of 6 played", html);
    }

    [Fact]
    public async Task A_sorted_column_is_open_on_a_phone()
    {
        var html = await (await Get("/league/39/table?sort=ga")).Content.ReadAsStringAsync();
        Assert.Contains("value=\"2\" id=\"lg-p2\" checked=\"checked\"", html);
    }

    [Fact]
    public async Task A_visitor_without_a_subscription_gets_the_places_and_points_we_expect_only()
    {
        var html = WebUtility.HtmlDecode(await (await Get("/league/39/projected")).Content.ReadAsStringAsync());
        Assert.Contains("<h2>Champions League</h2>", html);
        Assert.Contains("<b class=\"mz-big\">83</b>", html);
        Assert.Contains("title=\"Up 1 from today\">▲1</span>", html);
        Assert.Contains("How likely is it?", html);
        Assert.DoesNotContain("<table", html);
    }

    [Fact]
    public async Task A_subscriber_gets_every_clubs_chances()
    {
        var html = WebUtility.HtmlDecode(await (await Get("/league/39/projected", whole: true)).Content.ReadAsStringAsync());
        Assert.Contains("title=\"Chance of finishing first\">1st</th>", html);
        Assert.Contains("How we work it out", html);
        Assert.DoesNotContain("🔒", html);
    }

    [Fact]
    public async Task The_matches_tab_gives_the_models_chances_for_matches_to_come()
    {
        var html = await (await Get("/league/39/matches")).Content.ReadAsStringAsync();
        Assert.Contains("aria-label=\"Arsenal 40%, draw 26%, Man City 34%\"", html);
        // (played long before today, so past the days the site keeps a match's own page: its clubs open instead)
        Assert.DoesNotContain("href=\"/match/2\"", html);
        Assert.Contains("<a href=\"/club/42\">", html);
        Assert.Contains("<h2>Sat 10 Oct</h2>", html);
    }

    [Fact]
    public async Task The_strength_tab_ranks_the_clubs_and_keeps_every_column_to_sort_by()
    {
        var html = WebUtility.HtmlDecode(await (await Get("/league/39/clubs?sort=attack")).Content.ReadAsStringAsync());
        Assert.Contains("<h2>Strongest now</h2>", html);
        Assert.Contains("<b class=\"mz-big\">88.8</b>", html);
        Assert.Contains("id=\"more\" open=\"open\"", html);
        Assert.Contains("?sort=defence#more", html);
    }

    [Fact]
    public async Task A_competition_nobody_knows_has_no_page() =>
        Assert.Equal(HttpStatusCode.NotFound, (await Get("/league/99999/table")).StatusCode);
}
