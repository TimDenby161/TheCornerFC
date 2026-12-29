using System.Text.Json;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Tests;

// Predicted line-ups (/predicted-lineups, T-134): the round for everyone, the elevens for subscribers
// only, asked with their own sign-in and never kept for anyone else
public class PredictedLineupsTests
{
    static readonly DateTimeOffset Now = DateTimeOffset.Parse("2026-12-08T10:00:00Z");
    static readonly string[] Fields = ["fixture", "kickoff", "league", "team", "opponent", "home", "correct"];
    static JsonElement[] Row(int fixture, string kickoff, int league, int team, int correct) =>
        JsonSerializer.SerializeToElement(new object[] { fixture, kickoff, league, team, 1, 1, correct }).EnumerateArray().ToArray();

    [Theory]
    [InlineData("[1,\"Keeper\",\"GK\",66,0.888]", 89)]
    [InlineData("[1,\"Keeper\",\"GK\",66,0]", 0)]
    [InlineData("[1,\"Keeper\",\"GK\",66,null]", null)]
    [InlineData("[1,\"Keeper\",\"GK\",66]", null)]
    public void Start_chance_survives_the_slot_rank_lookup(string json, int? expected)
    {
        var row = Lineups.ReadRow(JsonSerializer.Deserialize<JsonElement[]>(json)!);
        var result = Lineups.WithSlotRank([row], new Dictionary<int, TheCornerFC.Web.Data.Player>()).Single();
        Assert.Equal(expected, result.StartPct is { } pct ? Js.RoundInt(pct) : (int?)null);
    }

    [Fact]
    public void The_record_is_every_Premier_League_line_up_of_the_last_week_none_picked_out_or_30_days_after_a_quiet_one()
    {
        var d = new LiveDoc(Fields, [
            Row(1, "2026-12-06T15:00:00Z", 39, 40, 10), Row(1, "2026-12-06T15:00:00Z", 39, 41, 7),
            Row(2, "2026-11-20T15:00:00Z", 39, 42, 9),
            Row(3, "2026-12-06T15:00:00Z", 140, 43, 11),   // another league: not counted
            Row(4, "2026-10-01T15:00:00Z", 39, 44, 11),   // too long ago
        ]);
        var r = PredictedLineups.Record(d, Now)!;
        Assert.Equal(3, r.LineUps);
        Assert.Equal("8.7", r.Average);
        Assert.Equal(2, r.NineOrMore);
        Assert.Equal(30, r.Days);                          // two in the week: too few to stand alone
        var full = Enumerable.Range(0, 5).SelectMany(i => new[] { Row(10 + i, Now.AddDays(-2).ToString("yyyy-MM-ddTHH:mm:ssZ"), 39, 50 + i, 9), Row(10 + i, Now.AddDays(-2).ToString("yyyy-MM-ddTHH:mm:ssZ"), 39, 60 + i, 10) });
        var week = PredictedLineups.Record(new LiveDoc(Fields, [.. full, Row(2, Now.AddDays(-12).ToString("yyyy-MM-ddTHH:mm:ssZ"), 39, 42, 1)]), Now)!;
        Assert.Equal((10, "9.5", 7), (week.LineUps, week.Average, week.Days));
        Assert.Null(PredictedLineups.Record(new LiveDoc(Fields, []), Now));
        Assert.Null(PredictedLineups.Record(null, Now));
    }

    static JsonElement[] Side(int fixture, string kickoff, int team, int opponent, int home, int correct) =>
        JsonSerializer.SerializeToElement(new object[] { fixture, kickoff, 39, team, opponent, home, correct }).EnumerateArray().ToArray();

