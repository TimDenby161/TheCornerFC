using System.Security.Cryptography;
using System.Text;
using System.Text.Json;

namespace TheCornerFC.Web.Site;

// A free month for a creator to try the paid pages (owner, 2026-12-29): a private link,
// /account?view=subscribe&gift=<code>, whose free trial is 30 days instead of 7, no card needed. A
// longer trial and not a Stripe coupon: a one-off coupon can be spent on the trial's own £0 invoice,
// and on the yearly plan it would give the whole year away. Each code works once (the subscription it
// starts carries its name, which Stripe is asked for) and until Ends. This repository is public, so
// only each code's SHA-256 is here: to add one, make a long random code and add its hash.
public static class FreeMonth
{
    public const int Days = 30;
    public static readonly DateTimeOffset Ends = new(2027, 3, 1, 0, 0, 0, TimeSpan.Zero);
    public static readonly System.Collections.Concurrent.ConcurrentDictionary<string, string> Codes = new()
    {
        ["302618e97d2f2f315ac91264e513e8107c860e03acf08862434203ce2da0e18a"] = "creator-1",
        ["b455a7c355126562da9530bff8af12c585bd60de0b59941fdeedb303c69dcc9c"] = "creator-2",
        ["0b6b9853df54853073c83a81b28e555d6675fc1079231fde6ba22ae14e37542c"] = "creator-3",
        ["4107bd8aac9f038aa6b96ca88cd22dc77a421ff4cf1956c68a26293f8a86a3cf"] = "creator-4",
        ["ebb3da619c2b476f48bd95e07201ff7b33c80b01a1a5d432f9702a67eb8ab7b3"] = "creator-5",
    };

    // whose code it is; null: no such code, or too late
    public static string? Name(string? code, DateTimeOffset now) =>
        code is { Length: > 0 and <= 64 } && now < Ends
            ? Codes.GetValueOrDefault(Hash(code)) : null;
    public static string Hash(string code) => Convert.ToHexStringLower(SHA256.HashData(Encoding.UTF8.GetBytes(code)));

    // whether a subscription has been started with it before
    public static async Task<bool> Used(PaymentsClient payments, Payments p, string name)
    {
        var query = Uri.EscapeDataString($"metadata['gift']:'{name}'");
        var found = await payments.Stripe(p, HttpMethod.Get, $"subscriptions/search?limit=1&query={query}");
        return found.GetProperty("data").GetArrayLength() > 0;
    }
}
