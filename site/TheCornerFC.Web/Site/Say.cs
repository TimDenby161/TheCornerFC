using TheCornerFC.Web.Data;

namespace TheCornerFC.Web.Site;

// The first thing a page says (owner, 2026-12-23: a visitor should get each page within five
// seconds): one large true figure, what it is in a few words, and up to three figures under it.
// Drawn by Pages/Shared/_Say.cshtml. Eleven: how many of eleven shirts to fill.
public sealed record SayModel(string Id, string Eye, string Figure, string What, string? Text,
    List<(string N, string What)> Nums, double? Eleven = null, (string Href, string Label)? Go = null);

public static class Say
{
    // The shirts filled for "8.9 of 11", as a share of the row
    public static double Filled(double of11) => Math.Clamp(of11, 0, 11);

    // Predicted line-ups: how many of eleven the model names, over the last week
    public static SayModel? XisOf(PredictedLineups.RecordLine? r) => r is null ? null
        : new("plx-say", $"Last {r.Days} days · Premier League", $"{r.Average} of 11", "starters right, before the team sheet",
            null, [], double.Parse(r.Average, System.Globalization.CultureInfo.InvariantCulture), ("/lineups?c=39", $"{Js.Num(r.LineUps)} line-ups, {Js.Num(r.NineOrMore)} with 9 or more right"));

    // Line-up record: the range and competitions picked
    public static SayModel? RecordOf(LineupRecord.Summary? s, bool live, string? when = null)
    {
        if (s is not { N: > 0 }) return null;
        var average = (double)s.Correct / s.N;
        var nine = s.Counts.Skip(9).Sum();
        var nums = new List<(string, string)>
        {
            (Js.Num(s.Perfect), s.Perfect == 1 ? "perfect eleven" : "perfect elevens"),
            (Home.PctText((double)nine / s.N, 0), "had 9 or more right"),
            (Js.Num(s.N), live ? "line-ups, all saved before kick-off" : "line-ups, reconstructed"),
        };
        return new("lineup-say", live ? $"Predicted before the team sheet{(when is null ? "" : $" · {when}")}" : "Reconstructed history", $"{Js.ToFixed(average, 1)} of 11", "starters right, on average", $"{Js.Num(s.Correct)} of {Js.Num(11L * s.N)} starters named, {LineupRecord.ShareText(s.Correct, 11.0 * s.N)}.", nums, average);
    }

    // Stats: how many of the teams it was surest of won, as a count anyone can read ("38 of 41"), then its
    // other strongest true figures. The bar is said in the words, so the figure is never read as its record
    // on every match: 80%, or 70% in a range with too few of those.
    static readonly double[] Sure = [0.8, 0.7];
    const int Enough = 30;   // calls it needs before the figure leads
    public static SayModel? StatsOf(StatsDoc.Stats? s)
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
        var right = Home.PctText(s.Correct ?? 0, 0);
        var home = Home.PctText(s.HomeRate ?? 0, 0);
        var rest = new List<(string, string)>();
        if (s.Exact is { } ex && ex > 0) rest.Add(($"1 in {Js.RoundInt(1 / ex)}", "exact scores right"));
        rest.Add((Js.Num(s.N), s.Live == s.N ? "matches, all saved before kick-off" : s.Live == 0 ? "matches, reconstructed from pre-match data" : $"matches, {Js.Num(s.Live)} saved before kick-off, the rest reconstructed"));
        var ofAll = (right, $"right result over every match. Always picking home: {home}");
        return calls >= Enough
            ? new("stats-say", "When the model is sure", $"{Js.Num((long)Math.Round(came))} of {Js.Num((long)calls)}", "sure things won", $"Every team it gave {(bar == 0.8 ? "an" : "a")} {Home.PctText(bar, 0)} chance or better.", [ofAll, .. rest])
            : new("stats-say", "Every match marked", right, "right results", $"Always picking the home team: {home}.", rest);
    }
}
