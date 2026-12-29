using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Tests;

public class ScoreTests
{
    [Theory]
    [InlineData(1150, "92.0")]
    [InlineData(1235, "98.8")]     // the highest attack when the scale was set
    [InlineData(297, "23.8")]
    [InlineData(1400, "99.9")]     // never past the top
    [InlineData(-10, "0.0")]
    public void A_clubs_strength_reads_as_a_score_out_of_100(double rating, string shown) => Assert.Equal(shown, Score.Text(rating));

    [Fact]
    public void A_nations_has_its_own_scale() => Assert.Equal("93.6", Score.Text(1404, Score.Nation));

    [Fact]
    public void A_change_adds_up_between_the_two_scores_shown()
    {
        Assert.Equal("+0.1", Score.Signed(Score.Change(1000.6, 1000.7)));      // 80.0 and 80.1
        Assert.Equal("−0.5", Score.Signed(Score.Step(1000, -6)));              // 80.5 before, 80.0 after
        Assert.Equal("0", Score.Signed(Score.Change(1000, 1000.1)));
    }
}
