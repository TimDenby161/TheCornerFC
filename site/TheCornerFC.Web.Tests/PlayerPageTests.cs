using System.Net;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Tests;

// A player's page served whole, against a stand-in database
public class PlayerPageTests
{
    const string Site = """
        {"generated_at":"2026-10-18T01:40:00+00:00","competitions":{"39":{"name":"Premier League","country":"England","type":"League"}},
         "teams":{"50":"Manchester City"},"match_fields":["id","kickoff","league","home","away","status"],
         "player_fields":["id","name","position","rank","team","league","nationality","age","seasons","estimated","lg_rank","lg_n","position_ranks","season"],
         "player_season_fields":["minutes","goals","assists"],"player_seasons":[2026,2025,2024],"player_future_seasons":[2027]}
        """;
    const string Row = """{"total":1,"rows":[[129033,"J. Gvardiol","D",92.6,50,39,"Croatia",24,[92.6,91.1,96.0],[],3,600,{"FB":92.6,"CB":90.1},[459,1,3]]]}""";
    const string Doc = """
        {"id":129033,"born":"2002-01-23","full_name":"Joško Gvardiol","season_fields":["season","team","league","apps","starts","minutes","goals","assists","yellow","red"],
         "seasons":[[2026,50,39,6,5,459,1,3,0,0],[2025,50,39,30,28,1374,2,2,3,0]],
         "match_fields":["fixture","date","league","team","opponent","home","gf","ga","started","minutes","role","rank","goals","assists","yellow","red"],
         "matches":[[1,"2026-10-04","39",50,42,1,2,1,1,90,"LB",92.1,1,0,0,0]],
         "spell_fields":["team","minutes","club_rank","goals","assists"],"spells":{"2026":[[50,459,1128,1,3]],"now":[[50,1493,1136,3,4]]},
         "positions":{"12m":[["LB",900],["CB",300]],"2026":[["LB",459]]},"injury":null,"teams":{}}
        """;

    static HttpResponseMessage Answer(HttpRequestMessage r)
    {
        var path = r.RequestUri!.AbsolutePath;
        var body = r.Content?.ReadAsStringAsync().Result ?? "";
        if (path.EndsWith("site_players")) return StubHandler.Json(body.Contains("129033") ? Row : """{"total":0,"rows":[]}""");
        if (path.EndsWith("site_player_page")) return StubHandler.Json(Doc);
        if (path.EndsWith("site_matches")) return StubHandler.Json("""{"matches":[]}""");
        if (r.RequestUri.Query.Contains("p_key=kits")) return StubHandler.Json("""{"kits":{"50":["6cabdd","ffffff"]}}""");
        return StubHandler.Json(r.RequestUri.Query.Contains("p_key=site&") ? Site : "null");
    }

    static async Task<(HttpStatusCode, string)> Get(string path)
    {
        using var site = new SiteFactory("production", Answer);
        var r = await site.CreateClient(new() { BaseAddress = new Uri("https://thecornerfc.com") }).GetAsync(path);
        return (r.StatusCode, await r.Content.ReadAsStringAsync());
    }

    [Fact]
    public void Evidence_reports_staleness_role_changes_and_minutes_separately()
    {
        var today = new DateOnly(2026, 12, 17);
        Assert.Equal("Unknown", PlayerProfile.Evidence(1600, 900, null, today).Level);
        Assert.Equal("Dated", PlayerProfile.Evidence(1600, 900, today.AddDays(-46), today).Level);
        Assert.Equal("Limited", PlayerProfile.Evidence(1600, 799, today, today).Level);
        Assert.Equal("Limited", PlayerProfile.Evidence(899, 899, today, today).Level);
        Assert.Equal("Moderate", PlayerProfile.Evidence(900, 800, today, today).Level);
        Assert.Equal("Stronger", PlayerProfile.Evidence(1350, 675, today.AddDays(-45), today).Level);
    }

    [Fact]
    public async Task The_overview_gives_his_ability_league_place_season_and_positions()
    {
        var (status, html) = await Get("/player/129033");
        Assert.Equal(HttpStatusCode.OK, status);
        Assert.Contains("<title>Joško Gvardiol: rating, stats and position rank · The Corner FC</title>", html);
        Assert.Contains("<b class=\"mz-big\">93</b>Ability", html);
        Assert.Contains("<b class=\"mz-big\">3rd</b>of 600 in the Premier League", html);
        Assert.Contains("<b>Full-back</b><span class=\"mz-big\">93</span>", html);
        Assert.Contains("<b>Centre-back</b><span class=\"mz-big\">90</span>", html);
        Assert.Contains("0 clean sheets in 1", html);                                          // a defender is judged on them
        Assert.Contains("aria-label=\"Ability, season by season: 24/25 96, 25/26 91, Now 93\"", html);
        Assert.DoesNotContain("🔒", html);
    }

