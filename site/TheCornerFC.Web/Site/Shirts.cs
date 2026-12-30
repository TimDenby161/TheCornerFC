using Microsoft.AspNetCore.Html;

namespace TheCornerFC.Web.Site;

// A club's shirt, drawn (owner, 2026-12-29: shirts, never badges, for clubs). The colours are the
// club's traditional home ones where Text/club-kits.txt has them, else the data feed's shirt and
// number; a club with neither is grey. Colours are SVG attributes: the page policy allows no
// inline styles. A page that draws them has Defs once, for the light and folds every shirt shares.
public sealed record Shirt(string Fill, string Trim, string Pattern = "", string PatternFill = "")
{
    // light enough that words on it must be dark
    public bool Light => Data.KitsDoc.Contrast(Fill, "ffffff") < 3;
}

public static class Shirts
{
    static readonly Shirt Grey = new("56605a", "ffffff");
    static readonly Dictionary<string, Shirt> Checked = Read();

    static Dictionary<string, Shirt> Read()
    {
        using var s = typeof(Shirts).Assembly.GetManifestResourceStream("club-kits.txt")!;
        using var r = new StreamReader(s);
        return r.ReadToEnd().Split('\n').Where(l => l.Contains('|') && l[0] != '#').Select(l => l.Trim().Split('|'))
            .ToDictionary(p => p[0], p => new Shirt(p[1], p[2], p.ElementAtOrDefault(3) ?? "", p.ElementAtOrDefault(4) ?? ""));
    }

    public static Shirt For(string club, string[]? feed) =>
        Checked.TryGetValue(club, out var s) ? s : feed is [{ } fill, { } trim] ? new(fill, trim) : Grey;

    // Two shirts side by side whose colours can't be told apart: the second takes its trim colour
    public static Shirt Apart(Shirt a, Shirt b)
    {
        static int Part(string h, int i) => Convert.ToInt32(h.Substring(i, 2), 16);
        var far = new[] { 0, 2, 4 }.Sum(i => Math.Abs(Part(a.Fill, i) - Part(b.Fill, i)));
        return far >= 110 ? b : new(b.Trim, b.Fill);
    }

    const string Body = "M35 5C41 11 59 11 65 5L81 11C88 14 92 22 98 40L82 47L77 37C76 55 77 72 79 87C62 91 38 91 21 87C23 72 24 55 23 37L18 47L2 40C8 22 12 14 19 11Z";

    public static readonly IHtmlContent Defs = new HtmlString(
        "<svg class=\"shirt-defs\" width=\"0\" height=\"0\" aria-hidden=\"true\" focusable=\"false\"><defs>" +
        "<linearGradient id=\"sh-a\" x1=\"0\" y1=\"0\" x2=\"1\" y2=\"1\"><stop offset=\"0\" stop-color=\"#fff\" stop-opacity=\".42\"/><stop offset=\".42\" stop-color=\"#fff\" stop-opacity=\"0\"/><stop offset=\"1\" stop-color=\"#000\" stop-opacity=\".42\"/></linearGradient>" +
        "<radialGradient id=\"sh-b\" cx=\".42\" cy=\".3\" r=\".6\"><stop offset=\"0\" stop-color=\"#fff\" stop-opacity=\".3\"/><stop offset=\"1\" stop-color=\"#fff\" stop-opacity=\"0\"/></radialGradient>" +
        "<filter id=\"sh-f\" x=\"-1\" width=\"3\"><feGaussianBlur stdDeviation=\"1.7\"/></filter>" +
        "<clipPath id=\"sh-c\"><path d=\"M23 10H77V87C62 91 38 91 21 87Z\"/></clipPath>" +
        $"<clipPath id=\"sh-o\"><path d=\"{Body}\"/></clipPath>" +
        $"<g id=\"sh-light\"><path d=\"{Body}\" fill=\"url(#sh-a)\"/><path d=\"{Body}\" fill=\"url(#sh-b)\"/>" +
        "<g clip-path=\"url(#sh-c)\"><g filter=\"url(#sh-f)\" fill=\"none\" stroke-linecap=\"round\"><path d=\"M27 34C36 46 30 66 35 88M73 34C64 48 70 66 64 88M44 56C50 68 46 78 49 89M24 78C40 84 50 74 60 80\" stroke=\"#000\" stroke-opacity=\".26\" stroke-width=\"3\"/>" +
        "<path d=\"M33 34C40 48 35 66 40 88M67 40C60 52 65 68 59 88\" stroke=\"#fff\" stroke-opacity=\".22\" stroke-width=\"2.6\"/></g></g></g></defs></svg>");

