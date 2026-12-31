using System.Net;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Tests;

// The list pages served whole, against a stand-in database
public class ListPageTests
{
    const string Site = """
        {"generated_at":"2026-10-18T01:40:00+00:00","competitions":{
          "39":{"name":"Premier League","country":"England","type":"League"},
          "45":{"name":"FA Cup","country":"England","type":"Cup"},
          "78":{"name":"Bundesliga","country":"Germany","type":"League"}},
         "teams":{"42":"Arsenal","33":"Manchester United","157":"Bayern München"}}
        """;
    const string Rankings = """
        {"fields":["team","league","current","st","lt","played","form","in_league","attack","defence","home","away"],
         "rankings":[[157,78,1118.4,1117.5,1118.2,287,33.1,1,1189.4,1047.4,1124,1112.7],
                     [42,39,1093.9,1094.1,1095.7,333,15.1,1,1071.9,1115.9,1089.8,1097.9],
                     [33,39,1050.2,1050,1049.6,300,-12.4,1,1050,1050,1050,1050]]}
        """;
    const string Nations = """
        {"latest_match":"2026-10-14","matches":49000,"from_api":12,"aliases":{},"nations":[
          {"name":"Spain","flag":"es","confed":"UEFA","current":1400.4,"year_ago":1380,"played":700,"w":8,"d":2,"l":1,"last":{"date":"2026-10-14","opp":"Italy","gf":2,"ga":1,"comp":"Friendly"},"baseline":1360.2,"attack":1450.4,"defence":1350.4},
          {"name":"Brazil","flag":"br","confed":"CONMEBOL","current":1350,"year_ago":null,"played":900,"w":6,"d":3,"l":2,"last":{"date":"2026-10-10","opp":"Chile","gf":1,"ga":1,"comp":"WCQ"}}]}
        """;

    const string ManagersJson = """
        {"generated_at":"2026-10-18T01:40:00+00:00","min_matches":20,
         "fields":["coach","name","team","league","since","from","matches","w","d","l","start","now","change","league_change","adjusted","rating","level","rated_matches","spells","status","last"],
         "managers":[[1,"M. Arteta",42,39,"2019-12-20","2021-04-23",272,165,48,59,1100.2,1150.6,50.4,10.2,40.2,1140.4,1120,234,
                       [[42,"Arsenal","2019-12-20",null,272,1120,40.2,1140.4]]],
                     [2,"V. Kompany",157,78,"2024-07-01",null,90,60,15,15,1100,1130,30,-5,35,1050,1020,150,
                       [[157,"Bayern München","2024-07-01",null,90,1150,35,1167.5],[44,"Burnley","2022-07-01","2024-05-30",80,870,20,880],
                        [569,"Anderlecht","2020-08-01","2022-06-30",null,null,null,null]]],
                     [3,"R. Amorim",33,39,"2024-11-11",null,40,15,10,15,1060,1040,-20,0,-20,1080,1070,140,
                       [[33,"Manchester United","2024-11-11",null,40,1040,-20,1030]]],
                     [4,"N. Newman",48,39,"2026-12-01",null,4,2,1,1,1050,1025,-25,-35,10,1000,1000,30,[]],
                     [5,"J. Klopp",25,null,"2026-07-01",null,3,2,1,0,null,null,null,null,null,1172.5,1150,175,
                       [[25,"Germany","2026-07-01",null,3,null,null,null],[40,"Liverpool","2015-10-08","2024-05-19",175,1150,45,1172.5]],"national",null],
                     [6,"P. Guardiola",50,null,null,null,0,0,0,0,null,null,null,null,null,1090,1150,250,
                       [[50,"Manchester City","2016-07-01","2025-05-25",250,1150,-20,1140]],"free","2025-05-25"]]}
        """;

    static HttpResponseMessage Answer(HttpRequestMessage r)
    {
        var q = r.RequestUri!.Query;
        if (r.RequestUri.AbsolutePath.EndsWith("site_player_facets")) return StubHandler.Json("""{"nats":["Spain"]}""");
        return StubHandler.Json(q.Contains("p_key=site&") ? Site : q.Contains("p_key=rankings") ? Rankings : q.Contains("p_key=nations") ? Nations : q.Contains("p_key=managers") ? ManagersJson : q.Contains("p_key=kits") ? """{"kits":{"157":["dc052d","ffffff"],"42":["ef0107","ffffff"]}}""" : "null");
    }

    static async Task<(HttpStatusCode, string)> Get(string path)
    {
        using var site = new SiteFactory("production", Answer);
        var r = await site.CreateClient(new() { BaseAddress = new Uri("https://thecornerfc.com") }).GetAsync(path);
        return (r.StatusCode, await r.Content.ReadAsStringAsync());
    }