    [Fact]
    public async Task The_career_tab_has_his_total_the_line_and_a_row_a_season_with_the_shirt()
    {
        var (_, html) = await Get("/player/129033/career");
        Assert.Contains("Since 2025", html);
        Assert.Contains("<b class=\"mz-big\">36</b><div><b>league matches</b>", html);
        Assert.Contains("Ability, season by season: 24/25 96, 25/26 91, Now 93", html);
        Assert.Matches("26/27<small>age 24</small>[\\s\\S]*?1 goal, 3 assists<small>Man City, 6 matches</small>[\\s\\S]*?>93</b>", html);
        Assert.Contains("No league we cover", html);                                           // 24/25: an Ability and no matches
        Assert.Contains("rated as a full-back", html);
    }

    [Fact]
    public async Task The_stats_tab_opens_on_the_latest_season_and_a_tap_picks_another()
    {
        var (_, html) = await Get("/player/129033/stats");
        Assert.Contains("2026/27", html);
        Assert.Contains("<b class=\"mz-big\">6</b><div><b>league matches</b>", html);
        Assert.Contains("Each season in the league: 25/26 30, Now 6", html);
        var (_, last) = await Get("/player/129033/stats?s=2025");
        Assert.Contains("<b class=\"mz-big\">1,374</b>minutes", last);
        Assert.Contains("<b class=\"mz-big\">3</b>yellow cards", last);
    }

    [Fact]
    public async Task The_matches_tab_lists_them_by_month_his_goals_as_balls()
    {
        var (_, html) = await Get("/player/129033/matches");
        Assert.Contains("<h2>October</h2>", html);
        Assert.Contains("<span>Sun 4</span>", html);
        Assert.Contains("Home, 90 minutes", html);
        Assert.Contains("aria-label=\"1 goal\">⚽</span>", WebUtility.HtmlDecode(html));
        Assert.Contains("2–1</span>", html);
    }

    [Fact]
    public void What_he_is_judged_on_goes_by_where_he_plays()
    {
        Assert.Equal(PlayerView.Kind.Defence, PlayerView.KindOf("GK"));
        Assert.Equal(PlayerView.Kind.Both, PlayerView.KindOf("CM"));
        Assert.Equal(PlayerView.Kind.Goals, PlayerView.KindOf("RW"));
        Assert.Equal("Centre-back", PlayerView.Place("CB"));
        TheCornerFC.Web.Data.Appearance M(string date, int ga, int goals, int assists) => new(1, date, 39, 50, 42, 1, 2, ga, 1, 90, "ST", null, goals, assists, 0, 0);
        var l = PlayerView.Season([M("2026-10-04", 0, 2, 0), M("2026-09-01", 1, 0, 1), M("2026-05-01", 0, 1, 0)], 2026, 2);
        Assert.Equal(["2026-09-01", "2026-10-04"], l.Select(m => m.Date));                     // last season's isn't counted
        Assert.Equal("Scored in 1 of 2", PlayerView.Title(l, PlayerView.Kind.Goals));
        Assert.Equal("Goal or assist in 2 of 2", PlayerView.Title(l, PlayerView.Kind.Both));
        Assert.Equal("1 clean sheet in 2", PlayerView.Title(l, PlayerView.Kind.Defence));
        Assert.Equal("⚽⚽👟", PlayerView.Icons(2, 1));
        Assert.Equal("⚽×4", PlayerView.Icons(4, 0));
    }

    [Fact]
    public void A_season_at_two_clubs_lists_both_the_longer_first()
    {
        var y = PlayerView.Years([new(2026, 1, 39, 3, 3, 200, 1, 0, 0, 0), new(2026, 2, 140, 9, null, 800, 4, 2, 1, 0), new(2025, 1, 39, 30, 30, 2600, 10, 5, 1, 0)]);
        Assert.Equal([2026, 2025], y.Select(x => x.Y));
        Assert.Equal([2, 1], y[0].Clubs.Select(c => c.Team));
        Assert.Equal((5, "league goals"), PlayerView.Big(y[0].Sum, PlayerView.Kind.Goals));
        Assert.Equal((7, "goals and assists"), PlayerView.Big(y[0].Sum, PlayerView.Kind.Both));
    }

