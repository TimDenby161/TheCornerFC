using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Tests;

// The large figure over a page is always a true one, and says what it is of
public class SayTests
{
    static StatsDoc.Stats Stats(string calibration, int live = 100) => System.Text.Json.JsonSerializer.Deserialize<StatsDoc.Stats>(
        $$"""{"n":100,"live":{{live}},"correct":0.52,"home_rate":0.44,"exact":0.11,"calibration":{{calibration}}}""", Database.Json)!;

    [Fact]
    public void Stats_lead_with_the_strongest_calls_and_say_the_bar_and_every_match_too()
    {
        var say = Say.StatsOf(Stats("[[200,0.3,0.3],[30,0.74,0.8],[10,0.84,0.9]]"))!;
        Assert.Equal("33 of 40", say.Figure);                             // 30 x 0.8 + 10 x 0.9: too few at 80%, so 70%
        Assert.Equal("sure things won", say.What);
        var surer = Say.StatsOf(Stats("[[30,0.74,0.8],[40,0.84,0.9]]"))!;
        Assert.Equal("36 of 40", surer.Figure);
        Assert.Contains("an 80%", surer.Text);
        Assert.Contains("a 70%", say.Text);
        Assert.Equal("52%", say.Nums[0].N);
        Assert.Contains("44%", say.Nums[0].What);                         // what picking the home side would get
        Assert.Contains("saved before kick-off", say.Nums[^1].What);
    }

    [Fact]
    public void Too_few_strong_calls_leave_every_match_leading_and_reconstructed_ones_are_named()
    {
        var say = Say.StatsOf(Stats("[[12,0.74,1.0]]", live: 0))!;
        Assert.Equal("52%", say.Figure);
        Assert.Contains("reconstructed", say.Nums[^1].What);
        Assert.Null(Say.StatsOf(null));
    }

    [Fact]
    public void The_line_up_record_leads_with_its_average_of_eleven()
    {
        var s = new LineupRecord.Summary { N = 4, Correct = 36, Perfect = 1, Counts = [0, 0, 0, 0, 0, 0, 0, 1, 1, 0, 1, 1] };
        var say = Say.RecordOf(s, live: true)!;
        Assert.Equal(("9.0 of 11", 9.0), (say.Figure, say.Eleven));
        Assert.Equal(["1", "50%", "4"], say.Nums.Select(n => n.N));
        Assert.Contains("reconstructed", Say.RecordOf(s, live: false)!.Nums[^1].What);
        Assert.Null(Say.RecordOf(new(), live: true));
    }
}