    [Theory]
    [InlineData(false)]
    [InlineData(true)]
    public async Task Shortlist_compares_same_role_profiles_only_for_subscribers(bool paywall)
    {
        using var site = new SiteFactory("production", r =>
        {
            var uri = r.RequestUri!;
            if (uri.AbsolutePath.EndsWith("site_player_facets"))
                return StubHandler.Json("""{"positions":{},"clubs":[],"nats":[],"minutes":1800,"age":[16,42],"ability":[10,95]}""");
            if (uri.AbsolutePath.EndsWith("site_players"))
                return StubHandler.Json("""
                    {"total":2,"counts":[],"paywall":PAYWALL,"rows":[
                      [1,"Smith","ST",[81],[84.5,3.5,540,6,10],{"recent_mins":950,"recent_apps":15,"pct_goals":92,"n_goals":300}],
                      [2,"Jones","ST",[74],null,{"recent_mins":1750,"recent_apps":20,"pct_goals":51,"n_goals":300}]]}
                    """.Replace("PAYWALL", paywall ? "true" : "false"));
            if (uri.Query.Contains("p_key=site&"))
                return StubHandler.Json(Site.Insert(Site.IndexOf('{') + 1, """
                    "player_fields":["id","name","position","seasons","form","skills"],"player_seasons":[2026],"form_period":["2026-07-12","2026-10-11"],
                    """));
            return Answer(r);
        });
        var html = await site.CreateClient(new() { BaseAddress = new Uri("https://thecornerfc.com") }).GetStringAsync("/players?list=1,2");
        Assert.Contains("12 Jul 2026 – 11 Oct 2026", html);
        Assert.Contains("Biggest lift", html);
        Assert.Contains("+3.5", System.Net.WebUtility.HtmlDecode(html));
        Assert.Contains("84.5", html);
        Assert.Equal(!paywall, html.Contains("Compare recent performance"));
        Assert.Equal(!paywall, html.Contains("sw-92"));
        Assert.Equal(!paywall, html.Contains("sw-51"));
    }

    [Fact]
    public void Heat_shades_a_list_from_its_lowest_to_its_highest()
    {
        var heat = Leagues.Heat([1100, 1000, null, 1050]);
        Assert.Equal((6, 3, 0, 0), (heat(1100), heat(1050), heat(1000), heat(null)));
        Assert.Equal(0, Leagues.Heat([1000, 1000])(1000));   // nothing between them: plain
        Assert.Equal(0, Leagues.Heat([])(1000));
    }

    [Fact]
    public async Task Clubs_lists_every_club_with_its_ratings_and_the_menu()
    {
        var (status, html) = await Get("/clubs");
        Assert.Equal(HttpStatusCode.OK, status);
        Assert.Contains("<title>Clubs · The Corner FC</title>", html);
        Assert.Contains("href=\"/club/157\" data-short=\"Bayern\">Bayern München</a>", html);
        Assert.Matches("class=\"club-logo shirt\" title=\"Bayern München\"[^>]*><svg class=\"kf\"", html);          // its shirt
        Assert.DoesNotContain("class=\"club-logo crest", html);                               // never a badge
        Assert.Contains("<span class=\"form-down\">-1.0</span>", html);
        Assert.Contains("<span class=\"flabel\">England</span>", html);
        Assert.DoesNotContain("id=\"tab-intro\"", html);                                     // no intro (owner, 2026-12-14)
        Assert.Contains("<p><a href=\"/methodology#terms\">How it works</a></p>", html);       // at the foot, under the key
    }

    [Fact]
    public async Task Kits_gives_the_browser_every_clubs_chip_colours()
    {
        var (status, body) = await Get("/kits");
        Assert.Equal(HttpStatusCode.OK, status);
        Assert.Contains("\"157\":\"dc052d,ffffff,", body);        // the shirt's and number's colours, then the shirt as drawn
        Assert.Contains("\"parts\":{\"outline\":\"M16", body);
    }

