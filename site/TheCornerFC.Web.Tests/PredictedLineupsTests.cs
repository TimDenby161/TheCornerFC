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

    [Fact]
    public void The_record_is_every_Premier_League_line_up_of_the_last_30_days_none_picked_out()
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
        Assert.Null(PredictedLineups.Record(new LiveDoc(Fields, []), Now));
        Assert.Null(PredictedLineups.Record(null, Now));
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
    static string Fn(HttpRequestMessage r) => r.RequestUri!.AbsolutePath.Replace("/rest/v1/rpc/", "");
    // played: how many of the round's six matches have finished (yesterday), their elevens that
    // started and the ones predicted before the team sheet in the answer
    // inPlay: how many after those have kicked off and aren't finished
    static SiteFactory Make(bool subscriber, int played = 0, int inPlay = 0)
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
            "site_doc" when r.RequestUri!.Query.Contains("p_key=site") => StubHandler.Json("""{"generated_at":"","competitions":{},"teams":{"40":"Arsenal","50":"Chelsea"},"match_fields":["id","kickoff","league","round","home","away","status","hg","ag","p_home"]}"""),
            "site_doc" when r.RequestUri!.Query.Contains("p_key=rankings") => StubHandler.Json("""{"fields":["team"],"rankings":[]}"""),
            "my_subscription" => StubHandler.Json($$"""{"paywall":true,"signed_in":true,"subscriber":{{(subscriber ? "true" : "false")}},"status":null,"plan":null,"renews_at":null,"ends":false}"""),
            "site_lineups" when played > 0 => StubHandler.Json("""{"id":100,"locked":false,"xi":{"40":[[7,"Bukayo Saka","RW",88.1]],"50":[[9,"Cole Palmer","AM",90.2]]},"actual":{"40":[[7,"Bukayo Saka","RW",88.1]],"50":[[11,"Pedro Neto","AM",80.4]]},"prematch":{"40":[[7,"Bukayo Saka","RW",88.1]],"50":[[9,"Cole Palmer","AM",90.2]]}}"""),
            "site_lineups" => StubHandler.Json("""{"id":100,"locked":false,"xi":{"40":[[7,"Bukayo Saka","RW",88.1]],"50":[[9,"Cole Palmer","AM",90.2]]}}"""),
            _ => StubHandler.Json("null"),
        }, Pay);
    }
    static string Cookie() =>
        $"{Sessions.Cookie}={Convert.ToBase64String(JsonSerializer.SerializeToUtf8Bytes(new Session("access-1", "refresh-1", DateTimeOffset.UtcNow.AddHours(1).ToUnixTimeSeconds(), "user-1", "fan@example.com")))}";
    static async Task<(HttpResponseMessage R, string Page)> Get(SiteFactory site, bool signedIn)
    {
        var client = site.CreateClient(new() { BaseAddress = new Uri("https://staging.thecornerfc.com"), HandleCookies = false });
        var m = new HttpRequestMessage(HttpMethod.Get, "/predicted-lineups");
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
        Assert.Contains("Both predicted elevens are for subscribers.", page);
        Assert.Contains(TheCornerFC.Web.Pages.AccountModel.TrialButton, page);
        Assert.DoesNotContain("Bukayo Saka", page);
        Assert.DoesNotContain(site.Handler.Sent, x => Fn(x) == "site_lineups" && x.Headers.Authorization?.Parameter == "access-1");
        Assert.Equal("public, max-age=60", r.Headers.CacheControl!.ToString());
    }

    [Fact]
    public async Task A_signed_in_visitor_who_doesnt_subscribe_sees_the_same_lock()
    {
        using var site = Make(subscriber: false);
        var (r, page) = await Get(site, signedIn: true);
        Assert.Contains("Both predicted elevens are for subscribers.", page);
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
        Assert.DoesNotContain("Both predicted elevens are for subscribers.", page);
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
        Assert.Contains("Both predicted elevens are for subscribers.", page);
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
    public void A_back_three_draws_its_full_backs_in_midfield_and_wingers_without_a_No_10_beside_the_striker()
    {
        // Hull's 3-4-3: keeper, three centre-backs, full-backs either side of the two midfielders, wingers either side of the striker
        var xi = new List<Lineups.XiRow> { new(1, "Keeper", "GK", 70), new(2, "Right", "RB", 70), new(3, "Cb1", "CB", 70), new(4, "Cb2", "CB", 70),
            new(5, "Cb3", "CB", 70), new(6, "Left", "LB", 70), new(7, "Cm1", "CM", 70), new(8, "Cm2", "CM", 70),
            new(9, "Rw", "RW", 70), new(10, "Striker", "ST", 70), new(11, "Lw", "LW", 70) };
        var lines = PredictedLineups.Lines(xi);
        Assert.Equal([1, 3, 4, 3], lines.Select(l => l.Count));
        Assert.Equal(["CB", "CB", "CB"], lines[1].Select(p => p.Role));
        Assert.Equal(["RB", "CM", "CM", "LB"], lines[2].Select(p => p.Role));   // keeper at the top: the right side drawn on the left
        Assert.Equal(["RW", "ST", "LW"], lines[3].Select(p => p.Role));
    }
}
