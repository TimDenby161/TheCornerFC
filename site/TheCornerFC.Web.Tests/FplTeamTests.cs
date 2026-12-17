using System.Text.Json;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Tests;

// The planner's team for any visitor (FplTeam.cs): the same answers as the FPL job's team doc for the
// owner (tests/test_fpl_team.py, whose fixtures these are)
public class FplTeamTests
{
    static JsonElement J(string s) => JsonDocument.Parse(s).RootElement;
    static readonly DateTimeOffset Now = new(2026, 10, 1, 12, 0, 0, TimeSpan.Zero);
    const string Bootstrap = """
        {"events":[{"id":5,"deadline_time":"2026-09-18T17:30:00Z","finished":true},{"id":6,"deadline_time":"2026-10-10T10:00:00Z","finished":false}],
         "chips":[{"id":1,"name":"wildcard","start_event":2,"stop_event":19},{"id":2,"name":"wildcard","start_event":20,"stop_event":38},{"id":5,"name":"3xc","start_event":1,"stop_event":19}],
         "elements":[
          {"id":1,"web_name":"Raya","team":1,"element_type":1,"now_cost":61,"cost_change_start":1,"status":"a"},
          {"id":12,"web_name":"Saka","team":1,"element_type":3,"now_cost":98,"cost_change_start":3,"status":"d","chance_of_playing_next_round":75,"news":"Knock"},
          {"id":95,"web_name":"Dango","team":4,"element_type":3,"now_cost":63,"cost_change_start":-2,"status":"a"},
          {"id":300,"web_name":"Stach","team":11,"element_type":3,"now_cost":60,"cost_change_start":0,"status":"a"}]}
        """;
    const string Entry = """{"id":3996593,"name":"AI XI","started_event":1,"current_event":5,"summary_overall_points":277,"summary_overall_rank":6522593}""";
    const string History = """
        {"current":[{"event":1,"event_transfers":0},{"event":2,"event_transfers":2},{"event":3,"event_transfers":2},{"event":4,"event_transfers":0},{"event":5,"event_transfers":2}],"chips":[]}
        """;
    const string Transfers = """
        [{"element_in":95,"element_in_cost":65,"element_out":7,"element_out_cost":60,"event":3,"time":"2026-09-04T15:31:37Z"},
         {"element_in":12,"element_in_cost":95,"element_out":8,"element_out_cost":74,"event":5,"time":"2026-09-17T09:07:51Z"},
         {"element_in":300,"element_in_cost":60,"element_out":95,"element_out_cost":63,"event":6,"time":"2026-10-01T09:00:00Z"}]
        """;
    const string Picks = """{"entry_history":{"bank":7},"picks":[{"element":1,"position":1},{"element":95,"position":3},{"element":12,"position":2}]}""";

    [Fact]
    public void SellingPriceKeepsHalfARiseAndAllOfAFall()
    {
        Assert.Equal(96, FplTeam.SellingPrice(98, 95));
        Assert.Equal(95, FplTeam.SellingPrice(96, 95));
        Assert.Equal(63, FplTeam.SellingPrice(63, 65));
    }

    [Fact]
    public void FreeTransfersFollowFplRules()
    {
        Assert.Equal(1, FplTeam.FreeTransfers(J(History), 1));
        var rolled = J($$"""{"current":[{{string.Join(",", Enumerable.Range(1, 9).Select(e => $$"""{"event":{{e}},"event_transfers":0}"""))}}],"chips":[]}""");
        Assert.Equal(5, FplTeam.FreeTransfers(rolled, 1));
        var wc = J("""{"current":[{"event":1},{"event":2},{"event":3},{"event":4,"event_transfers":9}],"chips":[{"name":"wildcard","event":4}]}""");
        Assert.Equal(3, FplTeam.FreeTransfers(wc, 1));
        var late = J("""{"current":[{"event":4},{"event":5,"event_transfers":0}],"chips":[]}""");
        Assert.Equal(2, FplTeam.FreeTransfers(late, 4));
    }

    [Fact]
    public void ChipWindowsMarkThePlayedOneOnly()
    {
        var rows = FplTeam.Chips(J(Bootstrap), J("""{"chips":[{"name":"wildcard","event":4}]}"""));
        Assert.Equal([("3xc", 1, (int?)null), ("wildcard", 2, 4), ("wildcard", 20, null)], rows.Select(r => (r.Name, r.Start, r.Played)).ToList());
    }

    [Fact]
    public void TeamHasPricesBankAndTheTransfersAlreadyMade()
    {
        var t = FplTeam.Build(J(Bootstrap), J(Entry), J(History), J(Transfers), J(Picks), Now)!;
        Assert.Equal((6, 1, 2026, 10), (t.NextEvent, t.FreeTransfers, t.Season, t.Bank));   // bank 0.7 + 6.3 - 6.0
        Assert.Equal([1, 12, 300], t.Squad.Select(s => s.Fpl));                              // pick order, Stach in for Dango
        var (raya, saka, stach) = (t.Squad[0], t.Squad[1], t.Squad[2]);
        Assert.Equal((60, "G"), (raya.Sell, raya.Pos));
        Assert.Equal((96, 75, "d"), (saka.Sell, saka.Chance, saka.Status));
        Assert.Equal((60, 11), (stach.Sell, stach.FplTeam));
        Assert.Equal([new FplTeam.Move(95, 300, "Dango", "Stach")], t.Made);
        Assert.Equal((277, 6522593), (t.OverallPoints, t.OverallRank));
    }

    [Fact]
    public void TeamIsSentInThePlannersNames()
    {
        var t = FplTeam.Build(J(Bootstrap), J(Entry), J(History), J(Transfers), J(Picks), Now)!;
        var s = JsonSerializer.Serialize(t, FplTeam.Json);
        foreach (var k in new[] { "\"next_event\":6", "\"next_deadline\":", "\"free_transfers\":1", "\"fpl_team\":11", "\"out_name\":\"Dango\"", "\"overall_rank\":" })
            Assert.Contains(k, s);
        Assert.DoesNotContain("Knock", s);         // FPL's free-text news isn't sent
    }

    [Fact]
    public void NoTeamOnceTheSeasonIsOver() =>
        Assert.Null(FplTeam.Build(J(Bootstrap), J(Entry), J(History), J(Transfers), J(Picks), new DateTimeOffset(2027, 6, 1, 0, 0, 0, TimeSpan.Zero)));
}
