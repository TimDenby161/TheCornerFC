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

    // [shirt, number] for a team's chip; a missing number colour is white or black, whichever
    // reads on the shirt. Null where we have no good shirt colour.
    public static string[]? For(Dictionary<string, string?[]>? kits, int team)
    {
        if (kits?.GetValueOrDefault(team.ToString()) is not [{ } shirt, ..] k || !Hex(shirt)) return null;
        var number = k.Length > 1 && k[1] is { } n && Hex(n) ? n : null;
        return [shirt, number ?? (Light(shirt) ? "111111" : "ffffff")];
    }

    static bool Hex(string s) => s.Length == 6 && s.All(Uri.IsHexDigit);

    // relative luminance over 0.5 (WCAG's weights, without the gamma step: enough to pick a colour)
    static bool Light(string hex)
    {
        double C(int i) => Convert.ToInt32(hex.Substring(i, 2), 16) / 255.0;
        return 0.2126 * C(0) + 0.7152 * C(2) + 0.0722 * C(4) > 0.5;
    }
}
