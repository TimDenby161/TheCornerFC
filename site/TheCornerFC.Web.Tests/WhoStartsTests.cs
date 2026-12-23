using System.Text.Json;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Tests;

// Who starts: the first round's rows read from the fantasy document, and a free account's list
public class WhoStartsTests
{
    const string Doc = """
        {"gameweeks":[{"id":16,"first_kickoff":"2026-12-19T15:00:00+00:00"},{"id":17,"first_kickoff":"2026-12-26T12:30:00+00:00"}],
         "teams":{"50":["Manchester City","MCI"],"64":["Hull City","HUL"],"35":["Bournemouth","BOU"],"1346":["Coventry","COV"]},
         "fields":["player","name","team","position","fpl_position","price","fpl_status","fpl_chance","availability"],
         "cell_fields":["gw","opponent","home","xp","minutes","goals","assists","p_clean_sheet","parts","p_start","p60"],
         "players":[[1,"E. Haaland",50,"F","FWD",14.5,"a",null,null],[2,"J. Gvardiol",50,"D","DEF",6.1,"a",null,"DOUBTFUL"],[3,"M. Tavernier",35,"M","MID",5.5,"a",null,null]],
         "cells":[[[0,64,true,6.53,77,0.8,0.1,0.4,[],0.93,0.88],[1,35,false,5.0,70,0.6,0.1,0.3,[],0.9,0.8]],
                  [[0,64,true,4.23,58,0.1,0.1,0.4,[],0.62,0.55]],
                  [[0,1346,false,5.57,79,0.3,0.3,0.2,[],0.95,0.9]]]}
        """;

    [Fact]
    public void Reads_the_first_round_best_points_first()
    {
        var (round, kickoff, rows) = WhoStarts.Read(JsonDocument.Parse(Doc).RootElement);
        Assert.Equal(16, round);
        Assert.Equal("2026-12-19T15:00:00+00:00", kickoff);
        Assert.Equal(["E. Haaland", "M. Tavernier", "J. Gvardiol"], rows.Select(r => r.Name));
        var h = rows[0];
        Assert.Equal(("Manchester City", "MCI", "Hull City", true), (h.Team, h.Short, h.Opponent, h.Home));
        Assert.Equal((0.93, 0.88, 77, 6.53), (h.Start, h.Sixty, h.Minutes, h.Points));
        Assert.Equal((0.8, 0.1), (h.Goals, h.Assists));
        Assert.Equal("DOUBTFUL", rows[2].News);
        Assert.Equal((1, 50), (h.Pid, h.TeamId));      // to match the predicted elevens' players and clubs
    }

    [Fact]
    public void An_older_export_without_start_chances_gives_no_rows()
    {
        var old = Doc.Replace(""","p_start","p60"]""", "]");
        Assert.Empty(WhoStarts.Read(JsonDocument.Parse(old).RootElement).Rows);
    }

    [Fact]
    public void A_free_account_keeps_every_player_in_order_with_figures_for_the_top_three()
    {
        var rows = Enumerable.Range(1, 5).Select(i => new WhoStarts.Row($"P{i}", "T", "T", "O", true, "M", 0.9, 0.8, 80, 6 - i, "x", Goals: 0.3, Assists: 0.2)).ToList();
        var locked = WhoStarts.Locked(rows);
        Assert.Equal(rows.Select(r => r.Name), locked.Select(r => r.Name));
        Assert.All(locked.Take(WhoStarts.FreeRows), r => Assert.NotNull(r.Start));
        Assert.All(locked.Skip(WhoStarts.FreeRows), r => Assert.True(r is { Start: null, Sixty: null, Minutes: null, Points: null, News: null, Goals: null, Assists: null }));
    }
}
