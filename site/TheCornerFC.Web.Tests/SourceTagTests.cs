using System.Net;
using System.Text.Json;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Tests;

// Where visitors come from (Site/SourceTag.cs) and the deadline-day email list (Site/XiEmail.cs)
public class SourceTagTests
{
    const string Origin = "https://thecornerfc.com";
    static HttpClient Client(SiteFactory site) =>
        site.CreateClient(new() { AllowAutoRedirect = false, BaseAddress = new Uri(Origin), HandleCookies = false });
    static string Session(string userId = "user-1") =>
        $"{Sessions.Cookie}={Convert.ToBase64String(JsonSerializer.SerializeToUtf8Bytes(new Session("access-1", "refresh-1", DateTimeOffset.UtcNow.AddHours(1).ToUnixTimeSeconds(), userId, "fan@example.com")))}";
    static async Task<HttpResponseMessage> Get(SiteFactory site, string path, string? cookie = null)
    {
        var m = new HttpRequestMessage(HttpMethod.Get, path);
        if (cookie is not null) m.Headers.Add("Cookie", cookie);
        return await Client(site).SendAsync(m);
    }
    static async Task<HttpResponseMessage> Post(SiteFactory site, string path, Dictionary<string, string> form, string? cookie = null)
    {
        var m = new HttpRequestMessage(HttpMethod.Post, path) { Content = new FormUrlEncodedContent(form) };
        m.Headers.Add("Origin", Origin);
        if (cookie is not null) m.Headers.Add("Cookie", cookie);
        return await Client(site).SendAsync(m);
    }
    static string? SrcCookie(HttpResponseMessage r) =>
        r.Headers.TryGetValues("Set-Cookie", out var all) ? all.FirstOrDefault(c => c.StartsWith(SourceTag.Cookie + "=")) : null;

    [Fact]
    public async Task A_signed_out_visitor_keeps_the_first_src_and_the_landing_is_counted_once()
    {
        using var site = new SiteFactory("production");
        var r = await Get(site, "/robots.txt?src=X-Post");
        Assert.StartsWith("fc_src=x-post;", SrcCookie(r));
        Assert.Contains("no-store", r.Headers.CacheControl!.ToString());
        var landing = site.Handler.Sent.Single(x => x.RequestUri!.AbsolutePath == "/rest/v1/rpc/src_landing");
        Assert.Equal("{\"p_src\":\"x-post\"}", site.Handler.Bodies[landing]);
        Assert.Null(SrcCookie(await Get(site, "/robots.txt?src=ig-bio", "fc_src=x-post")));
        Assert.Single(site.Handler.Sent, x => x.RequestUri!.AbsolutePath == "/rest/v1/rpc/src_landing");
    }

    [Theory]
    [InlineData("history")]
    [InlineData("live")]
    public async Task The_line_up_records_own_tabs_are_not_a_landing(string tab)
    {
        using var site = new SiteFactory("production");
        Assert.Null(SrcCookie(await Get(site, "/robots.txt?src=" + tab)));
        Assert.DoesNotContain(site.Handler.Sent, x => x.RequestUri!.AbsolutePath == "/rest/v1/rpc/src_landing");
        Assert.StartsWith("fc_src=x-post;", SrcCookie(await Get(site, "/robots.txt?src=x-post", "fc_src=" + tab)));
    }

    [Fact]
    public async Task A_signed_in_visitor_claims_the_src_and_the_cookie_goes()
    {
        using var site = new SiteFactory("production", r => StubHandler.Json(r.RequestUri!.AbsolutePath == "/rest/v1/rpc/source_claim" ? "true" : "null"));
        var r = await Get(site, "/robots.txt", $"{Session()}; fc_src=ig-reel");
        var claim = site.Handler.Sent.Single(x => x.RequestUri!.AbsolutePath == "/rest/v1/rpc/source_claim");
        Assert.Equal("{\"p_src\":\"ig-reel\"}", site.Handler.Bodies[claim]);
        Assert.Equal("Bearer access-1", claim.Headers.Authorization!.ToString());
        Assert.Contains("expires=Thu, 01 Jan 1970", SrcCookie(r));
    }

