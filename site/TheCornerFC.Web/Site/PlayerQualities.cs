using System.Text.Json;
using TheCornerFC.Web.Data;

namespace TheCornerFC.Web.Site;

// What a player is like: each quality that matters in his position against the others who play
// there in his league (thecornerfc/publish/site_traits.py; guide/player-qualities.md). In the same
// field as his skill scores, so for subscribers as they are.
public static class PlayerQualities
{
    public sealed record Line(string Label, string Tip, int Mark, string Word, bool Chancy);
    public sealed record View(string GroupName, string Pool, string League, int Peers, List<Line> Lines, string? Forward, List<string> Lately);

    // Chancy: repeats too little from season to season to be called a trait
    static readonly Dictionary<string, (string Label, string Tip, bool Chancy)> Labels = new()
    {
        ["threat"] = ("Goal threat", "the chances he gets", false),
        ["finishing"] = ("Finishing", "goals against the chances he gets", true),
        ["creating"] = ("Creating chances", "passes that lead to a shot", false),
        ["dribbling"] = ("Dribbling", "men beaten", false),
        ["on_ball"] = ("Involvement", "passes he plays", false),
        ["security"] = ("Keeping the ball", "how rarely a pass or dribble loses it", false),
        ["tackling"] = ("Tackling", "tackles he makes", false),
        ["reading"] = ("Reading the game", "interceptions", false),
        ["blocking"] = ("Blocking", "shots and passes blocked", false),
        ["duels"] = ("Duels", "share won, on the ground and in the air", false),
        ["hard_to_pass"] = ("Hard to get past", "how rarely he is dribbled past", false),
        ["def_work"] = ("Defensive work", "tackles, interceptions and blocks", false),
        ["discipline"] = ("Discipline", "how rarely he fouls", false),
        ["lasts"] = ("Lasting the match", "starts that go 85 minutes or more", true),
        ["saving"] = ("Shot stopping", "share of shots on target saved", true),
        ["prevented"] = ("Goals prevented", "goals let in against the chances faced", true),
        ["distribution"] = ("Distribution", "passes completed", false),
    };
    static readonly (string Key, string What)[] Changes =
    [
        ("threat", "the chances he gets"), ("creating", "the chances he creates"), ("dribbling", "men beaten"), ("on_ball", "passes played"),
        ("tackling", "tackles"), ("reading", "interceptions"),
    ];
    static readonly Dictionary<string, string> Roles = new()
    {
        ["GK"] = "goalkeeper", ["CB"] = "centre-back", ["LB"] = "left-back", ["RB"] = "right-back", ["LWB"] = "left wing-back", ["RWB"] = "right wing-back",
        ["DM"] = "defensive midfield", ["CM"] = "central midfield", ["AM"] = "attacking midfield", ["LM"] = "left midfield", ["RM"] = "right midfield",
        ["LW"] = "left wing", ["RW"] = "right wing", ["ST"] = "centre-forward",
    };

    static string Word(int mark) => mark switch { >= 85 => "Among the best", >= 65 => "Strong", >= 35 => "Average", >= 15 => "Below average", _ => "Weak" };

    public static View? Of(Player p, SiteDoc site, bool paywall)
    {
        if (paywall || p.Locked || p.Skills is not { } data || !data.TryGetValue("q_peers", out var peers) || !data.TryGetValue("q_league", out var league)) return null;
        var group = p.Position is { } pos ? Names.GroupOf.GetValueOrDefault(pos) : null;
        if (group is null) return null;
        var lines = Labels.Where(n => data.ContainsKey("q_" + n.Key))
            .Select(n => { var mark = Math.Clamp((int)data["q_" + n.Key], 0, 100); return new Line(n.Value.Label, n.Value.Tip, mark, Word(mark), n.Value.Chancy); })
            .OrderByDescending(l => l.Mark).ToList();
        if (lines.Count == 0) return null;
        var pool = data.GetValueOrDefault("q_wide") > 0
            ? group is "DM" or "CM" ? "central and defensive midfielders" : "wingers and attacking midfielders"
            : group switch
            {
                "GK" => "goalkeepers", "CB" => "centre-backs", "FB" or "WB" => "full-backs and wing-backs", "DM" => "defensive midfielders",
                "CM" => "central midfielders", "AM" => "attacking midfielders", "W" => "wingers", _ => "strikers",
            };
        string? forward = data.TryGetValue("q_forward", out var f)
            ? $"{(f >= 65 ? "More of an attacker" : f <= 35 ? "More of a defender" : "A balance of attack and defence")}: a bigger share of what he does is attacking than for {(int)f}% of {pool}. That is from his actions, not where he stands."
            : null;
        var lately = new List<string>();
        foreach (var (key, what) in Changes)
        {
            if (!data.TryGetValue("d_" + key, out var d)) continue;
            var text = $"{(d > 0 ? "Up" : "Down")} in his last 8 league games on the 20 before: {what}. {(Math.Abs(d) >= 30 ? "A clear change." : "It could be chance: most swings this size are.")}";
            if (key == "threat" && data.TryGetValue("d_service", out var side))
                text += $" His side had {(side > 0 ? "more" : "fewer")} shots on target too.";
            lately.Add(text);
        }
        return new(Names.GroupSingle.GetValueOrDefault(group) ?? group, pool, site.LeagueShort((int)league), (int)peers, lines, forward, lately);
    }

    // where he has started over the last 12 months, in words
    public static string? Plays(Dictionary<string, JsonElement[][]>? positions)
    {
        var rows = PlayerFiles.Roles(positions?.GetValueOrDefault("12m")).Where(r => Roles.ContainsKey(r.Role) && r.Minutes > 0).OrderByDescending(r => r.Minutes).ToList();
        var total = rows.Sum(r => r.Minutes);
        if (total <= 0) return null;
        var said = rows.Select(r => (Name: Roles[r.Role], Pct: Js.RoundInt(100 * r.Minutes / total))).Where(r => r.Pct > 0).ToList();
        if (said.Count == 1) return $"Every start with a known position in the last 12 months was at {said[0].Name}.";
        return $"Started in the last 12 months at {string.Join(", ", said.Select(r => $"{r.Name} ({r.Pct}%)"))}, by minutes.";
    }
}