    // Everton (45) at home to Manchester City (50) next, and what the fantasy game has on him
    const string Fantasy = """
        {"ok":true,"updated_at":"1","doc":{"gameweeks":[{"id":9,"first_kickoff":"2030-10-26T16:30:00+00:00"}],"fields":["player","name","team","position","price"],
         "cell_fields":["gw","opponent","home","xp","p_start","goals"],"teams":{"50":["Manchester City","MCI"],"45":["Everton","EVE"]},"owned":{"129033":7.42},
         "players":[[129033,"J. Gvardiol","50","D",61],[2,"B. Other","45","F",55]],"cells":[[[0,"45",false,4.24,0.91,0.05]],[[0,"50",true,3,0.8,0.2]]]}}
        """;
    static async Task<string> Figures(int free)
    {
        using var site = new SiteFactory("production", r =>
        {
            var path = r.RequestUri!.AbsolutePath;
            if (path.EndsWith("fantasy_points_stamp")) return StubHandler.Json("""{"ok":true,"updated_at":"1"}""");
            if (path.EndsWith("fantasy_points_doc")) return StubHandler.Json(Fantasy);
            if (path.EndsWith("site_free_xi")) return StubHandler.Json($"{{\"fixture\":{free}}}");
            if (path.EndsWith("site_matches")) return StubHandler.Json("""{"paywall":true,"matches":[[77,"2030-10-26T16:30:00+00:00",39,45,50,"NS"]]}""");
            return Answer(r);
        });
        return await site.CreateClient(new() { BaseAddress = new Uri("https://thecornerfc.com") }).GetStringAsync("/player/129033/figures");
    }

    [Fact]
    public async Task His_fantasy_figures_are_for_anyone_and_his_chance_of_starting_only_in_the_free_match()
    {
        Assert.Equal("""{"ok":true,"start":91,"scorer":"2nd","price":"£6.1m","points":"4.2","owned":"7.4%"}""", System.Text.RegularExpressions.Regex.Unescape(await Figures(77)));
        var shut = await Figures(78);
        Assert.Contains("\"points\":\"4.2\"", shut);
        Assert.DoesNotContain("91", shut);
        Assert.DoesNotContain("2nd", shut);
        Assert.DoesNotContain("£6.1m", (await Get("/player/129033")).Item2);                       // never in the page itself
    }

    [Fact]
    public void Penalties_are_counted_over_his_seasons_and_this_one()
    {
        Assert.Empty(PlayerPage.Penalties(null, 2026));
        Assert.Equal(["Scored 5, 2 this season."], PlayerPage.Penalties(new([[2026, 2, 1], [2025, 3, 1]]), 2026));
        Assert.Equal(["Scored 3, none this season."], PlayerPage.Penalties(new([[2025, 3, 1]]), 2026));
        Assert.Empty(PlayerPage.Penalties(new([[2025, 0, 1]]), 2026));
        Assert.Equal(["Saved 2 of 9, 1 of 4 this season."], PlayerPage.Penalties(new(null, [[2026, 4, 1], [2025, 5, 1]]), 2026));
        Assert.Equal(["Saved 1 of 5, none faced this season."], PlayerPage.Penalties(new(null, [[2025, 5, 1]]), 2026));
    }

    [Fact]
    public async Task The_stats_tab_shows_penalties_only_where_there_are_some()
    {
        Assert.DoesNotContain("pl-penalties", (await Get("/player/129033/stats")).Item2);
        using var site = new SiteFactory("production", r => r.RequestUri!.AbsolutePath.EndsWith("site_player_page")
            ? StubHandler.Json(Doc.Replace("\"injury\":null", "\"injury\":null,\"penalties\":{\"taken\":[[2026,2,1]]}")) : Answer(r));
        var html = await site.CreateClient(new() { BaseAddress = new Uri("https://thecornerfc.com") }).GetStringAsync("/player/129033/stats");
        Assert.Contains("Scored 2, 2 this season.", html);
    }