    [Fact]
    public void The_last_round_totals_its_matches_starters_and_lists_each_match()
    {
        var d = new LiveDoc(Fields, [
            Side(7, "2026-12-06T17:30:00Z", 40, 41, 1, 9), Side(7, "2026-12-06T17:30:00Z", 41, 40, 0, 8),
            Side(6, "2026-12-06T15:00:00Z", 42, 43, 1, 11),                    // the away side has no row: not counted
            Side(5, "2026-11-29T15:00:00Z", 44, 45, 1, 3), Side(5, "2026-11-29T15:00:00Z", 45, 44, 0, 3),   // another round
        ]);
        var site = new TheCornerFC.Web.Data.SiteDoc("", [], [], null, null);
        var r = PredictedLineups.Last(d, site, [6, 7], 15, Now)!;
        Assert.Equal(15, r.Round);
        Assert.Equal((28, 33, "85%"), (r.Correct, r.Of, r.Percent));
        Assert.Equal([6, 7], r.Matches.Select(m => m.Fixture));
        Assert.Equal((42, 11, 43, (int?)null), (r.Matches[0].Home.Team, r.Matches[0].Home.Correct, r.Matches[0].Away.Team, r.Matches[0].Away.Correct));
        // no round in the window: the ten fixtures last scored, without a round number
        var f = PredictedLineups.Last(d, site, [], 15, Now)!;
        Assert.Null(f.Round);
        Assert.Equal(3, f.Matches.Count);
        Assert.Null(PredictedLineups.Last(null, site, [6], 15, Now));
    }

    [Fact]
    public void A_locked_answer_gives_no_eleven()
    {
        var xi = new Dictionary<string, JsonElement[][]> { ["40"] = [JsonSerializer.SerializeToElement(new object[] { 7, "Saka", "RW", 88.1 }).EnumerateArray().ToArray()] };
        Assert.Null(PredictedLineups.XiOf(new(true, xi), 40));
        Assert.Null(PredictedLineups.XiOf(new(false, xi), 41));
        Assert.Equal("Saka", PredictedLineups.XiOf(new(false, xi), 40)!.Single().Name);
    }

    static readonly Dictionary<string, string> Pay = new()
    {
        ["STRIPE_SECRET_KEY"] = "sk_test_1", ["STRIPE_WEBHOOK_SECRET"] = "whsec_test", ["STRIPE_PRICE_MONTHLY"] = "price_m",
        ["STRIPE_PRICE_YEARLY"] = "price_y", ["SUPABASE_SERVICE_KEY"] = "service",
        ["STRIPE_PRICE_FOUNDER_MONTHLY"] = "price_fm", ["STRIPE_PRICE_FOUNDER_YEARLY"] = "price_fy",
    };
    static Data.Match M(int id, string kickoff, string status) => new(id, kickoff, BeatTheModel.League, "Regular Season - 15", 40 + id, 60 + id, status,
        null, null, null, null, null, null, null, null, null, null, null, null, null, null, null, null, null, null, null, null, null, null, null, null, null, null, []);
    static string Fn(HttpRequestMessage r) => r.RequestUri!.AbsolutePath.Replace("/rest/v1/rpc/", "");
    // played: how many of the round's six matches have finished (yesterday), their elevens that
    // started and the ones predicted before the team sheet in the answer
    // inPlay: how many after those have kicked off and aren't finished
    static SiteFactory Make(bool subscriber, int played = 0, int inPlay = 0, int? free = null)
    {
        var day = DateTimeOffset.UtcNow.AddDays(2).ToString("yyyy-MM-dd");
        var past = DateTimeOffset.UtcNow.AddDays(-1).ToString("yyyy-MM-dd");
        var now = DateTimeOffset.UtcNow.AddMinutes(-30).ToString("yyyy-MM-ddTHH:mm:ss");
        var rows = string.Join(",", Enumerable.Range(0, 6).Select(i => i < played
            ? $$"""[{{100 + i}},"{{past}}T15:00:00+00:00",39,"Regular Season - 15",40,50,"FT",2,1,0.61]"""
            : i < played + inPlay ? $$"""[{{100 + i}},"{{now}}+00:00",39,"Regular Season - 15",40,50,"1H",0,0,0.61]"""
            : $$"""[{{100 + i}},"{{day}}T15:00:00+00:00",39,"Regular Season - 15",40,50,"NS",null,null,0.61]"""));
        return new SiteFactory("staging", r => Fn(r) switch
        {
            "site_matches" => StubHandler.Json("""{"matches":[""" + rows + """],"reasons":{}}"""),
            "site_doc" when r.RequestUri!.Query.Contains("p_key=site") => StubHandler.Json("""{"generated_at":"","competitions":{},"teams":{"40":"Arsenal","50":"Chelsea"},"match_fields":["id","kickoff","league","round","home","away","status","hg","ag","p_home"],"player_fields":["id","name","position","rank","team","position_ranks"]}"""),
            // each player's season Ability, and in each position group
            "site_players" => StubHandler.Json("""{"total":3,"rows":[[7,"Bukayo Saka","RW",70.0,40,{"W":71.6}],[11,"Pedro Neto","AM",77.0,50,{"AM":77.4}],[9,"Cole Palmer","AM",91.0,50,{"AM":92.6}]]}"""),
            "site_doc" when r.RequestUri!.Query.Contains("p_key=rankings") => StubHandler.Json("""{"fields":["team"],"rankings":[]}"""),
            "my_subscription" => StubHandler.Json($$"""{"paywall":true,"signed_in":true,"subscriber":{{(subscriber ? "true" : "false")}},"status":null,"plan":null,"renews_at":null,"ends":false}"""),
            "site_free_xi" when free is not null => StubHandler.Json($$"""{"fixture":{{free}}}"""),
            "site_lineups" when played > 0 => StubHandler.Json("""{"id":100,"locked":false,"xi":{"40":[[7,"Bukayo Saka","RW",88.1]],"50":[[9,"Cole Palmer","AM",90.2]]},"actual":{"40":[[7,"Bukayo Saka","RW",88.1]],"50":[[11,"Pedro Neto","AM",80.4]]},"prematch":{"40":[[7,"Bukayo Saka","RW",88.1]],"50":[[9,"Cole Palmer","AM",90.2]]}}"""),
            "site_lineups" => StubHandler.Json("""{"id":100,"locked":false,"xi":{"40":[[7,"Bukayo Saka","RW",88.1]],"50":[[9,"Cole Palmer","AM",90.2]]}}"""),
            _ => StubHandler.Json("null"),
        }, Pay);
    }
    static string Cookie() =>
        $"{Sessions.Cookie}={Convert.ToBase64String(JsonSerializer.SerializeToUtf8Bytes(new Session("access-1", "refresh-1", DateTimeOffset.UtcNow.AddHours(1).ToUnixTimeSeconds(), "user-1", "fan@example.com")))}";
    static async Task<(HttpResponseMessage R, string Page)> Get(SiteFactory site, bool signedIn, string query = "")
    {
        var client = site.CreateClient(new() { BaseAddress = new Uri("https://staging.thecornerfc.com"), HandleCookies = false });
        var m = new HttpRequestMessage(HttpMethod.Get, "/predicted-lineups" + query);
        if (signedIn) m.Headers.Add("Cookie", Cookie());
        var r = await client.SendAsync(m);
        return (r, await r.Content.ReadAsStringAsync());
    }