    [Fact]
    public async Task Clubs_ranks_by_defence_on_its_heading_with_world_places_by_defence()
    {
        var (status, html) = await Get("/clubs?view=def&sort=lt");
        Assert.Equal(HttpStatusCode.OK, status);
        int At(string club) => html.IndexOf($">{club}</a>", StringComparison.Ordinal);
        Assert.True(At("Arsenal") < At("Manchester United") && At("Manchester United") < At("Bayern München"));   // defence 1116, 1050, 1047
        Assert.DoesNotContain(">DEF</a>", html);   // no switch: the headings sort (owner, 2026-12-29)
        Assert.Contains("<span class=\"rel-chip rel-2\">89.3</span>", html);
        var head = html[html.IndexOf("<thead>", StringComparison.Ordinal)..html.IndexOf("</thead>", StringComparison.Ordinal)];
        Assert.DoesNotContain("Baseline", head);
        Assert.Contains("<a href=\"/clubs\">Current</a>", head);   // (the sort is dropped too)
        Assert.Matches("aria-sort=\"descending\"[^>]*>\\s*<a href=\"[^\"]*\">Defence</a>", head);
        Assert.Contains("1st of 2 in the Premier League by Defence", html);
        // a heading changes the table in the browser: the other views' headings, and every view's data
        Assert.Matches("<template data-view-head=\"ovr\">\\s*<tr>", html);
        Assert.Matches("<template data-view-head=\"att\">\\s*<tr>", html);
        Assert.DoesNotContain("<template data-view-head=\"def\">", html);
        Assert.Contains("<script type=\"application/json\" id=\"clubs-views\" data-view=\"def\">{\"o\":{\"ovr\":[", html);
    }

    [Fact]
    public async Task Clubs_ignores_an_unknown_view()
    {
        var (_, html) = await Get("/clubs?view=xyz");
        // attack, defence, current and form, in that order; no Baseline or Gap (owner, 2026-12-29)
        var head = html[html.IndexOf("<thead>", StringComparison.Ordinal)..html.IndexOf("</thead>", StringComparison.Ordinal)];
        Assert.Matches("aria-sort=\"descending\"[^>]*>\\s*<a href=\"[^\"]*\">Current</a>", head);
        int At(string label) => head.IndexOf($">{label}</a>", StringComparison.Ordinal);
        Assert.True(At("Attack") > 0 && At("Attack") < At("Defence") && At("Defence") < At("Current") && At("Current") < At("Form"));
        Assert.DoesNotContain("Baseline", head);
        Assert.DoesNotContain(">Gap<", head);
    }

    [Fact]
    public async Task Clubs_keeps_one_league_and_says_so_in_its_title()
    {
        var (_, html) = await Get("/clubs?c=39");
        // (a country with one league has one chip, named for the country)
        Assert.Contains("<title>England clubs · The Corner FC</title>", html);
        Assert.DoesNotContain("Bayern München</a>", html);
    }

    [Fact]
    public async Task Leagues_ranks_each_league_by_its_clubs_average()
    {
        var (status, html) = await Get("/leagues");
        Assert.Equal(HttpStatusCode.OK, status);
        Assert.Contains("England, best is Arsenal", html);
        Assert.True(html.IndexOf(">Bundesliga</a>", StringComparison.Ordinal) < html.IndexOf(">Premier League</a>", StringComparison.Ordinal));
        // the same menu as the other lists, by continent; an unknown one is every league
        Assert.Contains("id=\"league-filters\"", html);
        Assert.Contains(">Premier League</a>", (await Get("/leagues?c=Europe")).Item2);
        Assert.Contains("name=\"sort\" value=\"lt\"", (await Get("/leagues?c=Europe&sort=lt")).Item2);
        Assert.Contains(">Premier League</a>", (await Get("/leagues?c=Nowhere")).Item2);
        Assert.DoesNotContain(">Premier League</a>", (await Get("/leagues?c=Africa")).Item2);
    }

    [Fact]
    public async Task A_country_lists_its_leagues_cups_and_clubs_and_an_unknown_one_is_not_found()
    {
        var (status, html) = await Get("/country/England");
        Assert.Equal(HttpStatusCode.OK, status);
        Assert.Contains("1</b>league<", html);
        Assert.Contains("2</b>clubs<", html);
        Assert.Contains("2 clubs, best is Arsenal", html);
        Assert.DoesNotContain("Too good for their league", html);     // one league: none above it
        Assert.Equal(HttpStatusCode.NotFound, (await Get("/country/Narnia")).Item1);
    }

    [Fact]
    public async Task Nations_ranks_national_teams_and_links_the_ones_with_players_on_the_site()
    {
        var (status, html) = await Get("/nations");
        Assert.Equal(HttpStatusCode.OK, status);
        Assert.Contains("<a class=\"ls-name\" href=\"/nation/Spain\">Spain</a>", html);
        Assert.Contains("<b class=\"ls-name\">Brazil</b>", html);
        Assert.Contains("Won 8 of 11 in a year", html);
        Assert.Contains("World #1 · Last 12 months: 8W 2D 1L · Last match: 2–1 v Italy (Friendly, 14 Oct 2026)", html);
        Assert.DoesNotContain("Elo ratings from every men", html);                             // no footnote (owner, 2026-12-14)
    }