    // the same stand-in with each position's skill mix in the site document and his skill scores in his row
    const string SkillSite = """
        {"generated_at":"2026-10-18T01:40:00+00:00","competitions":{"39":{"name":"Premier League","country":"England","type":"League"}},
         "teams":{"50":"Manchester City"},"match_fields":["id","kickoff","league","home","away","status"],
         "player_fields":["id","name","position","rank","team","league","nationality","age","seasons","estimated","lg_rank","lg_n","position_ranks","season","skills"],
         "player_season_fields":["minutes","goals","assists"],"player_seasons":[2026,2025,2024],"player_future_seasons":[2027],
         "skill_mix":{"CB":{"passing":0.2963,"ball_winning":0.2346,"duels":0.2346,"solidity":0.2345},"AM":{"creating":0.37,"finishing":0.357}}}
        """;
    const string SkillRow = """{"total":1,"rows":[[129033,"J. Gvardiol","D",92.6,50,39,"Croatia",24,[92.6,91.1,96.0],[],3,600,{"FB":92.6,"CB":90.1},[459,1,3],{"finishing":40.2,"creating":71.0,"passing":88.6,"dribbling":55.0,"ball_winning":63.4,"duels":77.9,"solidity":81.2}]]}""";
    const string LockedRow = """{"total":1,"rows":[[129033,"J. Gvardiol","D",null,50,39,"Croatia",24,null,null,null,null,null,[459,1,3],null]]}""";

    static async Task<string> Skills(string row)
    {
        using var site = new SiteFactory("production", r =>
        {
            var path = r.RequestUri!.AbsolutePath;
            if (path.EndsWith("site_players")) return StubHandler.Json(row);
            if (path.EndsWith("site_player_page")) return StubHandler.Json(Doc);
            if (path.EndsWith("site_matches")) return StubHandler.Json("""{"matches":[]}""");
            return StubHandler.Json(r.RequestUri.Query.Contains("p_key=site&") ? SkillSite : "null");
        });
        return await site.CreateClient(new() { BaseAddress = new Uri("https://thecornerfc.com") }).GetStringAsync("/player/129033");
    }

    [Fact]
    public async Task Same_role_percentiles_show_the_sample_and_keep_zero_distinct_from_missing()
    {
        var row = SkillRow.Replace("\"finishing\":40.2", """
            "recent_apps":20,"recent_mins":1500,"recent_last":20261210,"pct_goals":0,"n_goals":212,"rate_goals":0,"pct_duels_pct":81,"n_duels_pct":193,"age_pct_duels_pct":88,"age_n_duels_pct":38,"pct_tackles":72,"n_tackles":193,"role_mins":1150
            """);
        var html = await Skills(row);
        Assert.Contains("Recent matches, against every centre-back", html);
        Assert.Contains("1,500 minutes", html);
        Assert.Contains("10 Dec 2026", html);
        Assert.Contains("Duel win %", html);
        Assert.Contains("sw-81", html);
        Assert.Contains("193 peers", html);
        Assert.Contains("38 peers", html);
        Assert.Contains("Ages 22–26", html);
        Assert.Contains("Playing style", html);
        Assert.Contains("1,150 minutes from starts", html);
        Assert.Contains("sw-0\"", html);
        Assert.DoesNotContain("Successful dribbles", html);
        var thin = await Skills(row.Replace("1500", "400"));
        Assert.Contains("Too few minutes", thin);
        Assert.DoesNotContain("profile-table", thin);
        Assert.DoesNotContain("profile-table", await Skills(LockedRow));
        Assert.DoesNotContain("profile-table", await Skills(SkillRow));
        Assert.Null(Players.SkillScore(new() { ["passing"] = 30 }, "finishing"));
        Assert.Equal(0, Players.SkillScore(new() { ["finishing"] = 0 }, "finishing"));
    }

    [Fact]
    public async Task The_overview_says_what_he_is_like_and_where_he_plays_but_not_behind_the_paywall()
    {
        var row = SkillRow.Replace("\"finishing\":40.2", "\"q_duels\":81,\"q_security\":12,\"q_forward\":70,\"q_peers\":61,\"q_league\":39,\"q_wide\":0,\"d_reading\":-32");
        var html = await Skills(row);
        Assert.Contains("Better than most centre-backs in the Premier League at winning duels. He gives the ball away a lot.", html);
        Assert.Contains("<b>Strength</b><small>13th of 62</small>", html);
        Assert.Contains("sw-81", html);
        Assert.Contains("Down in his last 8 league games", html);
        Assert.Contains("Started in the last 12 months at left-back (75%), centre-back (25%), by minutes.", html);
        Assert.DoesNotContain("pl-qualities", await Skills(LockedRow));
        Assert.DoesNotContain("pl-qualities", await Skills(SkillRow));
    }

