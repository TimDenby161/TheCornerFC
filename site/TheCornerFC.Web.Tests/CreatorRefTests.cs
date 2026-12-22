using System.Text.Json;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Tests;

// Creator links (Site/CreatorRef.cs): ?ref= kept for a sign-up, first one wins, claimed by a new
// account, and carried to Stripe's checkout
public class CreatorRefTests
{
    static HttpClient Client(SiteFactory site) =>
        site.CreateClient(new() { AllowAutoRedirect = false, BaseAddress = new Uri("https://thecornerfc.com"), HandleCookies = false });
    static string Session(string userId = "user-1") =>
        $"{Sessions.Cookie}={Convert.ToBase64String(JsonSerializer.SerializeToUtf8Bytes(new Session("access-1", "refresh-1", DateTimeOffset.UtcNow.AddHours(1).ToUnixTimeSeconds(), userId, "fan@example.com")))}";
    static async Task<HttpResponseMessage> Get(SiteFactory site, string path, string? cookie = null)
    {
        var m = new HttpRequestMessage(HttpMethod.Get, path);
        if (cookie is not null) m.Headers.Add("Cookie", cookie);
        return await Client(site).SendAsync(m);
    }
    static string? RefCookie(HttpResponseMessage r) =>
        r.Headers.TryGetValues("Set-Cookie", out var all) ? all.FirstOrDefault(c => c.StartsWith(CreatorRef.Cookie + "=")) : null;

    [Theory]
    [InlineData("Anna_FPL", "anna_fpl")]
    [InlineData(" bob-1 ", "bob-1")]
    [InlineData("no spaces", null)]
    [InlineData("<script>", null)]
    [InlineData("", null)]
    [InlineData("abcdefghijabcdefghijabcdefghijabc", null)]
    public void A_creators_name_is_kept_only_in_its_plain_form(string given, string? kept) => Assert.Equal(kept, CreatorRef.Clean(given));

    [Fact]
    public async Task A_signed_out_visitor_keeps_the_first_creators_name_for_30_days()
    {
        using var site = new SiteFactory("production");
        var r = await Get(site, "/robots.txt?ref=Anna");
        var set = RefCookie(r);
        Assert.NotNull(set);
        Assert.StartsWith("fc_ref=anna;", set);
        Assert.Contains("max-age=2592000", set);
        Assert.Contains("httponly", set);
        Assert.Contains("no-store", r.Headers.CacheControl!.ToString());
        // a later link doesn't replace it, and a name that isn't one is ignored
        Assert.Null(RefCookie(await Get(site, "/robots.txt?ref=bob", "fc_ref=anna")));
        Assert.Null(RefCookie(await Get(site, "/robots.txt?ref=no%20way")));
    }

    [Fact]
    public async Task A_signed_in_visitor_claims_the_kept_name_and_the_cookie_goes()
    {
        using var site = new SiteFactory("production", r => StubHandler.Json(r.RequestUri!.AbsolutePath == "/rest/v1/rpc/referral_claim" ? "true" : "null"));
        var r = await Get(site, "/robots.txt?ref=bob", $"{Session()}; fc_ref=anna");
        var claim = site.Handler.Sent.Single(x => x.RequestUri!.AbsolutePath == "/rest/v1/rpc/referral_claim");
        Assert.Equal("{\"p_ref\":\"anna\"}", site.Handler.Bodies[claim]);
        Assert.Equal("Bearer access-1", claim.Headers.Authorization!.ToString());
        Assert.Contains("expires=Thu, 01 Jan 1970", RefCookie(r));
    }

    [Fact]
    public async Task A_signed_in_visitor_without_a_kept_name_asks_nothing()
    {
        using var site = new SiteFactory("production");
        await Get(site, "/robots.txt?ref=anna", Session());
        Assert.DoesNotContain(site.Handler.Sent, x => x.RequestUri!.AbsolutePath.Contains("referral"));
    }
}
