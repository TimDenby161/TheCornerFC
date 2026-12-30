using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Tests;

// The large figure over Stats is always a true one and says what it is of, and the pictures on the
// stats pages show what the figures say
public class StatsViewTests
{
    static StatsDoc.Stats Stats(string calibration, int live = 100, string more = "") => System.Text.Json.JsonSerializer.Deserialize<StatsDoc.Stats>(
        $$"""{"n":100,"live":{{live}},"correct":0.52,"home_rate":0.44,"exact":0.11,"calibration":{{calibration}}{{more}}}""", Database.Json)!;
    static int Count(string s, string part) => s.Split(part).Length - 1;

    [Fact]
    public void Stats_lead_with_the_strongest_calls_and_say_the_bar()
    {
        var top = StatsView.TopOf(Stats("[[200,0.3,0.3],[30,0.74,0.8],[10,0.84,0.9]]"), "30 days")!;
        Assert.Equal(("33 of 40", 33, 40), (top.Figure, top.On, top.Of));   // 30 x 0.8 + 10 x 0.9: too few at 80%, so 70%
        Assert.Contains("a 70% chance", top.Marked);
        Assert.Null(top.More);                                             // every one saved before kick-off
        var surer = StatsView.TopOf(Stats("[[30,0.74,0.8],[40,0.84,0.9]]"), "30 days")!;
        Assert.Equal("36 of 40", surer.Figure);
        Assert.Contains("an 80% chance", surer.Marked);
        // more than fit: the real count in words, the dots out of a hundred
        var many = StatsView.TopOf(Stats("[[400,0.84,0.9]]"), "12 months")!;
        Assert.Equal(("360 of 400", 90, 100), (many.Figure, many.On, many.Of));
        Assert.Contains("Out of every 100 teams", many.Marked);
    }

    [Fact]
    public void Too_few_strong_calls_leave_every_match_leading_and_reconstructed_ones_are_named()
    {
        var top = StatsView.TopOf(Stats("[[12,0.74,1.0]]", live: 0), "7 days")!;
        Assert.Equal("52%", top.Figure);
        Assert.Contains("0 of these 100 matches were saved before kick-off", top.More);
        Assert.Null(StatsView.TopOf(null, "7 days"));
    }

    [Fact]
    public void What_we_say_beside_what_happens_leaves_out_bands_with_too_few_calls()
    {
        const string bands = "[[50,0.05,0.05],[50,0.15,0.1],[50,0.26,0.25],[50,0.35,0.3],[50,0.45,0.44],[50,0.55,0.5],[50,0.65,0.66],[50,0.75,0.77],[50,0.83,0.94],[2,0.93,1]]";
        var (rows, note) = StatsView.SaidOf(Stats(bands))!.Value;
        Assert.Equal([(83, 94), (75, 77), (65, 66), (45, 44), (26, 25)], rows.Select(r => (r.Say, r.Does)));
        Assert.Contains("even more often than we say", note);
        Assert.Null(StatsView.SaidOf(Stats("[[2,0.05,0.05]]")));
    }

    [Theory]
    [InlineData(1500, 0.50, 0.52, "The bookmakers are still about 2 matches in 100 better.")]
    [InlineData(1500, 0.51, 0.50, "We’re about 1 match in 100 better.")]
    [InlineData(1500, 0.50, 0.50, "We’re level with the bookmakers.")]
    [InlineData(1500, 0.5355, 0.5442, "The bookmakers are still slightly better.")]   // both shown as 54
    [InlineData(40, 0.60, 0.50, "too early to say")]
    public void The_bookmakers_are_compared_plainly_and_never_on_a_few_matches(int n, double us, double them, string says)
    {
        var (boxes, note) = StatsView.HundredOf(Stats("[]") with { Market = new(n, 1, 1, us, them) });
        Assert.Equal(["Always saying home", "Our model", "Bookmakers"], boxes.Select(b => b.Name));
        Assert.Contains(says, note);
        Assert.Equal(2, StatsView.HundredOf(Stats("[]")).Boxes.Count);      // no odds: no bookmakers
    }

