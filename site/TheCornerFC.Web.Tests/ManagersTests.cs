using TheCornerFC.Web.Site;
using TheCornerFC.Web.Data;

namespace TheCornerFC.Web.Tests;

// The manager ranking's own logic (Site/Managers.cs); the page itself is in ListPageTests
public class ManagersTests
{
    static ManagersDoc.Manager Manager(double? leagueChange, string? from = null) =>
        new(7, "A. Manager", 42, 39, "2024-07-01", from, 40, 20, 10, 10, 1000.4, 989.6, -10.8, leagueChange, -10.8 - (leagueChange ?? 0),
            null, null, 0, []);

    [Fact]
    public void The_hover_says_what_the_figure_is_made_of()
    {
        Assert.Equal("In charge since Jul 2024 · 20W 10D 10L in 40 matches · Club strength 80.0 → 79.2 (−0.8) · Clubs that started at its level −0.4 · Club +/- −0.5",
            Managers.Tip(Manager(-5)));
        Assert.Equal("In charge since Jul 2024 · 20W 10D 10L in 40 matches · Club strength 80.0 → 79.2 (−0.8)", Managers.Tip(Manager(null)));
        Assert.EndsWith(" · Measured from Aug 2021, once the club's rating had settled", Managers.Tip(Manager(0, "2021-08-14")));
    }

    [Fact]
    public void A_move_too_small_to_show_reads_as_none()
    {
        var m = Manager(null) with { Start = 1030.1, Now = 1030, Change = -0.1 };
        Assert.Contains("82.4 → 82.4 (0)", Managers.Tip(m));
    }

    [Fact]
    public void A_new_manager_has_no_club_strength_in_his_hover_and_a_rated_one_has_his_career()
    {
        var m = Manager(null) with { Start = null, Now = null, Change = null, Matches = 4, W = 2, D = 1, L = 1 };
        Assert.Equal("In charge since Jul 2024 · 2W 1D 1L in 4 matches", Managers.Tip(m));
        var spells = new List<ManagersDoc.Spell> { new(1, "A", "2020-01-01", "2022-01-01", 80, 1000, 10, 1005), new(2, "B", "2010-01-01", "2012-01-01", null, null, null, null) };
        Assert.EndsWith(" · Career: 80 rated matches at 1 club, average club strength 80.0, +0.8 added to his clubs in all",
            Managers.Tip(Manager(null) with { Rating = 1005, Level = 1000, RatedMatches = 80, Spells = spells }));
    }

    [Fact]
    public void A_doc_from_before_career_ratings_still_reads_and_sorts_by_the_current_club()
    {
        var doc = System.Text.Json.JsonSerializer.Deserialize<ManagersDoc>("""
            {"fields":["coach","name","team","league","since","from","matches","w","d","l","start","now","change","league_change","adjusted"],
             "managers":[[1,"Low",42,39,"2024-07-01",null,40,1,1,1,1000,990,-10,0,-10],[2,"High",43,39,"2024-07-01",null,40,1,1,1,1000,1050,50,0,50]],
             "min_matches":20}
            """, Database.Json)!;
        var m = doc.Managers().First();
        Assert.Null(m.Rating);
        Assert.Empty(m.Spells);
        Assert.Equal(["High", "Low"], Managers.Rows(doc, new SiteDoc("", [], [], null, null), null, "rating").Select(r => r.Name));
    }

    [Fact]
    public void A_manager_has_his_nationality_flag_and_none_where_it_is_unknown()
    {
        var doc = System.Text.Json.JsonSerializer.Deserialize<ManagersDoc>("""
            {"fields":["coach","name","team","league","since","from","matches","w","d","l","start","now","change","league_change","adjusted","nation"],
             "managers":[[1,"Eng",42,39,"2024-07-01",null,40,1,1,1,1000,990,-10,0,-10,"England"],[999999,"None",43,39,"2024-07-01",null,40,1,1,1,1000,1050,50,0,50,null],
                         [3,"Bih",44,39,"2024-07-01",null,40,1,1,1,1000,1000,0,0,0,"Bosnia-and-Herzegovina"]],
             "min_matches":20}
            """, Database.Json)!;
        var rows = Managers.Rows(doc, new SiteDoc("", [], [], null, null), null, "rating").ToDictionary(r => r.Name);
        Assert.Equal(("England", "gb-eng"), (rows["Eng"].Nation, rows["Eng"].NationFlag));
        Assert.Null(rows["None"].NationFlag);
        Assert.Equal("Bosnia and Herzegovina", rows["Bih"].Nation);
        Assert.NotNull(rows["Bih"].NationFlag);
    }

