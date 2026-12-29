using System.Net;
using System.Text.Json;
using TheCorner.Core;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Tests;

// A creator's private free month (Site/FreeMonth.cs): 30 days' trial, once, and nobody else's trial changes
public class FreeMonthTests
{
    const string Code = "a-code-only-the-tests-know";
    static FreeMonthTests() => FreeMonth.Codes[FreeMonth.Hash(Code)] = "tester";

    static readonly Dictionary<string, string> Pay = new()
    {
        ["STRIPE_SECRET_KEY"] = "sk_test_1", ["STRIPE_WEBHOOK_SECRET"] = "whsec_test", ["STRIPE_PRICE_MONTHLY"] = "price_m",
        ["STRIPE_PRICE_YEARLY"] = "price_y", ["SUPABASE_SERVICE_KEY"] = "service",
        ["STRIPE_PRICE_FOUNDER_MONTHLY"] = "price_fm", ["STRIPE_PRICE_FOUNDER_YEARLY"] = "price_fy",
    };

    static async Task<(HttpStatusCode Status, string Page, string? Checkout, string? Search)> Choose(string? gift, bool used = false)
    {
        string? checkout = null, search = null;
        using var site = new SiteFactory("staging", r =>
        {
            var path = r.RequestUri!.AbsolutePath;
            if (path.EndsWith("/user")) return StubHandler.Json("""{"id":"user-1","email":"fan@example.com"}""");
            if (path.EndsWith("/subscriptions/search"))
            {
                search = Uri.UnescapeDataString(r.RequestUri.Query);
                return StubHandler.Json(used ? """{"data":[{"id":"sub_1"}]}""" : """{"data":[]}""");
            }
            if (path.EndsWith("/checkout/sessions"))
            {
                checkout = Uri.UnescapeDataString(r.Content!.ReadAsStringAsync().Result);
                return StubHandler.Json("""{"url":"https://checkout.stripe.com/c/1"}""");
            }
            return StubHandler.Json(path.EndsWith("/subscriptions") ? "[]" : "null");
        }, Pay);
        var m = new HttpRequestMessage(HttpMethod.Post, "/account?/subscribe") { Content = new FormUrlEncodedContent(
            new Dictionary<string, string> { ["plan"] = "monthly" }.Concat(gift is null ? [] : new Dictionary<string, string> { ["gift"] = gift })) };
        m.Headers.Add("Origin", "https://staging.thecornerfc.com");
        var r = await Client(site).SendAsync(Signed(m));
        return (r.StatusCode, await r.Content.ReadAsStringAsync(), checkout, search);
    }
    static HttpClient Client(SiteFactory site) =>
        site.CreateClient(new() { BaseAddress = new Uri("https://staging.thecornerfc.com"), HandleCookies = false, AllowAutoRedirect = false });
    static HttpRequestMessage Signed(HttpRequestMessage m)
    {
        m.Headers.Add("Cookie", $"{Sessions.Cookie}={Convert.ToBase64String(JsonSerializer.SerializeToUtf8Bytes(new Session("access-1", "refresh-1", DateTimeOffset.UtcNow.AddHours(1).ToUnixTimeSeconds(), "user-1", "fan@example.com")))}");
        return m;
    }

    [Fact]
    public async Task The_link_gives_thirty_days_with_no_card_and_is_recorded_as_used()
    {
        var a = await Choose(Code);
        Assert.Equal(HttpStatusCode.Redirect, a.Status);
        Assert.Contains("metadata['gift']:'tester'", a.Search);
        Assert.Contains("subscription_data[trial_period_days]=30", a.Checkout);
        Assert.Contains("subscription_data[metadata][gift]=tester", a.Checkout);
        Assert.Contains("payment_method_collection=if_required", a.Checkout);
        Assert.Contains("missing_payment_method]=cancel", a.Checkout);
    }

    [Theory]
    [InlineData(Code, true)]          // used before
    [InlineData("a-guess", false)]    // no such code
    public async Task A_used_or_unknown_link_opens_no_checkout(string code, bool used)
    {
        var a = await Choose(code, used);
        Assert.Equal(HttpStatusCode.BadRequest, a.Status);
        Assert.Null(a.Checkout);
        Assert.Contains("already been used or has ended", a.Page);
        Assert.DoesNotContain("name=\"gift\"", a.Page);    // the plans are offered as usual under it
    }

    [Fact]
    public async Task Everyone_else_keeps_seven_days()
    {
        var a = await Choose(null);
        Assert.Null(a.Search);
        Assert.Contains("subscription_data[trial_period_days]=7", a.Checkout);
        Assert.DoesNotContain("gift", a.Checkout);
        Assert.Null(FreeMonth.Name(Code, FreeMonth.Ends));  // and the links end
    }

    [Fact]
    public async Task The_page_says_so_and_carries_the_code_only_for_a_real_link()
    {
        using var site = new SiteFactory("staging", r => StubHandler.Json(r.RequestUri!.AbsolutePath.EndsWith("my_subscription")
            ? """{"paywall":true,"signed_in":true,"subscriber":false,"status":null,"plan":null,"renews_at":null,"ends":false}""" : "null"), Pay);
        async Task<string> Page(string gift, bool signedIn)
        {
            var m = new HttpRequestMessage(HttpMethod.Get, "/account?view=subscribe&gift=" + gift);
            return await (await Client(site).SendAsync(signedIn ? Signed(m) : m)).Content.ReadAsStringAsync();
        }
        var mine = await Page(Code, true);
        Assert.Contains("30 days free, no card needed", mine);
        Assert.Contains($"name=\"gift\" value=\"{Code}\"", mine);
        Assert.Contains("then open the link again", await Page(Code, false));
        Assert.DoesNotContain("30 days free", await Page("a-guess", true));
    }
}
