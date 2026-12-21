using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Tests;

// web/src/lib/menu.test.ts, for the C# site
public class MenuTests
{
    [Theory]
    [InlineData("/", "home")]
    [InlineData("/clubs", "table")]
    [InlineData("/players", "table")]
    [InlineData("/club/42/history", "club")]
    [InlineData("/nation/England", "club")]
    [InlineData("/admin/changes/MC-0007", "changes")]
    [InlineData("/simulation", "home")]
    [InlineData("/record", "record")]
    public void Names_the_section_a_page_belongs_to_for_the_stylesheet(string path, string tab) =>
        Assert.Equal(tab, Menu.TabFor(path));

    [Theory]
    [InlineData(false, false)]
    [InlineData(true, false)]
    [InlineData(false, true)]
    [InlineData(true, true)]
    public void Groups_the_menu_for_each_visitor(bool owner, bool admin)
    {
        var groups = Menu.For(owner, admin).ToArray();
        string[] labels = ["", "Ratings", "Fantasy", "Stats", "Games"];
        Assert.Equal(admin ? labels.Append("Results") : labels, groups.Select(g => g.Label));
        Assert.Equal(["/matches", "/predicted-lineups", "/club-planner"], groups[0].Sections.Select(s => s.Path));
        Assert.Equal(["/clubs", "/players", "/leagues", "/nations", "/managers"], groups[1].Sections.Select(s => s.Path));
        string[] fantasy = owner || admin ? ["/fantasy-points", "/efl-fantasy", "/transfer-planner"]
            : ["/fantasy-points", "/transfer-planner"];
        Assert.Equal(fantasy, groups[2].Sections.Select(s => s.Path));
        string[] stats = owner || admin ? ["/stats", "/lineups", "/fantasy-record"] : ["/stats", "/lineups"];
        Assert.Equal(stats, groups[3].Sections.Select(s => s.Path));
        Assert.Equal("/beat-the-model", Assert.Single(groups[4].Sections).Path);
        if (admin) Assert.Equal("/admin/changes", Assert.Single(groups[5].Sections).Path);
        else Assert.DoesNotContain(groups.SelectMany(g => g.Sections), s => s.Path.StartsWith("/admin"));
    }

    [Fact]
    public void Keeps_the_prediction_record_out_of_the_menu() =>
        Assert.DoesNotContain(Menu.For(owner: true, admin: true).SelectMany(g => g.Sections), s => s.Path == "/record");

    [Fact]
    public void Links_every_kind_of_page()
    {
        Assert.Equal("/club/42", Menu.PageHref("club", "42"));
        Assert.Equal("/nation/C%C3%B4te%20d'Ivoire", Menu.PageHref("nation", "Côte d'Ivoire"));
    }

    [Theory]
    [InlineData("/index.html", "/")]
    [InlineData("/terms.html", "/terms")]
    [InlineData("/methodology.html", "/methodology")]
    [InlineData("/privacy.html", "/privacy")]
    [InlineData("/terms", null)]
    [InlineData("/other.html", null)]
    public void Sends_the_old_sites_files_to_the_same_page(string path, string? to) => Assert.Equal(to, Menu.OldFile(path));
}