    [Fact]
    public void Months_are_a_line_with_the_best_and_the_latest_marked()
    {
        static StatsDoc.Month M(string key, double v, int n = 100) => new(key, n, v, 1, 0.6, null);
        var svg = StatsView.MonthLine([M("2026-08", .9, 3), M("2026-09", .5), M("2026-10", .56), M("2026-11", .54), M("2026-12", .51)], .44)!.ToString()!;
        Assert.Contains("Best 56%", svg);
        Assert.Contains("Now 51%", svg);
        Assert.Contains("Always saying home, 44%", svg);
        Assert.DoesNotContain("90%", svg);                                  // three matches aren't a month
        Assert.Null(StatsView.MonthLine([M("2026-12", .5)], .44));
    }

    [Fact]
    public void Shirts_and_dots_fill_as_far_as_the_figure()
    {
        var eleven = StatsView.Shirts(8.9, 11).ToString()!;
        Assert.Equal((11, 9), (Count(eleven, "class=\"edge\""), Count(eleven, "class=\"on\"")));
        Assert.Contains("H90V20H0Z", StatsView.Dots(.19, 10).ToString());    // one row of ten, then nine
        var marks = StatsView.Marks([true, false, true], 20, "2 of 3").ToString()!;
        Assert.Equal((2, 1), (Count(marks, "class=\"on\""), Count(marks, "class=\"no\"")));
    }

    [Fact]
    public void Line_ups_are_a_square_each_until_there_are_too_many_then_out_of_a_hundred()
    {
        int[] few = [0, 0, 0, 0, 0, 0, 1, 0, 1, 0, 2, 1];
        Assert.Equal([11, 10, 10, 8, 6], StatsView.WallOf(few));
        var many = StatsView.WallOf([0, 0, 0, 0, 0, 0, 100, 0, 100, 0, 100, 0]);
        Assert.Equal(100, many.Count);
        Assert.Equal([10, 8, 6], many.Distinct());
    }

    [Theory]
    [InlineData(.766, "About 3 in 4")]
    [InlineData(.807, "4 in 5")]
    [InlineData(.943, "19 in 20")]
    [InlineData(.99, "Nearly all")]
    [InlineData(.12, "12 in 100")]
    public void A_share_is_said_as_people_say_it(double share, string words) => Assert.Equal(words, StatsView.InWords(share));

    [Fact]
    public void The_match_shown_is_the_latest_in_the_biggest_competition()
    {
        static LineupRecord.Row R(int team, int opp, bool home, int league) => new("2026-12-29", team, opp, home, league, 9, []);
        var found = StatsView.Latest([R(1, 2, false, 42), R(2, 1, true, 42), R(3, 4, false, 39), R(4, 3, true, 39)])!.Value;
        Assert.Equal((4, 3), (found.Home.Team, found.Away.Team));
        Assert.Null(StatsView.Latest([R(1, 2, true, 39)]));                 // half a match
    }

    [Fact]
    public void Best_calls_are_away_wins_and_worst_are_the_surest_misses()
    {
        static PredictionRecord.Row Row(int id, int league, double[] p, int outcome) => new(id, DateTimeOffset.UnixEpoch, league, id == 1 ? 42 : 900, 901, p, null, 1, 1, 1, 1, outcome,
            PredictionRecord.Called(p) == outcome, 1, DateTimeOffset.UnixEpoch, "", "");
        List<PredictionRecord.Row> rows = [Row(1, 39, [.6, .2, .2], 0), Row(2, 40, [.2, .2, .6], 2), Row(3, 40, [.7, .2, .1], 1), Row(4, 40, [.1, .2, .7], 2), Row(5, 40, [.5, .3, .2], 2)];
        Assert.Equal([4, 2], StatsView.Best(rows).Select(r => r.Fixture));
        Assert.Equal([3, 5], StatsView.Worst(rows).Select(r => r.Fixture));
        Assert.Equal([1], StatsView.BigGames(rows).Select(r => r.Fixture));
    }
}
