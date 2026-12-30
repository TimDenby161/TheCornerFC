using System.Text.Json;
using TheCornerFC.Web.Data;

namespace TheCornerFC.Web.Site;

// What a player is like: each quality that matters in his position against the others who play
// there in his league (thecornerfc/publish/site_traits.py; guide/player-qualities.md). In the same
// field as his skill scores, so for subscribers as they are.
public static class PlayerQualities
{
    // Place: where that puts him among Peers others
    public sealed record Line(string Key, string Label, string Tip, int Mark, int Place, bool Chancy);
    // Say: him in a sentence or two. Often: how much he does the things where little isn't bad
    // (the best defenders often tackle least)
    public sealed record View(string Say, string Pool, string League, int Peers, List<Line> Lines, List<(string Word, string What)> Often, string? Forward, List<string> Lately);

    // Chancy: repeats too little from season to season to be called a trait, so shown only for keepers
    static readonly Dictionary<string, (string Label, string Tip, bool Chancy)> Labels = new()
    {
        ["threat"] = ("Shooting", "the chances he gets", false),
        ["finishing"] = ("Finishing", "goals against the chances he gets", true),
        ["creating"] = ("Creating chances", "passes that lead to a shot", false),
        ["dribbling"] = ("Dribbling", "men beaten", false),
        ["on_ball"] = ("On the ball", "passes he plays", false),
        ["security"] = ("Keeping the ball", "how rarely a pass or dribble loses it", false),
        ["duels"] = ("Strength", "share of his duels won, on the ground and in the air", false),
        ["hard_to_pass"] = ("Hard to dribble past", "how rarely he is dribbled past", false),
        ["def_work"] = ("Working back", "tackles, interceptions and blocks", false),
        ["discipline"] = ("Clean, few fouls", "how rarely he fouls", false),
        ["lasts"] = ("Lasting the match", "starts that go 85 minutes or more", true),
        ["saving"] = ("Shot stopping", "share of shots on target saved", true),
        ["prevented"] = ("Goals prevented", "goals let in against the chances faced", true),
        ["distribution"] = ("Passing", "passes completed", false),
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

    static readonly (string Key, string What)[] HowOften = [("tackling", "tackles"), ("reading", "intercepts"), ("blocking", "blocks")];

    // ---- him in words: his two best qualities and his worst
    // Top: "No other striker in the league …"; Good: "one of the best … at …"; Bad: a sentence of its own
    static readonly Dictionary<string, (string Top, string Good, string Bad)> Words = new()
    {
        ["threat"] = ("gets more chances", "getting chances", "He rarely gets a chance to score."),
        ["creating"] = ("makes more chances for others", "making chances", "He rarely makes chances for others."),
        ["dribbling"] = ("beats more men", "dribbling", "He rarely beats a man."),
        ["on_ball"] = ("sees more of the ball", "getting on the ball", "He doesn’t see much of the ball."),
        ["security"] = ("loses the ball less", "keeping the ball", "He gives the ball away a lot."),
        ["duels"] = ("wins more of his duels", "winning duels", "He loses a lot of his duels."),
        ["hard_to_pass"] = ("gets dribbled past less", "not getting dribbled past", "He gets dribbled past a lot."),
        ["def_work"] = ("works back more", "working back", "He rarely works back."),
        ["discipline"] = ("fouls less", "staying clean", "He gives away a lot of fouls."),
        ["saving"] = ("saves more of the shots he faces", "saving shots", "He has saved fewer shots than most."),
        ["prevented"] = ("stops more than he should", "stopping goals", "He has let in more than he should."),
        ["distribution"] = ("finds a teammate more often", "passing", "He misplaces a lot of passes."),
    };
    public static string Say(List<Line> best, string one, string many, string league)
    {
        var known = best.Where(l => Words.ContainsKey(l.Key)).ToList();
        string Two(IEnumerable<string> w, string join) => string.Join(join, w.Take(2));
        var top = known.Where(l => l.Place == 1).ToList();
        var good = known.Where(l => l.Mark >= 85).ToList();
        var fair = known.Where(l => l.Mark >= 65).ToList();
        var say = top.Count > 0 ? $"No other {one} in {league} {Two(top.Select(l => Words[l.Key].Top), " or ")}."
            : good.Count > 0 ? $"One of the best {many} in {league} at {Two(good.Select(l => Words[l.Key].Good), " and ")}."
            : fair.Count > 0 ? $"Better than most {many} in {league} at {Two(fair.Select(l => Words[l.Key].Good), " and ")}."
            : $"No better than most {many} in {league} at anything we score.";
        return known.Count > 1 && known.MinBy(l => l.Mark) is { Mark: <= 20 } worst ? $"{say} {Words[worst.Key].Bad}" : say;
    }

    public static View? Of(Player p, SiteDoc site, bool paywall)
    {
        if (paywall || p.Locked || p.Skills is not { } data || !data.TryGetValue("q_peers", out var peers) || !data.TryGetValue("q_league", out var league)) return null;
        var group = p.Position is { } pos ? Names.GroupOf.GetValueOrDefault(pos) : null;
        if (group is null) return null;
        var lines = Labels.Where(n => data.ContainsKey("q_" + n.Key))
            .Where(n => group == "GK" || !n.Value.Chancy)
            // (tackles, interceptions and blocks together say nothing about how good a defender is)
            .Where(n => n.Key != "def_work" || group is not ("CB" or "FB" or "WB"))
            .Select(n => { var mark = Math.Clamp((int)data["q_" + n.Key], 0, 100); return new Line(n.Key, n.Value.Label, n.Value.Tip, mark, 1 + Js.RoundInt((100 - mark) / 100.0 * peers), n.Value.Chancy); })
            .OrderByDescending(l => l.Mark).ToList();
        if (lines.Count == 0) return null;
        var often = HowOften.Where(h => data.ContainsKey("q_" + h.Key)).Select(h => (data["q_" + h.Key] switch { >= 65 => "Often", >= 35 => "Sometimes", _ => "Rarely" }, h.What)).ToList();
        var wide = data.GetValueOrDefault("q_wide") > 0;
        var one = wide ? group is "DM" or "CM" ? "central or defensive midfielder" : "winger or attacking midfielder"
            : group switch { "FB" or "WB" => "full-back", "GK" => "goalkeeper", _ => PlayerSummary.Position(group == "W" ? "LW" : group) };
        var pool = wide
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
        var where = site.LeagueShort((int)league);
        return new(Say(lines, one, pool, PlayerSummary.The(where)), pool, where, (int)peers, lines, often, forward, lately);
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
