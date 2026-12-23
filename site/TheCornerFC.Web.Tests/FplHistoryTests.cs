using System.Text.Json;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Tests;

public class FplHistoryTests
{
    static JsonElement J(string s) => JsonDocument.Parse(s).RootElement;
    static readonly DateTimeOffset Now = new(2026, 10, 25, 12, 0, 0, TimeSpan.Zero);
    const string Boot = """
        {"events":[{"id":5,"deadline_time":"2026-10-01T10:00:00Z","finished":true},{"id":6,"deadline_time":"2026-10-08T10:00:00Z","finished":true},
          {"id":7,"deadline_time":"2026-10-16T10:00:00Z","finished":true},{"id":8,"deadline_time":"2026-10-25T10:00:00Z","finished":false},{"id":9,"deadline_time":"2026-11-01T10:00:00Z","finished":false}],
         "elements":[{"id":1,"web_name":"Old"},{"id":2,"web_name":"New"},{"id":3,"web_name":"Third"},{"id":4,"web_name":"Loan"}]}
        """;
    static string T(int gw, int o, int i, string time) => $$"""{"event":{{gw}},"element_out":{{o}},"element_in":{{i}},"time":"{{time}}"}""";
    static Dictionary<int, Dictionary<int, int>> Pts(params (int Gw, int A, int B, int C, int D)[] rows) =>
        rows.ToDictionary(r => r.Gw, r => new Dictionary<int, int> { [1] = r.A, [2] = r.B, [3] = r.C, [4] = r.D });

    [Fact]
    public void AWeeksSwapsAreCountedAsSquadChanges()
    {
        Assert.Equal([(1, 3)], FplHistory.Net([(1, 2), (2, 3)]));
        Assert.Empty(FplHistory.Net([(1, 2), (2, 1)]));
        Assert.Equal([(3, 2)], FplHistory.Net([(1, 2), (3, 1)]));
    }

    [Fact]
    public void EachTransferIsScoredThatWeekAndForAsLongAsHeWasKept()
    {
        var played = FplHistory.Played(J(Boot), Now);
        Assert.Equal([(5, true), (6, true), (7, true), (8, false)], played);       // 9 hasn't started
        var weeks = FplHistory.Build(J(Boot), J("""{"current":[{"event":5,"event_transfers_cost":4},{"event":8}],"chips":[{"name":"freehit","event":6}]}"""),
            J($"[{T(9, 3, 1, "e")},{T(8, 2, 3, "d")},{T(6, 2, 4, "c")},{T(5, 1, 2, "b")}]"), played, Pts((5, 2, 9, 0, 0), (6, 1, 3, 0, 12), (7, 6, 2, 0, 0), (8, 0, 1, 5, 0)));
        Assert.Equal([8, 6, 5], weeks.Select(w => w.Gw));                            // newest first; the coming week's isn't shown
        Assert.True(weeks[0].Live);
        Assert.Equal(new FplHistory.Swap("New", "Third", 1, 5, 1, 5, 1, true), weeks[0].Swaps.Single());
        Assert.Equal(new FplHistory.Swap("New", "Loan", 3, 12, 3, 12, 1, false), weeks[1].Swaps.Single());   // a Free Hit: its week only
        Assert.Equal(new FplHistory.Swap("Old", "New", 2, 9, 9, 14, 3, false), weeks[2].Swaps.Single());     // gameweeks 5 to 7, then sold
        Assert.Equal((4, "freehit"), (weeks[2].Cost, weeks[1].Chip));
    }

    // TheCorner FC's own team is the owner's to see: anyone else who types its ID is told so, and FPL isn't asked
    [Theory]
    [InlineData("/fantasy/team")]
    [InlineData("/fantasy/transfers")]
    [InlineData("/fantasy/squad")]
    public async Task OurOwnTeamIsNotShownToOtherVisitors(string path)
    {
        using var site = new SiteFactory("production", r => StubHandler.Json(r.RequestUri!.AbsolutePath.EndsWith("am_admin") ? "false" : """{"ok":true}"""));
        var ask = new HttpRequestMessage(HttpMethod.Get, $"{path}?entry={FantasyEndpoints.FplEntry}");
        // signed out, the same
        var outside = await (await site.CreateClient().GetAsync($"{path}?entry={FantasyEndpoints.FplEntry}")).Content.ReadAsStringAsync();
        Assert.Contains("own team", outside);
        ask.Headers.Add("Cookie", $"{Sessions.Cookie}={Convert.ToBase64String(JsonSerializer.SerializeToUtf8Bytes(new Session("access-1", "refresh-1", DateTimeOffset.UtcNow.AddHours(1).ToUnixTimeSeconds(), "user-1", "someone@example.com")))}");
        var answer = await (await site.CreateClient().SendAsync(ask)).Content.ReadAsStringAsync();
        Assert.Contains("\"ok\":false", answer);
        Assert.Contains("own team", answer);
    }

    [Fact]
    public void PointsAreReadByPlayer() =>
        Assert.Equal(7, FplHistory.Points(J("""{"elements":[{"id":3,"stats":{"total_points":7}},{"id":4,"stats":{}}]}"""))[3]);
}
