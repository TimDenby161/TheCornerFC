using System.Globalization;
using TheCornerFC.Web.Data;

namespace TheCornerFC.Web.Site;

// Descriptive rates among regulars in the same role. These do not feed Ability.
public static class PlayerProfile
{
    public sealed record Metric(string Label, int Percentile, int Peers, double? Rate);
    public sealed record View(int Minutes, int Apps, string Last, List<Metric> Lines);

    static readonly (string Key, string Label)[] Outfield =
    [
        ("goals", "Goals"), ("shots_on", "Shots on target"), ("key_passes", "Key passes"),
        ("assists", "Assists"), ("passes", "Passes attempted"), ("pass_acc", "Pass completion %"),
        ("dribbles_won", "Successful dribbles"), ("dribble_pct", "Dribble success %"),
        ("duels_won", "Duels won"), ("duels_pct", "Duel win %"), ("tackles", "Tackles"),
        ("interceptions", "Interceptions"), ("blocks", "Blocks"), ("dribbled_past", "Dribbled past ↓")
    ];
    static readonly (string Key, string Label)[] Keeper =
    [
        ("save_pct", "Save %"), ("conceded", "Goals conceded ↓"),
        ("passes", "Passes attempted"), ("pass_acc", "Pass completion %")
    ];

    public static View? Of(Player player, bool paywall)
    {
        if (paywall || player.Locked || player.Skills is not { } data ||
            !data.TryGetValue("recent_mins", out var mins) || !data.TryGetValue("recent_apps", out var apps)) return null;
        var last = DateOnly.TryParseExact(data.GetValueOrDefault("recent_last").ToString(CultureInfo.InvariantCulture),
            "yyyyMMdd", CultureInfo.InvariantCulture, DateTimeStyles.None, out var day) ? day.ToString("d MMM yyyy", Js.British) : "";
        var keeper = player.Position is { } pos && Names.GroupOf.GetValueOrDefault(pos) == "GK";
        var lines = new List<Metric>();
        foreach (var (key, label) in keeper ? Keeper : Outfield)
        {
            if (data.TryGetValue("pct_" + key, out var pct) && data.TryGetValue("n_" + key, out var n))
                lines.Add(new(label, (int)pct, (int)n, data.TryGetValue("rate_" + key, out var rate) ? rate : null));
        }
        return new((int)mins, (int)apps, last, lines);
    }
}
