using System.Globalization;
using System.Net;
using System.Text;
using Microsoft.AspNetCore.Html;

namespace TheCornerFC.Web.Site;

// What Stats, the Line-up record and the Prediction record draw (owner's design, 2026-12-29: one
// question and one picture a section, every table folded at the foot). Colours come from classes
// (stats.css) and sizes are SVG attributes: the page policy allows no inline styles. A page that
// draws any of it has Defs once.
public static class StatsView
{
    const string Tee = "M16 2Q24 7 32 2L42 6L47 17L38 21L36 17V39H12V17L10 21L1 17L6 6Z";
    public static readonly IHtmlContent Defs = new HtmlString(
        $"<svg class=\"shirt-defs\" width=\"0\" height=\"0\" aria-hidden=\"true\" focusable=\"false\"><defs><path id=\"st-tee\" d=\"{Tee}\"/>" +
        "<pattern id=\"st-dot\" width=\"10\" height=\"10\" patternUnits=\"userSpaceOnUse\"><circle cx=\"5\" cy=\"5\" r=\"4.4\" fill=\"#fff\"/></pattern>" +
        "<mask id=\"st-dots\" maskUnits=\"userSpaceOnUse\" x=\"0\" y=\"0\" width=\"100\" height=\"100\"><path d=\"M0 0H100V100H0Z\" fill=\"url(#st-dot)\"/></mask></defs></svg>");

    static string N(double x) => x.ToString("0.##", CultureInfo.InvariantCulture);
    static string E(string s) => WebUtility.HtmlEncode(s);

