using System.Text;
using System.Text.Json;
using System.Text.RegularExpressions;

namespace TheCornerFC.Web.Site;

// The way in from Beat the Model (T-132, owner's decision 2026-12-07).
//
// The scores a signed-out visitor types are kept in their browser; but the link that confirms a new
// account often opens in another one (from inside the X app it always does), where they are gone. So
// the sign-up carries them in the account's own sign-up details (btm_draft), and the session that the
// link starts carries those details in its access token, from which Beat the Model offers them as
// picks. Nothing new is stored: they are part of the sign-up, like the email boxes. Each pick is still
// saved through /btm/pick, where the database checks the match is open.
//
// And the browsers inside apps (X, Instagram, Facebook...), where Google refuses to sign anyone in:
// the account forms say so instead of showing a Google button that can't work.
public static class SignupDraft
{
    public const int MostPicks = 20;   // a round has 10 matches; room for a round and the next

    // {"1234": [2, 1], ...}: a fixture id and two scores of 0 to 20, at most MostPicks; anything else
    // is dropped (null when nothing is left)
    public static Dictionary<string, int[]>? Of(JsonElement e)
    {
        if (e.ValueKind != JsonValueKind.Object) return null;
        var out_ = new Dictionary<string, int[]>();
        foreach (var p in e.EnumerateObject())
        {
            if (out_.Count >= MostPicks) break;
            if (!Regex.IsMatch(p.Name, @"^\d{1,10}$") || p.Value.ValueKind != JsonValueKind.Array || p.Value.GetArrayLength() != 2) continue;
            var h = p.Value[0]; var a = p.Value[1];
            if (h.ValueKind != JsonValueKind.Number || a.ValueKind != JsonValueKind.Number
                || !h.TryGetInt32(out var hg) || !a.TryGetInt32(out var ag) || hg is < 0 or > 20 || ag is < 0 or > 20) continue;
            out_[p.Name] = [hg, ag];
        }
        return out_.Count > 0 ? out_ : null;
    }

    // The form's field, as the page's script filled it from the browser (empty, damaged or too long: null)
    public static Dictionary<string, int[]>? Parse(string? text)
    {
        if (string.IsNullOrWhiteSpace(text) || text.Length > 2000) return null;
        try { using var d = JsonDocument.Parse(text); return Of(d.RootElement); }
        catch (JsonException) { return null; }
    }

    // The draft in a session's access token (its user_metadata), or null. The token isn't checked
    // here: what it names is only offered back to its holder, and each pick is checked when saved.
    public static Dictionary<string, int[]>? FromToken(string? token)
    {
        var parts = token?.Split('.');
        if (parts is not { Length: 3 }) return null;
        try
        {
            var b = parts[1].Replace('-', '+').Replace('_', '/');
            b = b.PadRight(b.Length + (4 - b.Length % 4) % 4, '=');
            using var d = JsonDocument.Parse(Encoding.UTF8.GetString(Convert.FromBase64String(b)));
            return d.RootElement.TryGetProperty("user_metadata", out var m) && m.ValueKind == JsonValueKind.Object
                && m.TryGetProperty("btm_draft", out var draft) ? Of(draft) : null;
        }
        catch (Exception e) when (e is FormatException or JsonException or ArgumentException) { return null; }
    }

    // A browser inside an app, by what it says it is: X (Twitter), Instagram, Facebook and Messenger,
    // LinkedIn, Snapchat, TikTok, Line, or Android's WebView ("; wv)")
    static readonly Regex InApp = new(@"Twitter|FBAN|FBAV|FB_IAB|Instagram|LinkedInApp|Snapchat|musical_ly|TikTok|BytedanceWebview|\bLine/|; wv\)", RegexOptions.Compiled);
    public static bool InAppBrowser(string? userAgent) => userAgent is { Length: > 0 } ua && InApp.IsMatch(ua);
    public const string GoogleInApp = "Google sign-in doesn't work inside an app's browser. Use your email below, or open thecornerfc.com in Chrome or Safari.";
}
