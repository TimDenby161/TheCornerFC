using System.Text.RegularExpressions;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Tests;

// A club's pages served whole, against a stand-in database
public class ClubPagesTests
{
    const string Site = """
        {"generated_at":"2026-12-29T01:40:00+00:00","competitions":{"39":{"name":"Premier League","country":"England","type":"League"}},
         "teams":{"42":"Arsenal","49":"Chelsea","50":"Manchester City","36":"Fulham","51":"Brighton"},
         "match_fields":["id","kickoff","league","round","home","away","status","hg","ag","p_home","p_draw","p_away","home_xg","away_xg","likely"],
         "player_fields":["id","name","position","rank","team","league","nationality","age","seasons","estimated","lg_rank","lg_n","position_ranks","season"],
         "player_season_fields":["minutes","goals","assists"],"player_seasons":[2026,2025,2024],"player_future_seasons":[2027]}
        """;
    const string Rankings = """
        {"fields":["team","league","current","st","lt","played","form","in_league","attack","defence","home","away"],
         "rankings":[[50,39,1120,1120,1120,333,5,1,1100,1140,1,1],[42,39,1100,1100,1100,333,15.1,1,1072,1128,1,1]]}
        """;
    static readonly string[] Roles = ["GK", "RB", "CB", "CB", "LB", "DM", "CM", "AM", "RW", "LW", "ST"];
    static readonly string[] Names = ["Raya", "White", "Saliba", "Gabriel", "Calafiori", "Rice", "Merino", "Ødegaard", "Saka", "Tzolis", "Havertz"];
    // Tzolis started six of ten on the left wing, Eze the other four
    static string Players(bool locked) => "{\"total\":12,\"paywall\":" + (locked ? "true" : "false") + ",\"rows\":["
        + string.Join(",", Names.Select((n, i) => (i + 1, n, Roles[i])).Append((12, "Eze", "LW")).Select(p => $"[{p.Item1},\"{p.Item2}\",\"{p.Item3}\",{(locked && p.Item1 > 3 ? "null" : "80")},42,39,\"England\",25,{(locked && p.Item1 > 3 ? "null" : "[80,80,80]")},[],1,10,{{}},[500,3,2]]")) + "]}";
    static string Club()
    {
        string Xi(int wing) => "[" + string.Join(",", Roles.Select((r, i) => $"{(r == "LW" ? wing : i + 1)},\"{r}\"")) + "]";
        string Starts(int id, string role, int n) => $"\"{id}\":{{\"{role}\":{n}}}";
        var matches = new[]
        {
            """["2025-08-16",1080,49,1,2,0,39,"4-3-3",1070,1090,null,1.5,0.9,1]""", """["2026-08-16",1090,49,1,3,1,39,"4-3-3",1070,1090,null,1.9,0.8,1]""",
            """["2026-09-12",1095,36,0,1,1,39,"4-2-3-1",1070,1090,null,1.4,1.1,0]""", """["2026-09-19",1100,50,0,0,2,39,"4-2-3-1",1070,1090,null,1.0,2.1,1]""",
        };
        return "{\"id\":42,\"start\":1070,\"fields\":[\"date\",\"rank\",\"opponent\",\"home\",\"gf\",\"ga\",\"league\",\"formation\",\"attack\",\"defence\",\"xi_lines\",\"xgf\",\"xga\",\"xg_est\"],\"matches\":["
            + string.Join(",", matches) + "],\"coach\":{\"id\":1,\"name\":\"Mikel Arteta\",\"since\":\"2026-07-01\"},\"colors\":[\"ef0107\",\"ffffff\"],\"starts\":{\"games\":10,\"players\":{"
            + string.Join(",", Roles.Select((r, i) => Starts(i + 1, r, r == "LW" ? 6 : 10)).Append(Starts(12, "LW", 4))) + "},\"xi\":[" + string.Join(",", Enumerable.Range(0, 10).Select(k => Xi(k % 5 < 3 ? 10 : 12)))
            + "],\"xi_league\":[39,39,39,39,39,39,39,39,39,39]}}";
    }
    const string League = """
        {"id":39,"season":2026,"table_fields":["group","rank","team","played","win","draw","lose","gf","ga","gd","points","form","description"],
         "table":[["PL",1,42,18,11,5,2,30,12,18,38,"DWWLD","Champions League"],["PL",2,50,18,10,4,4,30,15,15,34,"W",null],["PL",3,51,18,9,6,3,30,15,15,33,"W",null],["PL",4,36,18,5,2,11,10,30,-20,17,"L","Relegation"]],
         "fixture_fields":["id"],"fixtures":[],"cut":true,"projected_fields":["group","place","team","left","points"],
         "projected":[["PL",1,42,20,79],["PL",2,50,20,76],["PL",3,51,20,73],["PL",4,36,20,40]]}
        """;
    // Fulham away tomorrow with our chance; City at home, held back from anyone who isn't a subscriber
    static string Matches(bool locked) => """{"matches":[[2001,"2030-12-30T19:30:00+00:00",39,"R",36,42,"NS",null,null,0.17,0.21,0.62,1.0,2.0,"1-2"],[2002,"2031-01-30T15:00:00+00:00",39,"R",42,50,"NS",null,null,""" + (locked ? "null,null,null,null,null,null" : "0.4,0.3,0.3,1.2,1.1,\"1-1\"") + "]],\"paywall\":" + (locked ? "true}" : "false}");
    const string Record = """
        {"available":true,"fields":["fixture","kickoff","league","team","opponent","home","correct","lines"],"rows":[[1990,"2026-09-19T14:00:00+00:00",39,42,50,0,7,[]],[1980,"2026-09-12T14:00:00+00:00",39,42,36,0,9,[]]]}
        """;
    const string Injured = """{"teams":{"42":{"kickoff":"2030-12-30T19:30:00+00:00","upcoming":true,"players":[[77,"J. Timber","Questionable",null,2],[78,"K. Kepa","Missing Fixture","Red Card",1]]}}}""";