    [Fact]
    public async Task Signed_out_the_round_is_shown_locked_with_the_trial_and_no_eleven_is_asked_for()
    {
        using var site = Make(subscriber: false);
        var (r, page) = await Get(site, signedIn: false);
        Assert.Equal(System.Net.HttpStatusCode.OK, r.StatusCode);
        Assert.Contains("Premier League round 15", page);
        Assert.Contains("Arsenal <i>v</i> Chelsea", page);
        Assert.Contains("Unlock every XI: 7 days free", page);
        Assert.Contains(TheCornerFC.Web.Pages.AccountModel.TrialButton, page);
        Assert.DoesNotContain("Bukayo Saka", page);
        Assert.DoesNotContain(site.Handler.Sent, x => Fn(x) == "site_lineups" && x.Headers.Authorization?.Parameter == "access-1");
        Assert.Equal("public, max-age=60", r.Headers.CacheControl!.ToString());
    }

    // One match a round is free to everyone (owner, 2026-12-22): the one site_free_xi names, its
    // elevens from the shared answer, tagged; the rest stay locked with the trial
    [Fact]
    public async Task Signed_out_the_rounds_free_match_is_shown_in_full_and_the_rest_stay_locked()
    {
        using var site = Make(subscriber: false, free: 102);
        var (r, page) = await Get(site, signedIn: false, "?ref=anna&utm_source=x&junk=1");
        Assert.Contains("Free this round", page);
        Assert.Contains("Bukayo Saka", page);
        Assert.Contains("Cole Palmer", page);
        Assert.Contains("Unlock every XI: 7 days free", page);
        // one question for the free match only, shared, with no sign-in
        var asked = Assert.Single(site.Handler.Sent, x => Fn(x) == "site_lineups");
        Assert.NotEqual("access-1", asked.Headers.Authorization?.Parameter);
        Assert.Contains("102", asked.RequestUri!.Query + site.Handler.Bodies.GetValueOrDefault(asked));
        // each player's Ability as his own page has it, not the rank over his last 20 games the answer
        // carries (88.1, 90.2): one more shared question, with no sign-in
        Assert.Contains(">72</span><span class=\"sp-name\">Saka", page);
        Assert.Contains(">93</span><span class=\"sp-name\">Palmer", page);
        Assert.DoesNotContain("88.1", page);
        Assert.DoesNotContain("90.2", page);
        var players = Assert.Single(site.Handler.Sent, x => Fn(x) == "site_players");
        Assert.NotEqual("access-1", players.Headers.Authorization?.Parameter);
        // the subscribe link keeps where the visitor came from, nothing else
        Assert.Contains("href=\"/account?view=subscribe&amp;ref=anna&amp;utm_source=x\"", page);
        Assert.DoesNotContain("junk", page);
        // (a ?ref= visit sets the creator cookie, so this answer isn't shared: CreatorRef)
        Assert.Equal(System.Net.HttpStatusCode.OK, r.StatusCode);
    }

