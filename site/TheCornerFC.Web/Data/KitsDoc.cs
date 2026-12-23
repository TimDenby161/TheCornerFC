using System.Text.Json.Serialization;

namespace TheCornerFC.Web.Data;

// kits.json: each ranked club's kit, {team: [shirt, number]} as six hex digits (site_clubs.team_kits),
// for its chip on the Clubs page. The Managers page's file carries its own.
public sealed record KitsDoc([property: JsonPropertyName("kits")] Dictionary<string, string?[]>? Kits)
{
    public string[]? Kit(int team) => For(Kits, team);

    // every team's chip colours as "shirt,number", for the browser (the /kits address)
    public Dictionary<string, string> All() =>
        (Kits ?? []).Keys.Where(k => int.TryParse(k, out _))
            .Select(k => (k, Kit(int.Parse(k)))).Where(x => x.Item2 is not null)
            .ToDictionary(x => x.k, x => string.Join(',', x.Item2!));

    // [shirt, number] for a team's chip, made readable. Null where we have no good shirt colour.
    public static string[]? For(Dictionary<string, string?[]>? kits, int team)
    {
        if (kits?.GetValueOrDefault(team.ToString()) is not [{ } shirt, ..] k || !Hex(shirt)) return null;
        return Readable(shirt, k.Length > 1 && k[1] is { } n && Hex(n) ? n : null);
    }

    // WCAG's least contrast for small letters, and the least that a little shading can put right
    const double Enough = 4.5, Near = 3;

    // The pair as given where the initials read on the shirt. A near miss (white on bright red)
    // keeps its colours, the darker one deepened until they read; with no number colour, or one
    // too like the shirt, the initials are black or white.
    public static string[] Readable(string shirt, string? number)
    {
        if (number is not null && Contrast(shirt, number) is >= Near)
            for (var keep = 100; keep >= 70; keep -= 2)
            {
                string[] pair = Luminance(shirt) < Luminance(number) ? [Shade(shirt, keep), number] : [shirt, Shade(number, keep)];
                if (Contrast(pair[0], pair[1]) >= Enough) return pair;
            }
        return [shirt, new[] { "ffffff", "111111", "000000" }.FirstOrDefault(c => Contrast(shirt, c) >= Enough) ?? "000000"];
    }

    static bool Hex(string s) => s.Length == 6 && s.All(Uri.IsHexDigit);

    static int Part(string hex, int i) => Convert.ToInt32(hex.Substring(i, 2), 16);

    static string Shade(string hex, int keep) =>
        keep == 100 ? hex : string.Concat(new[] { 0, 2, 4 }.Select(i => (Part(hex, i) * keep / 100).ToString("x2")));

    public static double Contrast(string a, string b)
    {
        var (x, y) = (Luminance(a), Luminance(b));
        return (Math.Max(x, y) + 0.05) / (Math.Min(x, y) + 0.05);
    }

    // WCAG's relative luminance
    static double Luminance(string hex)
    {
        double C(int i) => Part(hex, i) / 255.0 is var v && v <= 0.03928 ? v / 12.92 : Math.Pow((v + 0.055) / 1.055, 2.4);
        return 0.2126 * C(0) + 0.7152 * C(2) + 0.0722 * C(4);
    }
}
