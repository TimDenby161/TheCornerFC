using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Tests;

// The manager ranking's own logic (Site/Managers.cs); the page itself is in ListPageTests
public class ManagersTests
{
    static ManagersDoc.Manager Manager(double? leagueChange, string? from = null) =>
        new("A. Manager", 42, 39, "2024-07-01", from, 40, 20, 10, 10, 1000.4, 989.6, -10.8, leagueChange, -10.8 - (leagueChange ?? 0));

    [Fact]
    public void The_hover_says_what_the_figure_is_made_of()
    {
        Assert.Equal("In charge since Jul 2024 · 20W 10D 10L in 40 matches · Club strength 1000 → 990 (−11) · Rest of the league −5",
            Managers.Tip(Manager(-5)));
        Assert.Equal("In charge since Jul 2024 · 20W 10D 10L in 40 matches · Club strength 1000 → 990 (−11)", Managers.Tip(Manager(null)));
        Assert.EndsWith(" · Measured from Aug 2021, once the club's rating had settled", Managers.Tip(Manager(0, "2021-08-14")));
    }

    [Theory]
    [InlineData("2024-07-01", "Jul 2024")]
    [InlineData("2019-12-20", "Dec 2019")]
    [InlineData("", "")]
    [InlineData("2024-13-01", "2024-13-01")]
    public void Months_are_short(string day, string shown) => Assert.Equal(shown, Managers.ShortMonth(day));
}