    // `of` shirts in a row, each full or as full as what is left over: 8.9 of 11, or three shirts
    // at 77% each (every)
    public static IHtmlContent Shirts(double filled, int of, string label = "", bool every = false, string cls = "")
    {
        var s = new StringBuilder($"<svg class=\"st-tees {cls}\" viewBox=\"-1 0 {of * 54 - 4} 41\" focusable=\"false\" {(label == "" ? "aria-hidden=\"true\"" : $"role=\"img\" aria-label=\"{E(label)}\"")}>");
        for (var i = 0; i < of; i++)
        {
            var full = every ? filled : Math.Clamp(filled - i, 0, 1);
            var x = i * 54;
            s.Append($"<use href=\"#st-tee\" x=\"{x}\" class=\"off\"/>");
            if (full > 0)
            {
                var top = 39 - 37 * full;
                s.Append($"<svg x=\"{x}\" y=\"{N(top)}\" width=\"48\" height=\"{N(41 - top)}\" viewBox=\"0 {N(top)} 48 {N(41 - top)}\"><use href=\"#st-tee\" class=\"on\"/></svg>");
            }
            s.Append($"<use href=\"#st-tee\" x=\"{x}\" class=\"edge\"/>");
        }
        return new HtmlString(s.Append("</svg>").ToString());
    }

    // Dots, ten to a row, as many coloured as the share says (the last one in part)
    public static IHtmlContent Dots(double share, int rows, string cls = "")
    {
        var lit = Math.Clamp(share, 0, 1) * rows * 10;
        var full = Math.Floor(lit / 10);
        var left = (lit - full * 10) * 10;
        return new HtmlString($"<svg class=\"st-dots {cls}\" viewBox=\"0 0 100 {rows * 10}\" aria-hidden=\"true\" focusable=\"false\"><g mask=\"url(#st-dots)\"><path class=\"off\" d=\"M0 0H100V{rows * 10}H0Z\"/>" +
                              $"<path class=\"on\" d=\"M0 0H100V{N(full * 10)}H0Z{(left > 0.01 ? $"M0 {N(full * 10)}H{N(left)}V{N(full * 10 + 10)}H0Z" : "")}\"/></g></svg>");
    }

    // One mark each for things that came in or didn't, in order. A miss is hollow, not only another colour.
    public static IHtmlContent Marks(IReadOnlyList<bool> right, int across, string label, bool square = false)
    {
        var rows = (right.Count + across - 1) / across;
        var s = new StringBuilder($"<svg class=\"st-marks\" viewBox=\"0 0 {across * 10} {rows * 10}\" role=\"img\" aria-label=\"{E(label)}\" focusable=\"false\">");
        for (var i = 0; i < right.Count; i++)
        {
            double x = i % across * 10, y = i / across * 10;
            var cls = right[i] ? "on" : "no";
            var r = right[i] ? 4.1 : 3.6;
            s.Append(square ? $"<rect class=\"{cls}\" x=\"{N(x + 5 - r)}\" y=\"{N(y + 5 - r)}\" width=\"{N(2 * r)}\" height=\"{N(2 * r)}\" rx=\"1.6\"/>" : $"<circle class=\"{cls}\" cx=\"{N(x + 5)}\" cy=\"{N(y + 5)}\" r=\"{N(r)}\"/>");
        }
        return new HtmlString(s.Append("</svg>").ToString());
    }

    // The biggest figure on Stats: how many of the teams we were surest of won, as a count anyone
    // can read ("34 of 36"). The bar is said in the words, so it is never read as the record on
    // every match: 80%, or 70% in a range with too few of those, else every match.
    // One mark a team, or out of every hundred where there are more than fit.
    public sealed record Top(string Eye, string Figure, string What, int On, int Of, string Marked, string? More);
    static readonly double[] Sure = [0.8, 0.7];
    const int Enough = 30;      // calls it needs before the count leads
    const int Fit = 72;
    public static Top? TopOf(StatsDoc.Stats? s, string when)
    {
        if (s is not { N: > 0 }) return null;
        double calls = 0, came = 0, bar = 0;
        foreach (var at in Sure)
        {
            (calls, came, bar) = (0, 0, at);
            foreach (var b in s.Calibration ?? [])
                if (b.Length > 2 && b[0] is { } n && b[1] is { } said && b[2] is { } hit && said >= at) { calls += n; came += n * hit; }
            if (calls >= Enough) break;
        }
        // (a longer range has matches from before the predictions were saved)
        var more = s.Live == s.N ? null : $"{Js.Num(s.Live)} of these {Js.Num(s.N)} matches were saved before kick-off. The rest are worked out again from what was known before each match.";
        if (calls < Enough)
        {
            var right = Js.RoundInt(100 * (s.Correct ?? 0));
            return new($"Every match, last {when}", $"{right}%", "of results called right", right, 100, "Each dot is one match in every 100.", more);
        }
        int won = (int)Math.Round(came), all = (int)calls;
        var chance = $"{(bar == 0.8 ? "an" : "a")} {Home.PctText(bar, 0)} chance or better";
        return all <= Fit
            ? new($"When we’re sure, last {when}", $"{won} of {all}", "sure things won", won, all, $"Each dot is a team we gave {chance}.", more)
            : new($"When we’re sure, last {when}", $"{Js.Num(won)} of {Js.Num(all)}", "sure things won", Js.RoundInt(100.0 * won / all), 100, $"Out of every 100 teams we gave {chance}, {Js.RoundInt(100.0 * won / all)} won.", more);
    }

    // Does it happen as often as we say: a few of the ten bands, the surest first (every band is in the fold)
    public sealed record Said(int Say, int Does, double Share);
    static readonly int[] Bands = [9, 8, 7, 6, 4, 2];
    public static (List<Said> Rows, string Note)? SaidOf(StatsDoc.Stats s)
    {
        var rows = Bands.Select(i => s.Calibration?.ElementAtOrDefault(i)).Where(b => b is [>= 30, not null, not null, ..])
            .Select(b => new Said(Js.RoundInt(100 * b![1]!.Value), Js.RoundInt(100 * b[2]!.Value), b[2]!.Value)).Take(5).ToList();
        if (rows.Count < 3) return null;
        var top = rows[0].Does - rows[0].Say;
        var close = rows.All(r => Math.Abs(r.Does - r.Say) <= 5);
        return (rows, "The two numbers should match. " + (close ? "They’re close all the way down." : top >= 5 ? "Our surest calls come in even more often than we say." : top <= -5 ? "Our surest calls come in less often than we say." : "Some are further out than we’d like."));
    }

    // Out of every 100 matches: ours and the bookmakers' on the matches that had odds
    public sealed record Hundred(string Name, double Share, string Cls);
    public static (List<Hundred> Boxes, string Note) HundredOf(StatsDoc.Stats s)
    {
        var list = new List<Hundred>();
        if (s.HomeRate is { } home) list.Add(new("Always saying home", home, "home"));
        if (s.Market is not { ModelCorrect: { } us, MarketCorrect: { } them } mk)
        {
            list.Add(new("Our model", s.Correct ?? 0, "us"));
            return (list, "Results called right.");
        }
        list.Add(new("Our model", us, "us"));
        list.Add(new("Bookmakers", them, "them"));
        // (the gap between the two figures shown; one too small to show is still said)
        var gap = Js.RoundInt(100 * them) - Js.RoundInt(100 * us);
        var slight = Math.Abs(them - us) >= .003;
        var on = mk.N == s.N ? "" : $" Ours and the bookmakers’ are on the {Js.Num(mk.N)} matches with odds.";
        return (list, "Results called right. " + (mk.N < 300 ? $"Only {Js.Num(mk.N)} matches with odds, so it’s too early to say who’s better."
            : gap > 0 ? $"The bookmakers are still about {gap} {(gap == 1 ? "match" : "matches")} in 100 better." : gap < 0 ? $"We’re about {-gap} {(gap == -1 ? "match" : "matches")} in 100 better." : !slight ? "We’re level with the bookmakers." : them > us ? "The bookmakers are still slightly better." : "We’re slightly better.") + on);
    }

    // Results called right month by month, our best month and this one marked, over the line that
    // always saying home would make
    static readonly string[] Months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    public static IHtmlContent? MonthLine(List<StatsDoc.Month>? months, double? home)
    {
        var list = (months ?? []).Where(m => m.N >= 20 && m.Correct is not null).Select(m => (Name: Months[int.Parse(m.Key[5..7], CultureInfo.InvariantCulture) - 1], V: 100 * m.Correct!.Value)).ToList();
        if (list.Count < 3) return null;
        const double W = 350, H = 170;
        var h = 100 * (home ?? 0);
        double hi = Math.Max(list.Max(m => m.V), h) + 2, lo = Math.Min(list.Min(m => m.V), home is null ? 100 : h) - 2;
        double X(int i) => 26 + i * (W - 52) / (list.Count - 1);
        double Y(double v) => 30 + (hi - v) * (H - 62) / (hi - lo);
        int now = list.Count - 1, best = Enumerable.Range(0, list.Count).MaxBy(i => list[i].V);
        var s = new StringBuilder($"<svg class=\"st-line\" viewBox=\"0 0 {W} {H}\" role=\"img\" aria-label=\"Results called right by month: {string.Join(", ", list.Select(m => $"{m.Name} {Js.RoundInt(m.V)}%"))}\">");
        if (home is not null) s.Append($"<path class=\"home\" d=\"M14 {N(Y(h))}H{W - 14}\"/><text x=\"14\" y=\"{N(Y(h) + 14)}\">Always saying home, {Js.RoundInt(h)}%</text>");
        s.Append($"<polyline points=\"{string.Join(' ', list.Select((m, i) => $"{N(X(i))},{N(Y(m.V))}"))}\"/>");
        void Mark(int i, string word)
        {
            // its words go over the point, or under it where the line comes down to it
            var under = i == now && i != best;
            s.Append($"<circle cx=\"{N(X(i))}\" cy=\"{N(Y(list[i].V))}\" r=\"5\"/><text class=\"v\" text-anchor=\"{(i > now * .8 ? "end" : i < now * .2 ? "start" : "middle")}\" x=\"{N(X(i))}\" y=\"{N(Y(list[i].V) + (under ? 21 : -11))}\">{word} {Js.RoundInt(list[i].V)}%</text>");
        }
        Mark(best, best == now ? "Now, our best" : "Best");
        if (best != now) Mark(now, "Now");
        var every = Math.Max(1, (int)Math.Ceiling((list.Count - 1) / 4.0));
        for (var i = 0; i < list.Count; i++)
            if (i % every == 0) s.Append($"<text x=\"{N(X(i))}\" y=\"{H - 6}\" text-anchor=\"middle\">{list[i].Name}</text>");
        return new HtmlString(s.Append("</svg>").ToString());
    }

    // ---- The Line-up record
    // A square a line-up with how many of eleven it had, the best first; or, where there are too
    // many to draw, the same out of every hundred
    public const int Wall = 121;
    public static List<int> WallOf(int[] counts)
    {
        var n = counts.Sum();
        if (n <= Wall) return Enumerable.Range(0, 12).Reverse().SelectMany(k => Enumerable.Repeat(k, counts.ElementAtOrDefault(k))).ToList();
        // (whole squares that add up to a hundred: the largest remainders are rounded up)
        var part = Enumerable.Range(0, 12).Select(k => (K: k, V: 100.0 * counts.ElementAtOrDefault(k) / n)).ToList();
        var up = part.OrderByDescending(p => p.V - Math.Floor(p.V)).Take(100 - part.Sum(p => (int)p.V)).Select(p => p.K).ToHashSet();
        return part.OrderByDescending(p => p.K).SelectMany(p => Enumerable.Repeat(p.K, (int)p.V + (up.Contains(p.K) ? 1 : 0))).ToList();
    }

    // A share as people say it: "4 in 5", "about 3 in 4"
    static readonly (int A, int B)[] Parts = [(1, 4), (1, 3), (2, 5), (1, 2), (3, 5), (2, 3), (3, 4), (4, 5), (5, 6), (7, 8), (9, 10), (19, 20)];
    public static string InWords(double share)
    {
        if (share >= .985) return "Nearly all";
        if (share < .2) return $"{Js.RoundInt(100 * share)} in 100";
        var (a, b) = Parts.MinBy(p => Math.Abs((double)p.A / p.B - share));
        return $"{(Math.Abs((double)a / b - share) > .012 ? "About " : "")}{a} in {b}";
    }

    // The match to show of those just scored: from the biggest competition there, the latest
    public static (LineupRecord.Row Home, LineupRecord.Row Away)? Latest(List<LineupRecord.Row> newestFirst)
    {
        static int Order(int league) => Names.GroupOrder.ToList().IndexOf(league) is var i && i >= 0 ? i : int.MaxValue;
        var pairs = newestFirst.Where(r => r.Home).Select(r => (Home: r, Away: newestFirst.FirstOrDefault(x => !x.Home && x.Day == r.Day && x.Team == r.Opponent && x.Opponent == r.Team)))
            .Where(p => p.Away is not null).ToList();
        return pairs.Count == 0 ? null : pairs.OrderBy(p => Order(p.Home.League)).Select(p => (p.Home, p.Away!)).First();
    }

    // ---- The Prediction record: which of the last hundred to show first
    // the clubs whose matches people look for first: England's six, then the rest of Europe's biggest
    static readonly int[] Big = [33, 40, 42, 47, 49, 50, 529, 541, 530, 157, 165, 496, 505, 489, 85];
    static readonly int[] BigComps = [39, 2, 3, 45, 48, 140, 135, 78, 61];
    public static List<PredictionRecord.Row> BigGames(List<PredictionRecord.Row> rows) =>
        rows.Where(r => BigComps.Contains(r.League) && (Big.Contains(r.Home) || Big.Contains(r.Away)))
            .OrderBy(r => Array.IndexOf(BigComps, r.League)).ThenByDescending(r => Big.Contains(r.Home) && Big.Contains(r.Away)).ThenByDescending(r => r.Kickoff)
            .Take(5).OrderByDescending(r => r.Kickoff).ToList();
    static double Chance(PredictionRecord.Row r) => r.Chances[PredictionRecord.Called(r.Chances)];
    // the away wins we were surest of
    public static List<PredictionRecord.Row> Best(List<PredictionRecord.Row> rows) =>
        rows.Where(r => r.Right && PredictionRecord.Called(r.Chances) == 2).OrderByDescending(Chance).Take(3).ToList();
    // the surest calls that were wrong
    public static List<PredictionRecord.Row> Worst(List<PredictionRecord.Row> rows) =>
        rows.Where(r => !r.Right).OrderByDescending(Chance).Take(3).ToList();
}