    [Fact]
    public void A_player_whose_Ability_the_visitor_may_not_see_has_no_rank_never_the_one_the_line_up_carries()
    {
        var day = DateTimeOffset.UtcNow;
        var site = new TheCornerFC.Web.Data.SiteDoc("", [], [], null, null);
        var rows = JsonSerializer.Deserialize<Dictionary<string, JsonElement[][]>>("{\"41\":[[7,\"Bukayo Saka\",\"RW\",88.1],[8,\"Locked\",\"ST\",97.5]]}")!;
        TheCornerFC.Web.Data.Player P(int id, double? rank) => new(id, "X", "RW", rank, null, null, null, null, null, rank is null);
        var players = new Dictionary<int, TheCornerFC.Web.Data.Player> { [7] = P(7, 70), [8] = P(8, null) };
        PredictedLineups.MatchXi Round(int days, PredictedLineups.Answer a, Dictionary<int, TheCornerFC.Web.Data.Player> known) =>
            PredictedLineups.Round([M(1, day.AddDays(days).ToString("yyyy-MM-ddTHH:mm:ssZ"), days < 0 ? "FT" : "NS")], site, new Dictionary<int, PredictedLineups.Answer?> { [1] = a }, day, known).Single();
        Assert.Equal([70, null], Round(1, new(false, rows), players).Home.Xi!.Select(r => r.Rank));
        // the round's free match: its answer gives the ones his page keeps for subscribers
        Assert.Equal([70, 90], Round(1, new(false, rows, Ability: new() { ["8"] = 90 }), players).Home.Xi!.Select(r => r.Rank));
        Assert.Equal([null, null], Round(1, new(false, rows), []).Home.Xi!.Select(r => r.Rank));
        Assert.Equal([70, null], Round(-1, new(false, null, rows), players).Home.Started!.Select(r => r.Rank));
        Assert.Equal([7, 8], PredictedLineups.Pids([new(false, rows, rows), null]));
    }

    [Fact]
    public async Task A_free_match_not_in_the_round_unlocks_nothing()
    {
        using var site = Make(subscriber: false, free: 999);
        var (_, page) = await Get(site, signedIn: false);
        Assert.DoesNotContain("Free this round", page);
        Assert.DoesNotContain("Bukayo Saka", page);
        Assert.Null(PredictedLineups.FreeOf(new(5), [], Now));
        Assert.Null(PredictedLineups.FreeOf(null, [], Now));
    }

    [Fact]
    public void The_lock_line_gives_the_last_rounds_real_score()
    {
        var last = new PredictedLineups.LastRound(15, 28, 33, "85%", []);
        Assert.Equal("We got 28 of 33 starters right last round. Unlock every XI: 7 days free", PredictedLineups.Unlock(last));
        Assert.Equal("Unlock every XI: 7 days free", PredictedLineups.Unlock(null));
        Assert.Equal("Unlock every XI: 7 days free", PredictedLineups.Unlock(last with { Correct = 0, Of = 0 }));
    }