    [Fact]
    public async Task Nations_shows_one_table_of_attack_defence_style_current_and_the_last_year()
    {
        // one table, no switch (owner, 2026-12-22)
        var (_, html) = await Get("/nations");
        Assert.DoesNotContain("nations-view", html);
        Assert.DoesNotContain(">Baseline</a>", html);
        Assert.Contains("<td class=\"num\">96.7</td>", html);            // Spain's attack
        Assert.Contains("<td class=\"num\">&#x2B;6.7</td>", html);                           // style: attack minus defence
        Assert.Contains("<td class=\"num up\">&#x2B;1.4</td>", html);   // 1 yr: how it's playing now
        Assert.Contains("<td class=\"num\">–</td>", html);                      // Brazil: an older file, no attack
        Assert.Contains("href=\"?sort=change\"", html);
        var (status, side) = await Get("/nations?sort=style");
        Assert.Equal(HttpStatusCode.OK, status);
        Assert.Contains("href=\"?sort=defence\"", side);
        Assert.True(side.IndexOf("Spain") < side.IndexOf("Brazil"));                    // a nation with no style sorts last
    }

    [Fact]
    public async Task Managers_ranks_current_managers_by_career_rating_sorts_by_the_current_club_and_filters_by_league()
    {
        var (status, html) = await Get("/managers");
        Assert.Equal(HttpStatusCode.OK, status);
        // the career rating ranks: Amorim (1080) above Kompany (1050), though Kompany has done more at his club;
        // Klopp (Germany) and Guardiola (out of work) are on it too
        Assert.True(html.IndexOf("J. Klopp") < html.IndexOf("M. Arteta") && html.IndexOf("M. Arteta") < html.IndexOf("P. Guardiola")
            && html.IndexOf("P. Guardiola") < html.IndexOf("R. Amorim") && html.IndexOf("R. Amorim") < html.IndexOf("V. Kompany")
            && html.IndexOf("V. Kompany") < html.IndexOf("N. Newman"));
        Assert.Contains("href=\"/nation/Germany\" title=\"Germany · National team\"", html);
        Assert.Matches("class=\"club-logo shirt\" href=\"/nation/Germany\"[^>]*><svg[^>]*><path d=\"[^\"]*\" fill=\"#ffffff\"", html);   // in Germany's shirt
        Assert.Contains("href=\"?m=6\" title=\"Out of work since May 2025\">P. Guardiola</a>", html);   // on his name, not beside it
        Assert.DoesNotContain("href=\"/club/50\"", html);
        Assert.Contains("<a class=\"team-link\" href=\"?m=1\">M. Arteta</a>", html);
        Assert.DoesNotContain("club-meta", html);                                              // the badge says the club
        Assert.Contains("href=\"/club/42\" title=\"Arsenal · Premier League\"", html);
        Assert.Matches("<td class=\"num\"> *<span class=\"rel-chip rel-\\d\">91.2</span>", html);
        Assert.Contains("Career: 234 rated matches at 1 club, average club strength 89.6", html);
        Assert.DoesNotContain("managers-career", html);                                        // no career until one is picked
        Assert.Contains("In charge since Dec 2019 · ", html);
        // one club: Club +/- is his Arsenal line in Career +/- (51 up, clubs at its level 10 up), not the raw +51
        var arteta = System.Net.WebUtility.HtmlDecode(html);
        arteta = arteta[arteta.IndexOf("Arsenal (Dec 2019 – now)")..arteta.IndexOf("</tr>", arteta.IndexOf("Arsenal (Dec 2019 – now)"))];
        Assert.StartsWith("Arsenal (Dec 2019 – now)  +3.2\"><span class=\"form-up\">+3.2</span></td>", arteta);   // Career +/-
        Assert.Contains("88.0 → 92.0</td>", arteta);
        Assert.EndsWith("<td class=\"num\"><span class=\"form-up\">+3.2</span></td>\n                    ", arteta);   // Club +/-
        Assert.DoesNotContain("<span class=\"form-up\">+4.0</span>", html);
        Assert.Contains("Measured from Apr 2021", html);
        Assert.Contains("165W 48D 59L in 272 matches · Club strength 88.0 ", html);
        Assert.Contains(" 92.0 (+4.0) · Clubs that started at its level +0.8", System.Net.WebUtility.HtmlDecode(html));
        var decoded = System.Net.WebUtility.HtmlDecode(html);
        Assert.Contains("<td class=\"num\" title=\"Career +/- by club, adjusted for league movement\n" +
            "Bayern München (Jul 2024 – now)  +2.8\nBurnley (Jul 2022 – May 2024)  +1.6\nAnderlecht (Aug 2020 – Jun 2022)  no data\"", decoded);
        Assert.Contains("Manchester United (Nov 2024 – now)  −1.6", decoded);
        Assert.Contains("id=\"manager-filters\" data-filter-menu", html);
        Assert.Contains("value=\"39\" class=\"filter-chip", html);
        Assert.Contains("84.0 → 82.0", System.Net.WebUtility.HtmlDecode(html));
        Assert.Contains("<span class=\"form-up\">+0.8</span>", html);                       // Newman: 25 down, but clubs at his level fell 35
        Assert.DoesNotContain("tab-intro", html);                                              // no intro at the top

        (_, html) = await Get("/managers?c=78");
        Assert.Contains("V. Kompany", html);
        Assert.DoesNotContain("M. Arteta", html);
        Assert.Matches("value=\"78\"[^>]*aria-pressed=\"true\"", html);
        (_, html) = await Get("/managers?c=c%3AEngland&sort=gain");
        Assert.Contains("M. Arteta", html);
        Assert.DoesNotContain("V. Kompany", html);

        (_, html) = await Get("/managers?w=free");
        Assert.Contains("P. Guardiola", html);
        Assert.DoesNotContain("M. Arteta", html);
        Assert.Contains("<option value=\"free\" selected=\"selected\">Out of work</option>", html);
        Assert.Contains("href=\"?w=free&amp;m=6\"", html);                                   // his career keeps the filter
        (_, html) = await Get("/managers?w=national");
        Assert.Contains("J. Klopp", html);
        Assert.DoesNotContain("P. Guardiola", html);

        (_, html) = await Get("/managers?sort=adjusted");
        Assert.True(html.IndexOf("M. Arteta") < html.IndexOf("V. Kompany") && html.IndexOf("V. Kompany") < html.IndexOf("N. Newman")
            && html.IndexOf("N. Newman") < html.IndexOf("R. Amorim"));                         // league-adjusted, as Career +/- is: Newman +10

        (_, html) = await Get("/managers?sort=gain&c=nowhere");
        Assert.True(html.IndexOf("V. Kompany") < html.IndexOf("J. Klopp") && html.IndexOf("J. Klopp") < html.IndexOf("M. Arteta")
            && html.IndexOf("M. Arteta") < html.IndexOf("R. Amorim") && html.IndexOf("R. Amorim") < html.IndexOf("N. Newman"));
        // (Kompany +35 at Bayern and +20 at Burnley; Klopp's Germany spell isn't rated yet; Newman has none)
        Assert.Contains("<input type=\"hidden\" name=\"sort\" value=\"gain\" />", html);
        Assert.Contains("<span class=\"rel-chip rel-", html);                                  // the rating, coloured as clubs are
        Assert.DoesNotContain("Per 38", html);
        (_, html) = await Get("/managers?sort=rate");
        Assert.Contains("<th class=\"num sortable active\" aria-sort=\"descending\"", html);   // an old link: by rating

        (_, html) = await Get("/managers?m=2&c=78");
        html = System.Net.WebUtility.HtmlDecode(html);
        Assert.Contains("V. Kompany's career", html);
        Assert.True(html.IndexOf("Bayern München") < html.IndexOf("Burnley") && html.IndexOf("Burnley") < html.IndexOf("Anderlecht"));
        Assert.Contains("Jul 2024 – now", html);
        Assert.Contains("Jul 2022 – May 2024", html);
        Assert.Matches("<td class=\"num col-gap\"> *<span class=\"rel-chip rel-\\d\">70.4</span>", html);
        Assert.Contains("Added to his clubs in all", html);                                  // +35 and +20
        Assert.Contains("<td>Aug 2020 – Jun 2022</td>", html);                               // Anderlecht: listed, not rated
    }

    [Fact]
    public async Task Managers_before_its_first_export_shows_an_empty_list_not_a_fault()
    {
        using var site = new SiteFactory("production", r => StubHandler.Json(r.RequestUri!.Query.Contains("p_key=site&") ? Site : "null"));
        var res = await site.CreateClient(new() { BaseAddress = new Uri("https://thecornerfc.com") }).GetAsync("/managers");
        Assert.Equal(HttpStatusCode.OK, res.StatusCode);
        Assert.Contains("No managers to show for these filters.", await res.Content.ReadAsStringAsync());
    }
}
