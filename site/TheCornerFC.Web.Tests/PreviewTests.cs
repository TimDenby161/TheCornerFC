using System.Text.Json;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Tests;

// Trying Beat the Model before signing up (T-120): the round's fixtures for a signed-out visitor,
// from the public match list, with nothing of the model's and nothing about any account
public class PreviewTests
{
    static Match M(int id, string kickoff, string round, string status = "NS", int league = 39) =>
        new(id, kickoff, league, round, 40 + id, 60 + id, status, null, null, null, null, null, null, null, null, null,
            null, null, null, null, null, null, null, null, null, null, null, null, null, null, null, null, null, []);
    static readonly DateTimeOffset Now = DateTimeOffset.Parse("2026-12-04T10:00:00Z");
    static IEnumerable<Match> Round(int n, string day, string status = "NS", int count = 10) =>
        Enumerable.Range(0, count).Select(i => M(n * 100 + i, $"{day}T{12 + i % 8:00}:00:00+00:00", $"Regular Season - {n}", status));

    [Fact]
    public void The_round_is_the_one_holding_the_earliest_unfinished_match()
    {
        var all = Round(13, "2026-11-29", "FT").Concat(Round(14, "2026-12-06")).Concat(Round(15, "2026-12-13")).ToList();
        var got = BeatTheModel.PreviewRound(all, Now);
        Assert.Equal(14, got!.Value.Round);
        Assert.Equal(10, got.Value.Matches.Count);
        Assert.Equal(got.Value.Matches.OrderBy(m => m.Kickoff, StringComparer.Ordinal).Select(m => m.Id), got.Value.Matches.Select(m => m.Id));
    }

    [Fact]
    public void A_single_rearranged_game_or_another_league_does_not_take_over()
    {
        var all = Round(9, "2026-12-05", count: 1)
            .Concat(Enumerable.Range(0, 10).Select(i => M(900 + i, "2026-12-05T15:00:00+00:00", "Regular Season - 20", league: 40)))
            .Concat(Round(14, "2026-12-06")).ToList();
        Assert.Equal(14, BeatTheModel.PreviewRound(all, Now)!.Value.Round);
        Assert.Null(BeatTheModel.PreviewRound(Round(13, "2026-11-29", "FT"), Now));
    }

    [Fact]
    public void The_days_asked_for_are_the_same_all_day_so_visitors_share_one_answer()
    {
        var a = BeatTheModel.PreviewDays(DateTimeOffset.Parse("2026-12-04T00:00:01Z"));
        Assert.Equal(a, BeatTheModel.PreviewDays(DateTimeOffset.Parse("2026-12-04T23:59:59Z")));
        Assert.Equal(("2026-12-03T00:00:00Z", "2027-01-01T00:00:00Z"), a);
    }

    [Fact]
    public async Task A_signed_out_visitor_gets_the_fixtures_and_nothing_more()
    {
        var day = DateTimeOffset.UtcNow.AddDays(2).ToString("yyyy-MM-dd");
        var rows = string.Join(",", Enumerable.Range(0, 6).Select(i =>
            $$"""[{{100 + i}},"{{day}}T15:00:00+00:00",39,"Regular Season - 14",40,50,"NS",null,null,0.61]"""));
        using var site = new SiteFactory("production", r => r.RequestUri!.AbsolutePath.Replace("/rest/v1/rpc/", "") switch
        {
            "site_matches" => StubHandler.Json("""{"matches":[""" + rows + """],"reasons":{}}"""),
            "site_doc" => StubHandler.Json("""{"generated_at":"","competitions":{},"teams":{"40":"Liverpool","50":"Manchester City"},"match_fields":["id","kickoff","league","round","home","away","status","hg","ag","p_home"]}"""),
            _ => StubHandler.Json("null"),
        });
        var client = site.CreateClient(new() { BaseAddress = new Uri("https://thecornerfc.com"), HandleCookies = false });
        var r = await client.GetAsync("/btm/preview");
        var text = await r.Content.ReadAsStringAsync();
        var json = JsonDocument.Parse(text).RootElement;
        Assert.True(json.GetProperty("ok").GetBoolean());
        Assert.Equal(14, json.GetProperty("round").GetInt32());
        Assert.Equal(6, json.GetProperty("matches").GetArrayLength());
        Assert.Equal("Liverpool", json.GetProperty("teams").GetProperty("40").GetString());
        Assert.DoesNotContain("0.61", text);   // no model figures
        Assert.Single(site.Handler.Sent, x => x.RequestUri!.AbsolutePath.EndsWith("site_matches"));
        Assert.DoesNotContain(site.Handler.Sent, x => x.RequestUri!.AbsolutePath.Contains("btm_"));
    }
}