    [Fact]
    public async Task A_signed_in_visitor_who_doesnt_subscribe_sees_the_same_lock()
    {
        using var site = Make(subscriber: false);
        var (r, page) = await Get(site, signedIn: true);
        Assert.Contains("Unlock every XI: 7 days free", page);
        Assert.DoesNotContain("Bukayo Saka", page);
        Assert.Contains("no-store", r.Headers.CacheControl!.ToString());
    }

    [Fact]
    public async Task A_subscriber_gets_each_eleven_asked_with_their_own_sign_in()
    {
        using var site = Make(subscriber: true);
        var (r, page) = await Get(site, signedIn: true);
        Assert.Contains("Bukayo Saka", page);
        Assert.Contains("Cole Palmer", page);
        Assert.DoesNotContain("Unlock every XI", page);
        Assert.DoesNotContain("For subscribers", page);
        Assert.DoesNotContain("plx-record", page);
        Assert.DoesNotContain("every-player", page);
        var asked = site.Handler.Sent.Where(x => Fn(x) == "site_lineups").ToList();
        Assert.Equal(6, asked.Count);
        Assert.All(asked, x => Assert.Equal("access-1", x.Headers.Authorization!.Parameter));
        Assert.Contains("no-store", r.Headers.CacheControl!.ToString());
    }

    [Fact]
    public void The_smaller_pitch_has_a_row_for_each_line_keeper_first_every_player_once()
    {
        var xi = new List<Lineups.XiRow> { new(1, "Raya", "GK", 80), new(2, "White", "RB", 80), new(3, "Saliba", "CB", 80), new(4, "Gabriel", "CB", 80),
            new(5, "Calafiori", "LB", 80), new(6, "Rice", "CM", 80), new(7, "Zubimendi", "DM", 80), new(8, "Odegaard", "AM", 80),
            new(9, "Saka", "RW", 80), new(10, "Gyokeres", "ST", 80), new(11, "Martinelli", "LW", 80) };
        var lines = PredictedLineups.Lines(xi);
        Assert.Equal(["Raya"], lines[0].Select(p => p.Name));
        Assert.Equal(Enumerable.Range(1, 11), lines.SelectMany(l => l).Select(p => p.Pid).Order());
        // a 4-3-3: keeper, back four, the three midfielders, the wide forwards with the No. 10, the striker
        Assert.Equal([1, 4, 2, 3, 1], lines.Select(l => l.Count));
        Assert.Equal([3, 4], lines[1].Where(p => p.Role == "CB").Select(p => p.Pid).Order());
    }

    [Fact]
    public async Task A_finished_match_shows_the_elevens_that_started_against_the_prediction_to_everyone()
    {
        using var site = Make(subscriber: false, played: 1);
        var (r, page) = await Get(site, signedIn: false);
        // Saka started and was predicted; Neto started where the model picked Palmer
        Assert.Contains("sp-box sp-hit\" href=\"/player/7\"", page);
        Assert.Contains("sp-box sp-miss\" href=\"/player/11\"", page);
        Assert.Contains("sp-alt sp-pick\" href=\"/player/9\"", page);
        Assert.Contains(">1/1</span>", page);
        // the shared answer, one for the match played, none asked with a sign-in; the matches to come stay locked
        Assert.Single(site.Handler.Sent, x => Fn(x) == "site_lineups");
        Assert.DoesNotContain(site.Handler.Sent, x => Fn(x) == "site_lineups" && x.Headers.Authorization?.Parameter == "access-1");
        Assert.Contains("Unlock every XI: 7 days free", page);
        Assert.Equal("public, max-age=60", r.Headers.CacheControl!.ToString());
    }

    [Fact]
    public async Task A_match_in_play_shows_no_predicted_eleven_or_rank_to_a_visitor_who_hasnt_paid()
    {
        using var site = Make(subscriber: false, inPlay: 1);
        var (_, page) = await Get(site, signedIn: false);
        Assert.DoesNotContain("Bukayo Saka", page);
        Assert.DoesNotContain("sp-pitch", page);
        Assert.Contains("see the team sheets against the prediction", page);
        Assert.DoesNotContain(site.Handler.Sent, x => Fn(x) == "site_lineups");
    }