    [Theory]
    [InlineData("Fan@Example.com ", "fan@example.com")]
    [InlineData("a@b.co", "a@b.co")]
    [InlineData("no-at-sign.com", null)]
    [InlineData("two@@example.com", null)]
    [InlineData("sp ace@example.com", null)]
    [InlineData("fan@example", null)]
    [InlineData("", null)]
    public void An_address_is_checked_before_the_database_is_asked(string given, string? kept) => Assert.Equal(kept, XiEmail.Address(given));

    [Fact]
    public async Task The_box_puts_an_address_on_the_list_with_its_src()
    {
        using var site = new SiteFactory("production", r => StubHandler.Json("{\"ok\":true}"));
        var r = await Post(site, XiEmail.JoinPath, new() { ["email"] = "Fan@Example.com", ["website"] = "" }, "fc_src=x-reply");
        Assert.Equal(HttpStatusCode.Redirect, r.StatusCode);
        Assert.Equal("/email/xi?sent=1", r.Headers.Location!.ToString());
        var join = site.Handler.Sent.Single(x => x.RequestUri!.AbsolutePath == "/rest/v1/rpc/xi_list_join");
        Assert.Equal("{\"p_email\":\"fan@example.com\",\"p_src\":\"x-reply\"}", site.Handler.Bodies[join]);
    }

    [Fact]
    public async Task A_robot_filling_the_hidden_field_or_a_bad_address_asks_nothing()
    {
        using var site = new SiteFactory("production");
        var r = await Post(site, XiEmail.JoinPath, new() { ["email"] = "fan@example.com", ["website"] = "spam" });
        Assert.Equal("/email/xi?sent=1", r.Headers.Location!.ToString());
        r = await Post(site, XiEmail.JoinPath, new() { ["email"] = "nope" });
        Assert.Equal("/email/xi?bad=1", r.Headers.Location!.ToString());
        Assert.DoesNotContain(site.Handler.Sent, x => x.RequestUri!.AbsolutePath.Contains("xi_list"));
    }

    [Fact]
    public async Task The_confirmation_link_opens_a_page_and_only_its_button_confirms()
    {
        using var site = new SiteFactory("production", r => StubHandler.Json(r.RequestUri!.AbsolutePath == "/rest/v1/rpc/xi_list_confirm" ? "true" : "null"));
        var token = "6f1c2a8e-0000-4000-8000-000000000001";
        var page = await Get(site, $"/email/xi?t={token}");
        Assert.Contains("xi-confirm-button", await page.Content.ReadAsStringAsync());
        Assert.DoesNotContain(site.Handler.Sent, x => x.RequestUri!.AbsolutePath.Contains("xi_list"));
        var r = await Post(site, $"{XiEmail.ConfirmPath}?t={token}", []);
        Assert.Equal("/email/xi?done=1", r.Headers.Location!.ToString());
        Assert.Contains("p_token", site.Handler.Bodies[site.Handler.Sent.Single(x => x.RequestUri!.AbsolutePath == "/rest/v1/rpc/xi_list_confirm")]);
    }

    [Fact]
    public async Task The_unsubscribe_link_stops_the_list()
    {
        using var site = new SiteFactory("production", r => StubHandler.Json("{\"ok\":true}"));
        var r = await Post(site, "/email/stop?t=6f1c2a8e-0000-4000-8000-000000000001&k=xi", new() { ["from"] = "page" });
        Assert.Equal("/email/unsubscribe?done=1&k=xi", r.Headers.Location!.ToString());
        Assert.Single(site.Handler.Sent, x => x.RequestUri!.AbsolutePath == "/rest/v1/rpc/xi_list_stop");
    }
}
