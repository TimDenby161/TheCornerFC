using System.Text.Json;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Tests;

// Home (owner's design, 2026-12-29): the team on the pitch, the line-up record, the match to call,
// the captain asked for by the browser, and where the bare address goes
public class HomeTests
{
    static readonly DateTimeOffset Now = DateTimeOffset.Parse("2026-12-29T18:00:00Z");
    static readonly SiteDoc Site = JsonSerializer.Deserialize<SiteDoc>("""
        {"match_fields":["id","kickoff","league","home","away","status","hg","ag","p_home","p_draw","p_away"],
         "generated_at":"","competitions":{},"teams":{"1":"Everton","2":"Manchester City","3":"Leeds"}}
        """, Database.Json)!;
    static List<Match> Rows(string matches) => ClubData.MatchRows(Site, JsonSerializer.Deserialize<MatchesAnswer>($$"""{"matches":{{matches}},"reasons":{},"paywall":true}""", Database.Json)!);
    static readonly string[] Roles = ["GK", "LB", "CB", "CB", "RB", "DM", "CM", "LW", "AM", "RW", "ST"];
    static List<Lineups.XiRow> Eleven(double rank) => Roles.Select((r, i) => new Lineups.XiRow(i + 1, $"First{i} Last{i}", r, rank)).ToList();

    [Fact]
    public void The_stronger_side_of_the_free_match_stands_on_the_pitch_all_eleven_of_it()
    {
        PredictedLineups.MatchXi M(string at) => new(9, at, new(1, "Everton", Eleven(70)), new(2, "Manchester City", Eleven(90.4)), false);
        var t = FrontPage.Of(M("2026-12-29T20:15:00Z"), Now, "Europe/London")!;
        Assert.Equal(2, t.Id);
        Assert.Equal("Man City’s team tonight, as we predict it. They haven’t announced it yet.", t.Say);
        Assert.Equal(11, t.Players.Count);
        Assert.All(t.Players, p => { Assert.Equal("90", p.Ability); Assert.InRange(p.X, -40, 40); Assert.InRange(p.Z, 14, 99); });
        Assert.Equal(11, t.Players.Select(p => (p.X, p.Z)).Distinct().Count());
        // team sheets come out about 75 minutes before: from then the page doesn't say they haven't
        Assert.Equal("Man City’s team tonight, as we predict it.", FrontPage.Of(M("2026-12-29T19:10:00Z"), Now, "Europe/London")!.Say);
        Assert.StartsWith("Man City’s team on Saturday,", FrontPage.Of(M("2027-01-02T15:00:00Z"), Now, "Europe/London")!.Say);
        Assert.Null(FrontPage.Of(M("2026-12-29T20:15:00Z") with { Home = new(1, "Everton", null) }, Now, "Europe/London"));
    }

    [Fact]
    public void Every_shape_has_a_place_for_each_man_the_page_has_a_class_for()
    {
        int[][] shapes = [[1, 4, 3, 3], [1, 4, 2, 3, 1], [1, 3, 4, 2, 1], [1, 5, 3, 2], [1, 3, 5, 2], [1, 4, 4, 2], [1, 4, 1, 2, 2, 1], [1, 5, 5]];
        foreach (var shape in shapes)
        {
            var at = FrontPage.Places(shape);
            Assert.Equal(shape, at.Select(l => l.Count));
            Assert.All(at.SelectMany(l => l), p => { Assert.InRange(p.X, -40, 40); Assert.InRange(p.Z, 14, 99); });
            Assert.All(at, l => Assert.Equal(l.Select(p => p.X).Order(), l.Select(p => p.X)));
        }
    }

