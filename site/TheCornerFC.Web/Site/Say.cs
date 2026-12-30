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
}
