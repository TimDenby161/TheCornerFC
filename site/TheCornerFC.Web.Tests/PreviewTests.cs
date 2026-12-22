using System.Text.Json;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Tests;

// Trying Beat the Model before signing up (T-120): the round's fixtures for a signed-out visitor,
// from the public match list, with the model's win chances (as the Matches page shows them) but
// never its most likely score, and nothing about any account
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
    public void Chances_are_whole_percentages_or_nothing()
    {
        Assert.Equal([42, 26, 32], BeatTheModel.Chances(M(1, "2026-12-26T12:30:00Z", "Regular Season - 17") with { PHome = 0.42, PDraw = 0.26, PAway = 0.32 }));
        Assert.Null(BeatTheModel.Chances(M(1, "2026-12-26T12:30:00Z", "Regular Season - 17")));
    }

    [Fact]
    public void The_days_asked_for_are_the_same_all_day_so_visitors_share_one_answer()
    {
        var a = BeatTheModel.PreviewDays(DateTimeOffset.Parse("2026-12-04T00:00:01Z"));
        Assert.Equal(a, BeatTheModel.PreviewDays(DateTimeOffset.Parse("2026-12-04T23:59:59Z")));
        Assert.Equal(("2026-12-03T00:00:00Z", "2027-01-01T00:00:00Z"), a);
    }

    [Fact]
    public async Task A_signed_out_visitor_gets_the_fixtures_and_the_models_chances_but_not_its_score()
    {
        var day = DateTimeOffset.UtcNow.AddDays(2).ToString("yyyy-MM-dd");
        var rows = string.Join(",", Enumerable.Range(0, 6).Select(i =>
            $$"""[{{100 + i}},"{{day}}T15:00:00+00:00",39,"Regular Season - 14",40,50,"NS",null,null,0.613,0.254,0.133,"2-1"]"""));
        using var site = new SiteFactory("production", r => r.RequestUri!.AbsolutePath.Replace("/rest/v1/rpc/", "") switch
        {
            "site_matches" => StubHandler.Json("""{"matches":[""" + rows + """],"reasons":{}}"""),
            "site_doc" => StubHandler.Json("""{"generated_at":"","competitions":{},"teams":{"40":"Liverpool","50":"Manchester City"},"match_fields":["id","kickoff","league","round","home","away","status","hg","ag","p_home","p_draw","p_away","likely"]}"""),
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
        var chances = json.GetProperty("matches")[0].GetProperty("chances");
        Assert.Equal([61, 25, 13], chances.EnumerateArray().Select(x => x.GetInt32()).ToArray());   // the public win chances
        Assert.DoesNotContain("2-1", text);     // never the model's most likely score
        Assert.DoesNotContain("0.613", text);   // whole percentages only
        Assert.Single(site.Handler.Sent, x => x.RequestUri!.AbsolutePath.EndsWith("site_matches"));
        Assert.DoesNotContain(site.Handler.Sent, x => x.RequestUri!.AbsolutePath.Contains("btm_"));
    }
}

// Private leagues (T-121): everything as the visitor, except an invite's name and size
public class BtmLeagueTests
{
    static string Cookie() =>
        $"{Sessions.Cookie}={Convert.ToBase64String(JsonSerializer.SerializeToUtf8Bytes(new Session("access-9", "refresh-9", DateTimeOffset.UtcNow.AddHours(1).ToUnixTimeSeconds(), "user-9", "fan@example.com")))}";
    static string Fn(HttpRequestMessage r) => r.RequestUri!.AbsolutePath.Replace("/rest/v1/rpc/", "");
    static SiteFactory Make() => new("production", r => Fn(r) switch
    {
        "btm_leagues_mine" => StubHandler.Json("""{"ok":true,"leagues":[[1,"Dave's Mates","EDF6A732QZ",3,true]]}"""),
        "btm_league_table" => StubHandler.Json("""{"ok":true,"league":1,"name":"Dave's Mates","code":"EDF6A732QZ","members":1,"top":[]}"""),
        "btm_league_peek" => StubHandler.Json("""{"ok":true,"name":"Dave's Mates","members":3}"""),
        "btm_league_create" => StubHandler.Json("""{"ok":true,"league":2,"code":"ABCD1234XY"}"""),
        "btm_league_join" => StubHandler.Json("""{"ok":true,"league":1,"name":"Dave's Mates"}"""),
        "btm_league_leave" => StubHandler.Json("""{"ok":true}"""),
        "btm_challenge_code" => StubHandler.Json("""{"ok":true,"code":"QWERTY1234"}"""),
        "btm_challenge_peek" => StubHandler.Json("""{"ok":true,"name":"Dave"}"""),
        "btm_challenge_take" => StubHandler.Json("""{"ok":true,"name":"Dave"}"""),
        _ => StubHandler.Json("null"),
    });
    static async Task<HttpResponseMessage> Send(SiteFactory site, HttpMethod method, string path, bool signedIn = true, string? json = null)
    {
        var m = new HttpRequestMessage(method, path);
        if (signedIn) m.Headers.Add("Cookie", Cookie());
        if (json is not null) m.Content = new StringContent(json, System.Text.Encoding.UTF8, "application/json");
        if (method == HttpMethod.Post) m.Headers.Add("Origin", "https://thecornerfc.com");
        return await site.CreateClient(new() { AllowAutoRedirect = false, BaseAddress = new Uri("https://thecornerfc.com"), HandleCookies = false }).SendAsync(m);
    }

    [Fact]
    public async Task Signed_out_a_visitor_sees_only_an_invite_and_the_database_is_asked_nothing_else()
    {
        using var site = Make();
        foreach (var (method, path, body) in new[] { (HttpMethod.Get, "/btm/leagues", (string?)null), (HttpMethod.Get, "/btm/league?id=1", null),
                     (HttpMethod.Post, "/btm/league/create", """{"name":"Mates"}"""), (HttpMethod.Post, "/btm/league/join", """{"code":"EDF6A732QZ"}"""),
                     (HttpMethod.Post, "/btm/league/leave", """{"league":1}""") })
            Assert.Equal(System.Net.HttpStatusCode.Unauthorized, (await Send(site, method, path, signedIn: false, json: body)).StatusCode);
        var peek = await (await Send(site, HttpMethod.Get, "/btm/league/peek?invite=edf6a732qz", signedIn: false)).Content.ReadAsStringAsync();
        Assert.Contains("Mates", peek);
        Assert.Equal(["btm_league_peek"], site.Handler.Sent.Select(Fn).Where(f => f.StartsWith("btm_")).ToArray());
    }

    [Fact]
    public async Task A_bad_invite_code_never_reaches_the_database()
    {
        using var site = Make();
        foreach (var code in new[] { "", "short", "TOOLONG12345", "AB-D123456", "ABCD12345!", "EDF6A732" })
            Assert.Contains("No league has that invite", await (await Send(site, HttpMethod.Get, $"/btm/league/peek?invite={Uri.EscapeDataString(code)}", signedIn: false)).Content.ReadAsStringAsync());
        Assert.Contains("No league has that invite", await (await Send(site, HttpMethod.Post, "/btm/league/join", json: """{"code":"nope"}""")).Content.ReadAsStringAsync());
        Assert.DoesNotContain(site.Handler.Sent, x => Fn(x).StartsWith("btm_league"));
    }

    [Fact]
    public async Task Signed_in_each_call_goes_as_the_visitor_and_is_not_kept()
    {
        using var site = Make();
        var mine = await Send(site, HttpMethod.Get, "/btm/leagues");
        Assert.True(mine.Headers.CacheControl is { Private: true, NoStore: true });
        Assert.Contains("EDF6A732QZ", await mine.Content.ReadAsStringAsync());
        Assert.Contains("\"ok\":true", await (await Send(site, HttpMethod.Get, "/btm/league?id=1&r=14")).Content.ReadAsStringAsync());
        Assert.Contains("ABCD1234XY", await (await Send(site, HttpMethod.Post, "/btm/league/create", json: """{"name":"Mates"}""")).Content.ReadAsStringAsync());
        Assert.Contains("Mates", await (await Send(site, HttpMethod.Post, "/btm/league/join", json: """{"code":" edf6a732qz "}""")).Content.ReadAsStringAsync());
        Assert.Contains("\"ok\":true", await (await Send(site, HttpMethod.Post, "/btm/league/leave", json: """{"league":1}""")).Content.ReadAsStringAsync());
        foreach (var fn in new[] { "btm_leagues_mine", "btm_league_table", "btm_league_create", "btm_league_join", "btm_league_leave" })
            Assert.Equal("Bearer access-9", site.Handler.Sent.Single(x => Fn(x) == fn).Headers.Authorization!.ToString());
        Assert.Equal(400, (int)(await Send(site, HttpMethod.Get, "/btm/league?id=x")).StatusCode);
    }

    // Challenges (T-124): the sender's name is the only part asked signed out; a bad code never
    // reaches the database; the rest goes as the visitor and is never kept
    [Fact]
    public async Task A_challenge_link_shows_who_sent_it_and_taking_it_needs_an_account()
    {
        using var site = Make();
        Assert.Equal(System.Net.HttpStatusCode.Unauthorized, (await Send(site, HttpMethod.Get, "/btm/challenge/code", signedIn: false)).StatusCode);
        Assert.Equal(System.Net.HttpStatusCode.Unauthorized, (await Send(site, HttpMethod.Post, "/btm/challenge/take", signedIn: false, json: """{"code":"QWERTY1234"}""")).StatusCode);
        var peek = await Send(site, HttpMethod.Get, "/btm/challenge/peek?vs=qwerty1234", signedIn: false);
        Assert.True(peek.Headers.CacheControl is { Private: true, NoStore: true });
        Assert.Contains("Dave", await peek.Content.ReadAsStringAsync());
        Assert.Equal(["btm_challenge_peek"], site.Handler.Sent.Select(Fn).Where(f => f.StartsWith("btm_")).ToArray());
        Assert.NotEqual("Bearer access-9", site.Handler.Sent.Single(x => Fn(x) == "btm_challenge_peek").Headers.Authorization?.ToString());
    }

    [Fact]
    public async Task A_challenge_is_taken_and_a_code_given_as_the_visitor()
    {
        using var site = Make();
        foreach (var code in new[] { "", "short", "AB-D123456" })
        {
            Assert.Contains("No challenge has that link", await (await Send(site, HttpMethod.Get, $"/btm/challenge/peek?vs={Uri.EscapeDataString(code)}", signedIn: false)).Content.ReadAsStringAsync());
            Assert.Contains("No challenge has that link", await (await Send(site, HttpMethod.Post, "/btm/challenge/take", json: $"{{\"code\":\"{code}\"}}")).Content.ReadAsStringAsync());
        }
        Assert.DoesNotContain(site.Handler.Sent, x => Fn(x).StartsWith("btm_challenge"));
        var code1 = await Send(site, HttpMethod.Get, "/btm/challenge/code");
        Assert.True(code1.Headers.CacheControl is { Private: true, NoStore: true });
        Assert.Contains("QWERTY1234", await code1.Content.ReadAsStringAsync());
        Assert.Contains("Dave", await (await Send(site, HttpMethod.Post, "/btm/challenge/take", json: """{"code":" qwerty1234 "}""")).Content.ReadAsStringAsync());
        foreach (var fn in new[] { "btm_challenge_code", "btm_challenge_take" })
            Assert.Equal("Bearer access-9", site.Handler.Sent.Single(x => Fn(x) == fn).Headers.Authorization!.ToString());
        Assert.Contains("\"p_code\":\"QWERTY1234\"", site.Handler.Bodies[site.Handler.Sent.Single(x => Fn(x) == "btm_challenge_take")]);
    }

    // The table if your picks come true: the standings sent as numbers only, in rank order, first group
    [Fact]
    public void The_standings_are_sent_as_the_tables_numbers_only()
    {
        static TableRow R(string? g, int rank, int team, int pts) => new(g, rank, team, 10, 3, 1, 6, 12, 15, -3, pts, "WWLDL", "Relegation", 1.2, 1.4, 5);
        var rows = BeatTheModel.StandRows([R(null, 2, 50, 10), R(null, 1, 40, 22)]);
        Assert.Equal([[40, 10, 3, 1, 6, 12, 15, 22], [50, 10, 3, 1, 6, 12, 15, 10]], rows);
        Assert.Single(BeatTheModel.StandRows([R("A", 1, 40, 9), R("B", 1, 50, 9)]));
        Assert.Empty(BeatTheModel.StandRows([]));
    }

    // The leagues in the game (T-136)
    [Fact]
    public void The_league_asked_for_is_one_of_the_four_in_the_game_or_the_Premier_League()
    {
        static int Of(string q) { var c = new Microsoft.AspNetCore.Http.DefaultHttpContext(); c.Request.QueryString = new(q); return BeatTheModel.Comp(c); }
        Assert.Equal(39, Of(""));
        Assert.Equal(40, Of("?c=40"));
        Assert.Equal(42, Of("?c=42&r=3"));
        Assert.Equal(39, Of("?c=61"));
        Assert.Equal(39, Of("?c=abc"));
    }

    // The line-up picker (T-135): the formations it may send, the club's usual one, its kit
    [Fact]
    public void Formations_are_checked_and_the_usual_one_is_the_most_used_lately()
    {
        Assert.Equal("4-2-3-1", BeatTheModel.Formation("4-2-3-1"));
        foreach (var bad in new[] { null, "", "4-4-3", "4-4", "10", "4-4-2 ", "0-5-5", "4-a-2", "1-1-1-1-1-5" }) Assert.Null(BeatTheModel.Formation(bad));
        Assert.Null(BeatTheModel.UsualFormation(null));
        Assert.Equal("4-3-3", BeatTheModel.UsualFormation(["4-4-2", "4-4-2", "4-4-2", "4-3-3", "4-3-3", null, "3-5-2", "4-3-3", "4-3-3"]));
        // a tie goes to the shape used last; only the last ten count
        Assert.Equal("3-5-2", BeatTheModel.UsualFormation(["4-3-3", "3-5-2"]));
        Assert.Equal("5-4-1", BeatTheModel.UsualFormation([.. Enumerable.Repeat("4-4-2", 5), .. Enumerable.Repeat("5-4-1", 10)]));
        Assert.Equal(["c8102e", "ffffff"], BeatTheModel.Kit(["c8102e"]));
        Assert.Null(BeatTheModel.Kit(["red"]));
    }
}