    static string PatternPath(string pattern) => pattern switch
    {
        "stripes" => "M29 0H36V92H29ZM46.5 0H53.5V92H46.5ZM64 0H71V92H64Z",
        "halves" => "M50 0H100V92H50Z",
        "band" => "M42 0H58V92H42Z",
        "hoops" => "M20 20H80V30H20ZM20 41H80V51H20ZM20 62H80V72H20ZM20 83H80V92H20Z",
        "chest" => "M20 34H80V52H20Z",
        "sash" => "M22 6L34 4L79 66V84Z",
        "sleeves" => "M0 0H24L23 38L18 48L0 42ZM100 0H76L77 38L82 48L100 42Z",
        _ => "",
    };

    // One flat shirt, for lists and small pictures
    const string Outline = "M16 2.5Q24 9 32 2.5L41.5 6L47 17.5L38 21.5L36 18.5V40H12V18.5L10 21.5L1 17.5L6.5 6Z";
    static string FlatPattern(string pattern)
    {
        // the top edge follows the collar and the shoulders
        static double Top(double x) => Math.Abs(x - 24) > 8 ? 2.5 + (Math.Abs(x - 24) - 8) * .37 : (x - 16) / 16 is var t ? 2.5 + 13 * t * (1 - t) : 0;
        static string N(double x) => x.ToString("0.#", System.Globalization.CultureInfo.InvariantCulture);
        static string Col(double from, double to) => $"M{N(from)} {N(Top(from))}" + string.Concat(Enumerable.Range(1, 4).Select(k => from + (to - from) * k / 4).Select(x => $"L{N(x)} {N(Top(x))}")) + $"V40H{N(from)}Z";
        return pattern switch
        {
            "stripes" => Col(15.4, 18.9) + Col(22.3, 25.7) + Col(29.1, 32.6), "halves" => Col(24, 36), "band" => Col(20, 28),
            "hoops" => "M12 9.5H36V14.1H12ZM12 18.7H36V23.3H12ZM12 27.9H36V32.5H12ZM12 36H36V40H12Z", "chest" => "M12 16H36V25H12Z", "sash" => "M12 5L16 2.6L36 29V37Z",
            "sleeves" => "M12 4L6.5 6L1 17.5L10 21.5L12 18.5ZM36 4L41.5 6L47 17.5L38 21.5L36 18.5Z", _ => "",
        };
    }
    public static IHtmlContent Flat(Shirt s, string cls = "") => new HtmlString(
        $"<svg class=\"kf{(cls == "" ? "" : " " + cls)}\" viewBox=\"0 0 48 42\" aria-hidden=\"true\" focusable=\"false\"><path d=\"{Outline}\" fill=\"#{s.Fill}\"/>" +
        (FlatPattern(s.Pattern) is { Length: > 0 } p ? $"<path d=\"{p}\" fill=\"#{s.PatternFill}\"/>" : "") +
        $"<path d=\"M16 2.5Q24 14 32 2.5{(s.Pattern == "sleeves" ? "" : "M2.6 14.2L11.6 18.2M45.4 14.2L36.4 18.2")}\" fill=\"none\" stroke=\"#{s.Trim}\" stroke-width=\"3\"/>" +
        $"<path d=\"{Outline}\" fill=\"none\" stroke=\"#0d1410\" stroke-opacity=\".42\" stroke-width=\"1.5\" stroke-linejoin=\"round\"/></svg>");

    // What a page's own script needs to draw flat shirts itself (ClubPicker.tsx): each club then
    // sends only its colours
    public static readonly object Parts = new
    {
        outline = Outline,
        patterns = new[] { "stripes", "halves", "band", "hoops", "chest", "sash", "sleeves" }.ToDictionary(p => p, FlatPattern),
    };

    // A flat shirt drawn once, for a page that shows many of it (<use href="#id">)
    public static string Symbol(string id, Shirt s)
    {
        var svg = Flat(s).ToString()!;
        var from = svg.IndexOf('>') + 1;
        return $"<symbol id=\"{id}\" viewBox=\"0 0 48 42\">{svg[from..svg.LastIndexOf("</svg>", StringComparison.Ordinal)]}</symbol>";
    }

    // The shirt with light, folds and shadow, for a page's big pictures
    public static IHtmlContent Big(Shirt s, string cls = "") => new HtmlString(BigText(s, cls));
    public static string BigText(Shirt s, string cls = "")
    {
        var pattern = PatternPath(s.Pattern) is { Length: > 0 } p ? $"<path d=\"{p}\" fill=\"#{s.PatternFill}\" clip-path=\"url(#sh-o)\"/>" : "";
        return $"<svg class=\"ks{(cls == "" ? "" : " " + cls)}\" viewBox=\"0 0 100 92\" aria-hidden=\"true\" focusable=\"false\"><path d=\"{Body}\" fill=\"#{s.Fill}\"/>{pattern}" +
               $"<path d=\"M35 5C41 11 59 11 65 5L68 6.3C60 17 40 17 32 6.3ZM3.4 36.6L19.6 43.8L18 47L2 40ZM96.6 36.6L80.4 43.8L82 47L98 40Z\" fill=\"#{s.Trim}\"/><use href=\"#sh-light\"/></svg>";
    }
}