    [Fact]
    public void The_last_marked_line_up_is_the_latest_whatever_its_score()
    {
        string[] fields = ["fixture", "kickoff", "league", "team", "opponent", "home", "correct", "missed"];
        JsonElement[] Row(string at, int league, int team, int home, int right, int[] missed) =>
            JsonSerializer.SerializeToElement(new object[] { 1, at, league, team, 9, home, right, missed }).EnumerateArray().ToArray();
        var d = new LiveDoc(fields, [Row("2026-12-27T15:00:00Z", 39, 2, 1, 11, []), Row("2026-12-28T15:00:00Z", 39, 3, 0, 11, []),
            Row("2026-12-28T15:00:00Z", 39, 1, 1, 7, [5]), Row("2026-12-28T20:00:00Z", 140, 2, 1, 10, [])], Players: new() { ["5"] = "Tyrick Mitchell" });
        var m = FrontPage.Latest(d, Site, Now)!;
        Assert.Equal(("Everton", 7), (m.Club, m.Correct));
        Assert.Equal(["Mitchell"], m.Missed);
        Assert.Null(FrontPage.Latest(new LiveDoc(fields, []), Site, Now));
    }

    [Fact]
    public void The_match_to_call_is_the_free_one_else_the_next_with_the_models_chances()
    {
        var round = Rows("""
            [[1,"2026-12-29T15:00:00+00:00",39,1,3,"FT",1,0,0.5,0.25,0.25],
             [2,"2026-12-29T19:30:00+00:00",39,3,1,"NS",null,null,null,null,null],
             [3,"2026-12-29T20:00:00+00:00",39,3,1,"NS",null,null,0.3,0.4,0.3],
             [4,"2026-12-29T20:15:00+00:00",39,1,2,"NS",null,null,0.17,0.22,0.61]]
            """);
        var free = FrontPage.ToCall(round, 4, Site, Now)!;
        Assert.Equal((4, ("away", 61)), (free.Id, free.Model));
        var next = FrontPage.ToCall(round, null, Site, Now)!;
        Assert.Equal((3, ("draw", 40)), (next.Id, next.Model));
        Assert.Null(FrontPage.ToCall(round.Take(2), null, Site, Now));
    }

    [Fact]
    public void Two_shirts_that_look_alike_are_told_apart()
    {
        var (a, l, e) = (Shirts.For("Arsenal", null), Shirts.For("Somewhere", ["e41e2c", "ffffff"]), Shirts.For("Somewhere", ["0237ab", "ffffff"]));
        Assert.Equal("ffffff", Shirts.Apart(a, l).Fill);
        Assert.Equal("0237ab", Shirts.Apart(a, e).Fill);
        Assert.Equal("e10000", a.Fill);             // the checked home colours win over the feed's
        Assert.DoesNotContain("style=", Shirts.BigText(a));
    }

    [Fact]
    public async Task Home_draws_without_any_data_and_never_writes_a_fantasy_figure()
    {
        using var site = new SiteFactory("production", r => StubHandler.Json(r.RequestUri!.Query.Contains("p_key=site&")
            ? """{"generated_at":"","competitions":{},"teams":{}}""" : "null"));
        var r = await site.CreateClient(new() { AllowAutoRedirect = false, BaseAddress = new("https://thecornerfc.com") }).GetAsync("/");
        var html = await r.Content.ReadAsStringAsync();
        Assert.Equal(System.Net.HttpStatusCode.OK, r.StatusCode);
        Assert.Contains("hm-pitch", html);
        Assert.Contains("data-home-close", html);
        Assert.DoesNotContain("hm-man ", html);
        Assert.DoesNotContain("style=\"", html);
        Assert.Matches("data-captain hidden></a>", html);
    }

    [Fact]
    public void The_captain_is_the_most_expected_points_in_the_next_round()
    {
        using var doc = JsonDocument.Parse("""
            {"gameweeks":[{"id":19,"first_kickoff":"2026-12-30T19:30:00Z"}],"fields":["name","team","position"],"cell_fields":["gw","opponent","home","xp","p_start"],
             "teams":{"1":["Everton","EVE"],"2":["Manchester City","MCI"]},"players":[["Barry","1","F"],["Haaland","2","F"]],
             "cells":[[[0,"2",true,4.1,0.9]],[[0,"1",false,6.25,0.9],[1,"1",true,9,0.9]]]}
            """);
        var a = JsonSerializer.SerializeToElement(FantasyPointsCache.Captain(doc.RootElement, null));
        Assert.Equal(("Haaland", "6.3", false, "Everton"), (a.GetProperty("name").GetString(), a.GetProperty("points").GetString(), a.GetProperty("home").GetBoolean(), a.GetProperty("opponent").GetString()));
    }
}