    [Fact]
    public void A_manager_the_feed_gives_no_nationality_has_the_one_kept_here_and_the_feed_comes_first()
    {
        var doc = System.Text.Json.JsonSerializer.Deserialize<ManagersDoc>("""
            {"fields":["coach","name","team","league","since","from","matches","w","d","l","start","now","change","league_change","adjusted","nation"],
             "managers":[[5832,"Kept",42,39,"2024-07-01",null,40,1,1,1,1000,990,-10,0,-10,null],[13,"Feed",43,39,"2024-07-01",null,40,1,1,1,1000,1050,50,0,50,"Italy"]],
             "min_matches":20}
            """, Database.Json)!;
        var rows = Managers.Rows(doc, new SiteDoc("", [], [], null, null), null, "rating").ToDictionary(r => r.Name);
        Assert.Equal(("Spain", "es"), (rows["Kept"].Nation, rows["Kept"].NationFlag));
        Assert.Equal("Italy", rows["Feed"].Nation);
    }

    [Fact]
    public void Every_nationality_kept_here_has_a_flag()
    {
        using var s = typeof(Managers).Assembly.GetManifestResourceStream("managerNations.json")!;
        var nations = System.Text.Json.JsonDocument.Parse(s).RootElement.EnumerateArray().Select(m => m.GetProperty("nation").GetString()!).ToList();
        Assert.NotEmpty(nations);
        Assert.All(nations, n => Assert.True(Names.FlagCodes.ContainsKey(n), n));
    }

    [Theory]
    [InlineData("abd1f5", "f7f7f7", "abd1f5", "111111")]    // too alike: black initials
    [InlineData("ffffff", "ffffff", "ffffff", "111111")]
    [InlineData("e41e2c", "ffffff", "e41e2c", "ffffff")]    // reads: left alone
    [InlineData("ff0000", "ffffff", null, "ffffff")]        // a near miss keeps its white on a deeper red
    [InlineData("ffffff", "ff0000", "ffffff", null)]
    [InlineData("4596d9", "ffffff", null, "ffffff")]
    [InlineData("777777", "777777", null, null)]
    public void A_chips_initials_always_read_on_its_shirt(string shirt, string number, string? shirtNow, string? numberNow)
    {
        var pair = KitsDoc.Readable(shirt, number);
        Assert.True(KitsDoc.Contrast(pair[0], pair[1]) >= 4.5);
        if (shirtNow is not null) Assert.Equal(shirtNow, pair[0]);
        if (numberNow is not null) Assert.Equal(numberNow, pair[1]);
    }

    [Fact]
    public void A_club_chip_takes_its_kit_colours_and_a_readable_number_where_none_is_given()
    {
        var doc = new ManagersDoc([], [], 20, new() { ["1"] = ["c8102e", "ffffff"], ["2"] = ["ffffff", null], ["3"] = ["1b458f", "bad"], ["4"] = ["nope", "ffffff"] });
        Assert.Equal(["c8102e", "ffffff"], doc.Kit(1)!);
        Assert.Equal(["ffffff", "111111"], doc.Kit(2)!);
        Assert.Equal(["1b458f", "ffffff"], doc.Kit(3)!);
        Assert.Null(doc.Kit(4));
        Assert.Null(doc.Kit(5));
        var chip = Markup.Crest(1, "Liverpool", kit: doc.Kit(1)).ToString();
        Assert.Contains("class=\"club-logo shirt\"", chip);
        Assert.Contains("fill=\"#56605a\"", Markup.Crest(5, "Other").ToString());   // no colours known: a plain shirt, not a badge
        Assert.Contains("crest crest-h", Markup.Crest(39, "Premier League", league: true).ToString());                // a competition keeps its initials
    }

    [Fact]
    public void Career_gain_adds_up_every_spell_with_a_move_however_short()
    {
        var spells = new List<ManagersDoc.Spell>
        {
            new(1, "A", "2024-01-01", null, 60, 1000, 40, 1020),
            new(2, "B", "2021-01-01", "2023-06-01", 90, 900, -15, 892.5),
            new(3, "C", "2020-01-01", "2020-12-01", 10, null, 300, null),    // too short to rate: still counted
            new(4, "D", "2019-01-01", "2019-06-01", null, null, null, null), // no move at all: left out
        };
        Assert.Equal(26, Managers.Gain(Manager(null) with { Spells = spells }));   // +3.2, −1.2 and +24.0
        Assert.Null(Managers.Gain(Manager(null)));
    }

    [Fact]
    public void One_club_reads_the_same_in_club_and_career()
    {
        // Arteta: the publisher writes his Arsenal spell's lift as adjusted; both columns round it alike
        var m = Manager(-68.4) with { Adjusted = 38.6, Spells = [new(42, "Arsenal", "2019-12-20", null, 350, 1090, 38.6, 1120)] };
        Assert.Equal(3.1, Managers.Gain(m)!.Value, 6);
        Assert.Equal(3.1, Managers.ClubGain(m)!.Value, 6);
    }

    [Theory]
    [InlineData("2024-07-01", "Jul 2024")]
    [InlineData("2019-12-20", "Dec 2019")]
    [InlineData("", "")]
    [InlineData("2024-13-01", "2024-13-01")]
    public void Months_are_short(string day, string shown) => Assert.Equal(shown, Managers.ShortMonth(day));
}
