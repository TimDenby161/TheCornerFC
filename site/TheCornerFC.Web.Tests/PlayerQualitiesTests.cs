using System.Text.Json;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Tests;

public class PlayerQualitiesTests
{
    static readonly SiteDoc Site = JsonSerializer.Deserialize<SiteDoc>("""
        {"generated_at":"2026-12-23T01:40:00+00:00","competitions":{"42":{"name":"League Two","country":"England","type":"League"}},"teams":{"1345":"Chesterfield"},
         "player_fields":["id","name","position","rank","team","league","seasons","skills"],"player_seasons":[2026]}
        """, new JsonSerializerOptions(JsonSerializerDefaults.Web) { PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower })!;

    static Player Of(string position, string skills) => ClubData.Players(Site,
        [JsonSerializer.Deserialize<JsonElement[]>($"[1,\"A. Player\",\"{position}\",61.6,1345,42,[61.6],{skills}]")!]).Single();

    [Fact]
    public void A_left_back_who_gets_forward_reads_strongest_first_with_his_style()
    {
        var view = PlayerQualities.Of(Of("LB", """{"q_creating":94,"q_tackling":9,"q_lasts":29,"q_forward":87,"q_peers":89,"q_league":42,"q_wide":0}"""), Site, false)!;
        // tackling little isn't bad, so it is said and not scored; what doesn't repeat isn't shown
        Assert.Equal([("Creating chances", 94, 6)], view.Lines.Select(l => (l.Label, l.Mark, l.Place)));
        Assert.Equal([("Rarely", "tackles")], view.Often);
        Assert.Equal("One of the best full-backs and wing-backs in League Two at making chances.", view.Say);
        Assert.StartsWith("More of an attacker", view.Forward);
        Assert.Contains("87% of full-backs and wing-backs", view.Forward);
        Assert.Equal(89, view.Peers);
        Assert.Empty(view.Lately);
    }

    [Fact]
    public void He_is_said_in_a_sentence_from_his_best_two_and_his_worst()
    {
        string Say(string position, string q) => PlayerQualities.Of(Of(position, $"{{{q},\"q_peers\":24,\"q_league\":42}}"), Site, false)!.Say;
        Assert.Equal("No other striker in League Two gets more chances or wins more of his duels. He rarely makes chances for others.", Say("ST", "\"q_threat\":100,\"q_duels\":100,\"q_creating\":8,\"q_finishing\":2"));
        Assert.Equal("Better than most centre-backs in League Two at winning duels.", Say("CB", "\"q_duels\":70,\"q_discipline\":40"));
        Assert.Equal("No better than most strikers in League Two at anything we score. He gives the ball away a lot.", Say("ST", "\"q_threat\":50,\"q_security\":10"));
    }

    [Fact]
    public void A_change_says_whether_it_is_clear_and_whether_his_side_changed_too()
    {
        var view = PlayerQualities.Of(Of("ST", """{"q_threat":42,"q_peers":57,"q_league":42,"d_threat":-23,"d_service":-15,"d_creating":31}"""), Site, false)!;
        Assert.Equal(2, view.Lately.Count);
        Assert.StartsWith("Down", view.Lately[0]);
        Assert.Contains("could be chance", view.Lately[0]);
        Assert.EndsWith("His side had fewer shots on target too.", view.Lately[0]);
        Assert.EndsWith("A clear change.", view.Lately[1]);
    }

    [Fact]
    public void Nothing_shows_behind_the_paywall_or_without_the_figures()
    {
        Assert.Null(PlayerQualities.Of(Of("ST", """{"q_threat":42,"q_peers":57,"q_league":42}"""), Site, true));
        Assert.Null(PlayerQualities.Of(Of("ST", """{"finishing":42}"""), Site, false));
    }

    [Fact]
    public void Where_he_plays_is_in_words()
    {
        static Dictionary<string, JsonElement[][]> At(string json) => new() { ["12m"] = JsonSerializer.Deserialize<JsonElement[][]>(json)! };
        Assert.Equal("Started in the last 12 months at left-back (75%), centre-back (25%), by minutes.", PlayerQualities.Plays(At("""[["LB",900],["CB",300],["SUB",80]]""")));
        Assert.Equal("Every start with a known position in the last 12 months was at right wing.", PlayerQualities.Plays(At("""[["RW",900]]""")));
        Assert.Null(PlayerQualities.Plays(null));
    }
}
