using System.Net;
using System.Text;
using System.Text.Json;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Tests;

// The way in from Beat the Model (T-132): "Save my picks" opens the sign-up page with then=play, the
// sign-up carries the scores typed (SignupDraft), the emailed link comes back to the game, the
// session hands the scores back (/btm/draft), and inside an app's browser the forms say Google can't
// be used there instead of showing a button that fails.
public class WayInTests
{
    const string Origin = "https://thecornerfc.com";
    const string XApp = "Mozilla/5.0 (Linux; Android 14; Pixel 7; wv) AppleWebKit/537.36 (KHTML, like Gecko) Version/4.0 Chrome/131.0.0.0 Mobile Safari/537.36 TwitterAndroid";

    static SiteFactory Site() => new("production", r => !r.RequestUri!.AbsolutePath.StartsWith("/auth/v1/") ? StubHandler.Json("null")
        : r.RequestUri.AbsolutePath == "/auth/v1/signup"
            ? StubHandler.Json("""{"id":"user-1","email":"fan@example.com","confirmation_sent_at":"2026-12-07T10:00:00Z"}""")
        : r.RequestUri.PathAndQuery == "/auth/v1/token?grant_type=password"
            ? StubHandler.Json($$$"""{"access_token":"access-1","refresh_token":"refresh-1","expires_at":{{{DateTimeOffset.UtcNow.AddHours(1).ToUnixTimeSeconds()}}},"user":{"id":"user-1","email":"fan@example.com"}}""")
        : StubHandler.Json("{}", HttpStatusCode.BadRequest));
    static HttpClient Client(SiteFactory site) =>
        site.CreateClient(new() { AllowAutoRedirect = false, BaseAddress = new Uri(Origin), HandleCookies = false });
    static HttpRequestMessage Post(string path, Dictionary<string, string> form, bool json = true)
    {
        var m = new HttpRequestMessage(HttpMethod.Post, path) { Content = new FormUrlEncodedContent(form) };
        m.Headers.Add("Origin", Origin);
        if (json) m.Headers.Add("Accept", "application/json");
        return m;
    }
    static Dictionary<string, string> SignupForm(Dictionary<string, string>? more = null)
    {
        var f = new Dictionary<string, string> { ["email"] = "fan@example.com", ["password"] = "longenough", ["cf-turnstile-response"] = "ok" };
        foreach (var (k, v) in more ?? []) f[k] = v;
        return f;
    }
    // an access token as Supabase writes one: only its middle part is read here
    static string Token(string metadata)
    {
        static string B64(string s) => Convert.ToBase64String(Encoding.UTF8.GetBytes(s)).TrimEnd('=').Replace('+', '-').Replace('/', '_');
        return $"{B64("""{"alg":"HS256"}""")}.{B64($$"""{"sub":"user-1","user_metadata":{{metadata}}}""")}.sig";
    }

    [Fact]
    public void A_draft_keeps_only_fixtures_with_two_sensible_scores()
    {
        var d = SignupDraft.Parse("""{"101":[2,1],"102":[0,0],"x":[1,1],"103":[21,0],"104":[1],"105":["1","2"],"106":[-1,2]}""")!;
        Assert.Equal(["101", "102"], d.Keys.Order());
        Assert.Equal([2, 1], d["101"]);
        Assert.Null(SignupDraft.Parse(""));
        Assert.Null(SignupDraft.Parse("not json"));
        Assert.Null(SignupDraft.Parse("[1,2]"));
        Assert.Null(SignupDraft.Parse(new string(' ', 2001) + "{}"));
        var many = "{" + string.Join(",", Enumerable.Range(1, 30).Select(i => $"\"{i}\":[1,0]")) + "}";
        Assert.Equal(SignupDraft.MostPicks, SignupDraft.Parse(many)!.Count);
    }

    [Fact]
    public void The_draft_comes_back_from_the_sessions_token()
    {
        Assert.Equal([3, 1], SignupDraft.FromToken(Token("""{"btm_draft":{"7":[3,1]},"news_email":false}"""))!["7"]);
        Assert.Null(SignupDraft.FromToken(Token("""{"news_email":true}""")));
        Assert.Null(SignupDraft.FromToken("access-9"));
        Assert.Null(SignupDraft.FromToken("a.%%%.c"));
        Assert.Null(SignupDraft.FromToken(null));
    }

    [Fact]
    public async Task Save_my_picks_signs_up_and_comes_back_to_the_game_with_the_scores()
    {
        using var site = Site();
        var page = await Client(site).GetStringAsync("/account?view=signup&then=play");
        Assert.Contains("<input type=\"hidden\" name=\"then\" value=\"play\" />", page);
        Assert.Contains("id=\"signup-draft\"", page);
        Assert.Contains("<input type=\"hidden\" name=\"back\" value=\"/beat-the-model\" />", page);
        Assert.Contains("your picks are waiting on Beat the Model", page);
        Assert.Contains("href=\"/account?view=signin&amp;then=play\"", page);
        var plain = await Client(site).GetStringAsync("/account?view=signup");
        Assert.DoesNotContain("signup-draft", plain);

        var r = await Client(site).SendAsync(Post("/account?handler=signup", SignupForm(new() { ["then"] = "play", ["draft"] = """{"101":[2,1],"bad":[9,9]}""" })));
        Assert.Contains("your picks will be waiting on Beat the Model", await r.Content.ReadAsStringAsync());
        var sent = site.Handler.Sent.Single(x => x.RequestUri!.AbsolutePath == "/auth/v1/signup");
        Assert.Equal("?redirect_to=https%3A%2F%2Fthecornerfc.com%2Fbeat-the-model", sent.RequestUri!.Query);
        Assert.Contains("\"btm_draft\":{\"101\":[2,1]}", site.Handler.Bodies[sent]);
    }

    [Fact]
    public async Task A_sign_up_without_scores_carries_none_and_goes_home_as_before()
    {
        using var site = Site();
        await Client(site).SendAsync(Post("/account?handler=signup", SignupForm()));
        var sent = site.Handler.Sent.Single(x => x.RequestUri!.AbsolutePath == "/auth/v1/signup");
        Assert.Equal("?redirect_to=https%3A%2F%2Fthecornerfc.com%2F", sent.RequestUri!.Query);
        Assert.Contains("\"btm_draft\":null", site.Handler.Bodies[sent]);
    }

    [Fact]
    public async Task Signing_in_from_save_my_picks_goes_back_to_the_game()
    {
        using var site = Site();
        var form = new Dictionary<string, string> { ["email"] = "fan@example.com", ["password"] = "pw", ["cf-turnstile-response"] = "ok", ["then"] = "play" };
        var r = await Client(site).SendAsync(Post("/account?handler=signin", form, json: false));
        Assert.Equal("/beat-the-model", r.Headers.Location!.ToString());
    }

    [Fact]
    public async Task Inside_an_apps_browser_the_forms_say_google_cant_be_used()
    {
        using var site = Site();
        foreach (var view in new[] { "signup", "signin" })
        {
            var ask = new HttpRequestMessage(HttpMethod.Get, $"/account?view={view}&then=play");
            ask.Headers.TryAddWithoutValidation("User-Agent", XApp);
            var page = await (await Client(site).SendAsync(ask)).Content.ReadAsStringAsync();
            Assert.Contains("Google sign-in doesn&#x27;t work inside an app&#x27;s browser", page);
            Assert.DoesNotContain("Continue with Google", page);
            var chrome = await Client(site).GetStringAsync($"/account?view={view}");
            Assert.Contains("Continue with Google", chrome);
        }
        Assert.True(SignupDraft.InAppBrowser(XApp));
        Assert.False(SignupDraft.InAppBrowser("Mozilla/5.0 (iPhone; CPU iPhone OS 18_1 like Mac OS X) AppleWebKit/605.1.15 (KHTML, like Gecko) Version/18.1 Mobile/15E148 Safari/604.1"));
    }

    [Fact]
    public async Task The_game_hands_a_signed_in_player_their_sign_ups_scores_and_no_one_else()
    {
        using var site = Site();
        var token = Token("""{"btm_draft":{"101":[2,1]}}""");
        var ask = new HttpRequestMessage(HttpMethod.Get, "/btm/draft");
        ask.Headers.Add("Cookie", $"{Sessions.Cookie}={Convert.ToBase64String(JsonSerializer.SerializeToUtf8Bytes(new Session(token, "refresh-9", DateTimeOffset.UtcNow.AddHours(1).ToUnixTimeSeconds(), "user-1", "fan@example.com")))}");
        var r = await Client(site).SendAsync(ask);
        Assert.Equal("""{"ok":true,"draft":{"101":[2,1]}}""", await r.Content.ReadAsStringAsync());
        Assert.True(r.Headers.CacheControl is { Private: true, NoStore: true });
        Assert.Equal(HttpStatusCode.Unauthorized, (await Client(site).GetAsync("/btm/draft")).StatusCode);
        Assert.DoesNotContain(site.Handler.Sent, x => x.RequestUri!.AbsolutePath.StartsWith("/rest/"));
    }

    [Fact]
    public async Task Once_used_the_scores_are_cleared_from_the_account()
    {
        using var site = new SiteFactory("production", r => r.RequestUri!.AbsolutePath == "/auth/v1/user" ? StubHandler.Json("""{"id":"user-1"}""") : StubHandler.Json("null"));
        var ask = new HttpRequestMessage(HttpMethod.Post, "/btm/draft/clear") { Content = new StringContent("{}", Encoding.UTF8, "application/json") };
        ask.Headers.Add("Origin", Origin);
        ask.Headers.Add("Cookie", $"{Sessions.Cookie}={Convert.ToBase64String(JsonSerializer.SerializeToUtf8Bytes(new Session("access-9", "refresh-9", DateTimeOffset.UtcNow.AddHours(1).ToUnixTimeSeconds(), "user-1", "fan@example.com")))}");
        var r = await Client(site).SendAsync(ask);
        Assert.Equal("""{"ok":true}""", await r.Content.ReadAsStringAsync());
        var put = site.Handler.Sent.Single(x => x.RequestUri!.AbsolutePath == "/auth/v1/user");
        Assert.Equal(HttpMethod.Put, put.Method);
        Assert.Equal("Bearer access-9", put.Headers.Authorization!.ToString());
        Assert.Contains("\"btm_draft\":null", site.Handler.Bodies[put]);
        var signedOut = new HttpRequestMessage(HttpMethod.Post, "/btm/draft/clear") { Content = new StringContent("{}", Encoding.UTF8, "application/json") };
        signedOut.Headers.Add("Origin", Origin);
        Assert.Equal(HttpStatusCode.Unauthorized, (await Client(site).SendAsync(signedOut)).StatusCode);
    }
}