    [Fact]
    public async Task The_overview_shows_his_skills_and_how_much_each_counts_in_his_position()
    {
        var html = await Skills(SkillRow);
        Assert.Contains("Skills, as a centre-back", html);
        // the heaviest in a centre-back's mix first, with his score and its share; the rest weigh nothing
        Assert.Matches("<td title=\"How much he is on the ball: passes per 90, and pass accuracy\">Involvement</td>\\s*<td><span class=\"mc-progress\"><span class=\"mc-bar\"><span class=\"mc-fill sw-89\"></span></span><b>89</b></span></td>\\s*<td>–</td>\\s*<td>30%</td>", html);
        Assert.Matches("Ball-winning</td>\\s*<td>.*?<b>63</b></span></td>\\s*<td>–</td>\\s*<td>23%</td>", html);
        Assert.Matches("Finishing</td>\\s*<td>.*?<b>40</b></span></td>\\s*<td>–</td>\\s*<td>–</td>", html);
        Assert.True(html.IndexOf(">Involvement<", StringComparison.Ordinal) < html.IndexOf(">Finishing<", StringComparison.Ordinal));
        Assert.Contains("each skill counting by its share in a centre-back's mix", html);
        Assert.DoesNotContain("Skill scores are for subscribers", html);
    }

    [Fact]
    public async Task The_skills_no_rank_uses_follow_with_his_place_in_the_world()
    {
        var html = await Skills(SkillRow.Replace("\"solidity\":81.2", "\"solidity\":81.2,\"tackling\":97.4,\"wp_tackling\":1204,\"wp_passing\":3"));
        Assert.Matches("Tackling</td>\\s*<td>.*?<b>97</b></span></td>\\s*<td><a href=\"/players\\?sort=k_tackling\">1,204</a></td>\\s*<td>–</td>", html);
        Assert.Contains("<a href=\"/players?sort=k_passing\">3</a>", html);
        Assert.True(html.IndexOf(">Finishing<", StringComparison.Ordinal) < html.IndexOf(">Tackling<", StringComparison.Ordinal));
        Assert.DoesNotContain(">Goal threat<", html);                                         // not scored at his position
    }

    [Fact]
    public async Task Outside_the_free_slice_a_visitor_sees_what_is_locked_and_no_figure()
    {
        var html = await Skills(LockedRow);
        Assert.Contains("How good is Gvardiol?", html);
        Assert.Contains("What is he best at?", html);
        Assert.DoesNotContain("pl-skills", html);
        Assert.DoesNotContain("mz-pitch", html);
        Assert.DoesNotContain("sw-", html);
        Assert.DoesNotContain("season by season", html);
    }

    [Fact]
    public async Task In_the_free_slice_his_ability_shows_but_his_qualities_are_for_subscribers()
    {
        // the database blanks a free-slice player's skill scores for a visitor who isn't entitled
        const string free = """{"total":1,"paywall":true,"rows":[[129033,"J. Gvardiol","D",92.6,50,39,"Croatia",24,[92.6,91.1,96.0],[],3,600,{"FB":92.6,"CB":90.1},[459,1,3],null]]}""";
        var html = await Skills(free);
        Assert.Contains("<b class=\"mz-big\">93</b>Ability", html);
        Assert.Contains("What is he best at?", html);
        Assert.DoesNotContain("pl-skills", html);
    }

    [Fact]
    public async Task A_keeper_shows_his_own_three_skills()
    {
        const string keeper = """{"total":1,"rows":[[129033,"J. Gvardiol","G",92.6,50,39,"Croatia",24,[92.6,91.1,96.0],[],3,600,{"GK":92.6},[459,0,0],{"shot_stopping":88.2,"goals_prevented":61.0,"distribution":40.4}]]}""";
        var html = await Skills(keeper);
        Assert.Contains("Skills, as a goalkeeper", html);
        Assert.Matches("Shot-stopping</td>\\s*<td>.*?<b>88</b></span></td>\\s*<td>–</td>\\s*<td>50%</td>", html);
        Assert.Matches("Goals prevented</td>\\s*<td>.*?<b>61</b></span></td>\\s*<td>–</td>\\s*<td>–</td>", html);
        Assert.Matches("Distribution</td>\\s*<td>.*?<b>40</b></span></td>\\s*<td>–</td>\\s*<td>25%</td>", html);
        Assert.DoesNotContain(">Finishing<", html);
        Assert.Contains("the defence in front of him counts too", html);
    }

    [Fact]
    public async Task Without_the_mix_in_the_site_document_there_is_no_skills_part()
    {
        var (_, html) = await Get("/player/129033");
        Assert.DoesNotContain("id=\"pl-skills\"", html);
    }

    [Fact]
    public async Task A_player_not_in_the_ranks_has_no_page() =>
        Assert.Equal(HttpStatusCode.NotFound, (await Get("/player/1")).Item1);
}