    static async Task<string> Get(string path, bool locked)
    {
        using var site = new SiteFactory("production", r =>
        {
            var (p, q) = (r.RequestUri!.AbsolutePath, r.RequestUri.Query);
            return StubHandler.Json(p.EndsWith("site_players") ? Players(locked) : p.EndsWith("site_matches") ? Matches(locked) : p.EndsWith("site_league") ? League
                : q.Contains("p_key=site&") ? Site : q.Contains("p_key=rankings") ? Rankings : q.Contains("p_key=clubs") ? Club() : q.Contains("p_key=lineups") ? Record : q.Contains("p_key=injuries") ? Injured : "null");
        });
        var html = await site.CreateClient(new() { BaseAddress = new Uri("https://thecornerfc.com") }).GetStringAsync(path);
        return html[html.IndexOf("<main", StringComparison.Ordinal)..html.IndexOf("</main>", StringComparison.Ordinal)];
    }
    static string Words(string html) => Regex.Replace(Regex.Replace(html, "<[^>]+>", " "), @"\s+", " ");

    [Fact]
    public async Task A_visitor_sees_who_can_play_where_but_is_never_sent_a_chance_of_starting()
    {
        var body = await Get("/club/42", locked: true);
        var from = body.IndexOf("Who plays where", StringComparison.Ordinal);
        var squad = body[from..body.IndexOf("Star players", StringComparison.Ordinal)];
        Assert.Equal(11, squad.Split("class=\"mz-man\"").Length - 1);
        Assert.DoesNotContain("%", squad);
        Assert.DoesNotContain("minutes", squad);
        Assert.DoesNotContain("sw-", squad);
        // the names of a place in A to Z order, which says nothing of who is likelier
        Assert.True(squad.IndexOf(">Eze</a>", StringComparison.Ordinal) is var eze and > 0 && eze < squad.IndexOf(">Tzolis</a>", StringComparison.Ordinal));
        Assert.Contains("Who starts next?", squad);
    }

    [Fact]
    public async Task A_subscriber_sees_each_ones_chance_the_likeliest_first()
    {
        var body = await Get("/club/42", locked: false);
        var place = body[body.IndexOf("data-men=\"LW\"", StringComparison.Ordinal)..];
        place = place[..place.IndexOf("</div>", StringComparison.Ordinal)];
        var men = Regex.Matches(place, @"<a class=""cb-l"" href=""/player/(\d+)"">.*?<b>(\d+)%</b>", RegexOptions.Singleline);
        Assert.Equal(["10", "12"], men.Select(m => m.Groups[1].Value));
        Assert.Equal(100, men.Sum(m => int.Parse(m.Groups[2].Value)));
        Assert.DoesNotContain("🔒", body);
        Assert.DoesNotContain("Who starts next?", body);
    }

