using System.Globalization;
using TheCornerFC.Web.Data;

namespace TheCornerFC.Web.Site;

// Descriptive rates among regulars in the same role. These do not feed Ability.
public static class PlayerProfile
{
    public sealed record Metric(string Label, int Percentile, int Peers, double? Rate, int? AgePercentile, int? AgePeers, bool Style);
    public sealed record View(int Minutes, int Apps, string Last, List<Metric> Lines, int? RoleMinutes,
        string Confidence, string Reason)
    {
        public IEnumerable<Metric> Performance => Lines.Where(m => !m.Style);
        public IEnumerable<Metric> Style => Lines.Where(m => m.Style);
    }

    public static DateOnly? MatchDate(int? value) =>
        DateOnly.TryParseExact(value?.ToString(CultureInfo.InvariantCulture), "yyyyMMdd", CultureInfo.InvariantCulture,
            DateTimeStyles.None, out var date) ? date : null;

    // A transparent evidence guide for the comparison, not a probability of being right.
    public static (string Level, string Reason) Evidence(int mins, int? roleMins, DateOnly? last, DateOnly today)
    {
        if (mins < 900) return ("Limited", "Fewer than 900 minutes.");
        if (last is null || last > today) return ("Unknown", "No reliable match date.");
        if (today.DayNumber - last.Value.DayNumber > 45)
            return ("Dated", "The last recorded appearance was over 45 days ago.");
        if (roleMins is null) return ("Unknown", "Starting roles are unavailable.");
        if (roleMins * 2 < mins) return ("Limited", "Less than half the sample came from starts in this role.");
        if (mins < 1350) return ("Moderate", "Fewer than 1,350 minutes.");
        return ("Stronger", "At least 1,350 minutes with recent evidence in this role.");
    }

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
        var last = MatchDate((int)data.GetValueOrDefault("recent_last"));
        int? roleMins = data.TryGetValue("role_mins", out var role) ? (int)role : null;
        var confidence = Evidence((int)mins, roleMins, last, DateOnly.FromDateTime(DateTime.UtcNow));
        var keeper = player.Position is { } pos && Names.GroupOf.GetValueOrDefault(pos) == "GK";
        var lines = new List<Metric>();
        foreach (var (key, label) in keeper ? Keeper : Outfield)
        {
            if (data.TryGetValue("pct_" + key, out var pct) && data.TryGetValue("n_" + key, out var n))
                lines.Add(new(label, (int)pct, (int)n, data.TryGetValue("rate_" + key, out var rate) ? rate : null,
                    data.TryGetValue("age_pct_" + key, out var ap) ? (int)ap : null,
                    data.TryGetValue("age_n_" + key, out var an) ? (int)an : null,
                    key is "passes" or "dribbles_won" or "tackles" or "interceptions" or "blocks" or "duels_won"));
        }
        return new((int)mins, (int)apps, last?.ToString("d MMM yyyy", Js.British) ?? "", lines,
            roleMins, confidence.Level, confidence.Reason);
    }
}