    [Fact]
    public void A_matchs_pitches_share_their_rows_with_the_strikers_on_the_bottom_one()
    {
        // a side with four lines against one with five: keeper, defence and the next line level, its strikers on the fifth row
        Assert.Equal([1, 2, 3, 5], Enumerable.Range(0, 4).Select(i => PredictedLineups.Slot(i, 4, 5)));
        Assert.Equal([1, 2, 3, 4, 5], Enumerable.Range(0, 5).Select(i => PredictedLineups.Slot(i, 5, 5)));
    }

    [Fact]
    public async Task The_matches_still_to_play_come_before_those_played()
    {
        using var site = Make(subscriber: false, played: 2);
        var (_, page) = await Get(site, signedIn: false);
        var order = System.Text.RegularExpressions.Regex.Matches(page, @"<a href=""/match/(\d+)"">").Select(m => int.Parse(m.Groups[1].Value)).ToList();
        Assert.Equal([102, 103, 104, 105, 100, 101], order);
    }

    [Fact]
    public void A_back_three_draws_its_wing_backs_in_midfield_and_its_wide_midfielders_behind_the_striker()
    {
        // Hull's 3-4-2-1 as the model picks it
        var xi = new List<Lineups.XiRow> { new(1, "Tzolakis", "GK", 70), new(2, "Giles", "LWB", 70), new(3, "Mendy", "CB", 70), new(4, "Egan", "CB", 70),
            new(5, "Ajayi", "CB", 70), new(6, "Coyle", "RWB", 70), new(7, "Stroud", "LM", 70), new(8, "Crooks", "CM", 70),
            new(9, "Slater", "CM", 70), new(10, "Belloumi", "RM", 70), new(11, "McBurnie", "ST", 70) };
        var lines = PredictedLineups.Lines(xi);
        Assert.Equal([1, 3, 4, 2, 1], lines.Select(l => l.Count));
        Assert.Equal(["CB", "CB", "CB"], lines[1].Select(p => p.Role));
        Assert.Equal(["RWB", "CM", "CM", "LWB"], lines[2].Select(p => p.Role));   // keeper at the top: the right side drawn on the left
        Assert.Equal(["RM", "LM"], lines[3].Select(p => p.Role));
        Assert.Equal(["McBurnie"], lines[4].Select(p => p.Name));
    }

    [Fact]
    public void The_round_is_asked_for_from_a_week_back_so_its_Saturday_matches_stay_on_the_Monday()
    {
        var (from, to) = PredictedLineups.Days(DateTimeOffset.Parse("2026-12-14T12:00:00Z"));
        Assert.Equal("2026-12-07T00:00:00Z", from);
        Assert.Equal("2027-01-11T00:00:00Z", to);
        // a round of Saturday, Sunday and Monday, on the Monday: every match of it is listed
        var round = BeatTheModel.PreviewRound([M(1, "2026-12-12T15:00:00Z", "FT"), M(2, "2026-12-12T15:00:00Z", "FT"), M(3, "2026-12-13T14:00:00Z", "FT"),
            M(4, "2026-12-13T16:30:00Z", "FT"), M(5, "2026-12-14T20:00:00Z", "NS")], DateTimeOffset.Parse("2026-12-14T12:00:00Z"));
        Assert.Equal([1, 2, 3, 4, 5], round!.Value.Matches.Select(m => m.Id));
    }

    [Fact]
    public async Task A_finished_match_shows_a_subscriber_each_players_season_Ability_not_the_rank_kept_for_the_match()
    {
        using var site = Make(subscriber: true, played: 1);
        var (_, page) = await Get(site, signedIn: true);
        // the match answer keeps Saka at 88.1 and Neto at 80.4; their pages say 71.6 on the wing and 77.4 at No. 10
        Assert.Contains("rk-" + ClubPage.RankTier(71.6) + "\">72</span><span class=\"sp-name\">Saka", page);
        Assert.Contains(">77</span><span class=\"sp-name\">Neto", page);
        Assert.Contains(">93</span><span class=\"sp-name\">Palmer", page);   // the model's pick under the miss
        Assert.DoesNotContain(">88</span><span class=\"sp-name\">Saka", page);
    }
}