    [Fact]
    public async Task The_overview_says_where_they_stand_what_is_next_and_the_race_they_are_in()
    {
        var body = await Get("/club/42", locked: true);
        var words = Words(body);
        Assert.Contains("1st 38 points 2nd best in the world 1st by May, we think", words);
        Assert.Contains("62% Arsenal to win", words);
        Assert.Contains("Title race", words);
        Assert.Contains("href=\"/club/50\"", body);
        Assert.Contains("href=\"/match/2001\"", body);
        Assert.Contains("aria-label=\"For subscribers\"", body);           // City at home
        Assert.Contains("Doubtful", words);
        Assert.Contains("Suspended", words);
        Assert.DoesNotContain(" style=", body);                            // (the page policy allows none)
    }

    [Fact]
    public async Task Matches_go_by_month_and_results_give_only_our_own_estimate_of_the_shots()
    {
        var next = Words(await Get("/club/42/matches", locked: true));
        Assert.Contains("December Mon 30 19:30 Fulham Away · Premier League 62% to win", next);
        Assert.Contains("See every chance", next);
        var results = Words(await Get("/club/42/matches?view=results", locked: true));
        Assert.Contains("Shots 1.0–2.1", results);
        Assert.DoesNotContain("1.4–1.1", results);                         // the feed's own figure, not ours to give
    }

    [Fact]
    public async Task The_line_up_is_shirts_with_no_names_until_you_subscribe()
    {
        var shut = await Get("/club/42/xi", locked: true);
        foreach (var n in Names) Assert.DoesNotContain(n, shut);
        Assert.Equal(11, shut.Split("class=\"mz-man\"").Length - 1);
        Assert.Contains("7 of Arsenal’s 11 right", Words(shut).Replace("&#x2019;", "’"));
        Assert.Contains("href=\"/match/1990\"", shut);
        var open = await Get("/club/42/xi", locked: false);
        foreach (var n in Names.Where(n => n != "Ødegaard")) Assert.Contains($"<b>{n}</b>", open);
        Assert.Contains("Whole team", open);
    }

    [Fact]
    public async Task Shapes_and_history_show_every_season_and_formation()
    {
        var shapes = await Get("/club/42/formations", locked: true);
        Assert.Equal(2, Regex.Matches(shapes, "<button type=\"button\" class=\"cb-s\"").Count);
        Assert.Contains("Arteta’s shapes since 2026", Words(shapes).Replace("&#x2019;", "’"));
        Assert.Contains("2 matches, won 0%", Words(shapes));
        var history = await Get("/club/42/history", locked: true);
        Assert.Equal(2, Regex.Matches(history, "class=\"cb-line\"").Count);
        Assert.Contains("Strength at the end of each season: 25/26 86.4, Now 88.0", history);
    }

    [Theory]
    [InlineData("ffffff", "111111", "111111")]    // white shirts: the trim
    [InlineData("0057b8", "ffffff", "0057b8")]
    [InlineData("6cabdd", "111111", "2b6a9c")]
    public void The_header_is_a_colour_white_words_read_on(string fill, string trim, string expected)
    {
        Assert.Equal(expected, ClubView.Fill(new(fill, trim)));
        foreach (var c in new[] { "ffffff", "fdb913", "6cabdd", "ef0107", "56605a", "a0ffa0" })
            Assert.True(TheCornerFC.Web.Data.KitsDoc.Contrast(ClubView.Fill(new(c, "ffffff")), "ffffff") >= 4.5, c);
    }

    [Theory]
    [InlineData("Arsenal", "n7")]
    [InlineData("Liverpool", "n9")]
    [InlineData("Bournemouth", "n11 long")]
    [InlineData("Alexander-Arnold", "n9 long")]
    [InlineData("Borussia Mönchengladbach", "n15 longest")]
    public void A_name_is_sized_by_its_longest_word_so_it_never_breaks_on_a_phone(string name, string expected) =>
        Assert.Equal(expected, ClubView.NameSize(name));
}
