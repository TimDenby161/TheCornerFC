using System.Text.Json;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Tests;

// My team: a visitor's squad from FPL's answers, with the transfers already made for the next gameweek
public class FplSquadTests
{
    static JsonElement J(string s) => JsonDocument.Parse(s).RootElement;
    const string Picks = """{"active_chip":null,"picks":[{"element":10,"position":1},{"element":20,"position":2},{"element":30,"position":3}]}""";

    [Fact]
    public void Picks_in_order_when_nothing_has_changed()
    {
        Assert.Equal([10, 20, 30], FplSquadClient.Read.Players(J(Picks), J("[]"), 9));
    }

    [Fact]
    public void Transfers_for_the_next_gameweek_are_swapped_in_in_time_order_and_older_ones_ignored()
    {
        var transfers = J("""
            [{"element_in":40,"element_out":20,"event":9,"time":"2026-12-10T09:00:00Z"},
             {"element_in":50,"element_out":40,"event":9,"time":"2026-12-11T09:00:00Z"},
             {"element_in":20,"element_out":99,"event":8,"time":"2026-12-01T09:00:00Z"}]
            """);
        Assert.Equal([10, 50, 30], FplSquadClient.Read.Players(J(Picks), transfers, 9));
    }

    [Fact]
    public void A_free_hit_is_seen_and_an_empty_answer_is_no_squad()
    {
        Assert.Equal("freehit", FplSquadClient.Read.ActiveChip(J("""{"active_chip":"freehit","picks":[]}""")));
        Assert.Null(FplSquadClient.Read.ActiveChip(J(Picks)));
        Assert.Empty(FplSquadClient.Read.Players(J("{}"), J("{}"), 9));
    }

    [Fact]
    public void Ten_lookups_per_visitor_in_ten_minutes_then_free_again()
    {
        var fpl = new FplSquadClient(new HttpClient());
        var t = DateTimeOffset.Parse("2026-12-13T18:00:00Z");
        for (var i = 0; i < FplSquadClient.Allowed; i++) Assert.True(fpl.MayAsk("a", t.AddSeconds(i)));
        Assert.False(fpl.MayAsk("a", t.AddMinutes(5)));
        Assert.True(fpl.MayAsk("b", t.AddMinutes(5)));                  // each visitor counts alone
        Assert.True(fpl.MayAsk("a", t + FplSquadClient.Window));        // a new window
    }
}
