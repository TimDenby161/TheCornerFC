using System.Text.Json;

namespace TheCornerFC.Web.Site;

// How a team's past transfers turned out, for the transfer planner's Past transfers (owner's request
// 2026-12-23): in each gameweek played, who went out and who came in, what each scored that week, and
// since then for as long as the new player was kept. Worked out from FPL's public answers; reading is
// kept apart from asking (FplSquadClient.HistoryFor), so it can be tested.
public static class FplHistory
{
    // Out and In: the week's points; OutAll and InAll: from that week to the last one he was kept; Weeks: how many
    public sealed record Swap(string OutName, string InName, int Out, int In, int OutAll, int InAll, int Weeks, bool Kept);
    // Cost: points paid for transfers beyond the free ones. Live: the gameweek is still being played
    public sealed record Week(int Gw, int Cost, string? Chip, bool Live, IReadOnlyList<Swap> Swaps);

    static int? Int(JsonElement o, string k) =>
        o.ValueKind == JsonValueKind.Object && o.TryGetProperty(k, out var v) && v.ValueKind == JsonValueKind.Number && v.TryGetInt32(out var i) ? i : null;
    static string? Str(JsonElement o, string k) =>
        o.ValueKind == JsonValueKind.Object && o.TryGetProperty(k, out var v) && v.ValueKind == JsonValueKind.String ? v.GetString() : null;
    static bool Yes(JsonElement o, string k) => o.ValueKind == JsonValueKind.Object && o.TryGetProperty(k, out var v) && v.ValueKind == JsonValueKind.True;
    static IEnumerable<JsonElement> Arr(JsonElement a) => a.ValueKind == JsonValueKind.Array ? a.EnumerateArray() : [];
    static IEnumerable<JsonElement> Arr(JsonElement o, string k) => o.ValueKind == JsonValueKind.Object && o.TryGetProperty(k, out var v) ? Arr(v) : [];

    // The gameweeks under way or over, in order: finished ones' points no longer change
    public static List<(int Id, bool Finished)> Played(JsonElement bootstrap, DateTimeOffset now) =>
        [.. Arr(bootstrap, "events").Where(e => Int(e, "id") is not null && DateTimeOffset.TryParse(Str(e, "deadline_time"), out var d) && d <= now)
            .Select(e => (Int(e, "id")!.Value, Yes(e, "finished"))).OrderBy(e => e.Item1)];

    // Each player's points in one gameweek (event/{gw}/live)
    public static Dictionary<int, int> Points(JsonElement live) =>
        Arr(live, "elements").Where(e => Int(e, "id") is not null).ToDictionary(e => Int(e, "id")!.Value, e => e.TryGetProperty("stats", out var s) ? Int(s, "total_points") ?? 0 : 0);

    // A week's transfers in the order made, as squad changes: a player bought and sold again that week
    // counts from the one first sold, and one sold and bought back not at all
    public static List<(int Out, int In)> Net(IEnumerable<(int Out, int In)> moves)
    {
        var net = new List<(int Out, int In)>();
        foreach (var (o, i) in moves)
        {
            var (from, to) = (o, i);
            var at = net.FindIndex(m => m.In == o);
            if (at >= 0) { from = net[at].Out; net.RemoveAt(at); }
            var back = net.FindIndex(m => m.Out == i);
            if (back >= 0) { to = net[back].In; net.RemoveAt(back); }
            if (from != to) net.Add((from, to));
        }
        return net;
    }

    // Newest gameweek first. points: each played gameweek's points by player
    public static List<Week> Build(JsonElement bootstrap, JsonElement history, JsonElement transfers,
        IReadOnlyList<(int Id, bool Finished)> played, IReadOnlyDictionary<int, Dictionary<int, int>> points)
    {
        var names = Arr(bootstrap, "elements").Where(e => Int(e, "id") is not null).ToDictionary(e => Int(e, "id")!.Value, e => Str(e, "web_name") ?? "");
        var chips = Arr(history, "chips").Where(c => Int(c, "event") is not null).GroupBy(c => Int(c, "event")!.Value).ToDictionary(g => g.Key, g => Str(g.First(), "name"));
        var costs = Arr(history, "current").Where(w => Int(w, "event") is not null).ToDictionary(w => Int(w, "event")!.Value, w => Int(w, "event_transfers_cost") ?? 0);
        var byWeek = Arr(transfers).Where(t => Int(t, "event") is not null && Int(t, "element_out") is not null && Int(t, "element_in") is not null)
            .OrderBy(t => Str(t, "time") ?? "", StringComparer.Ordinal).GroupBy(t => Int(t, "event")!.Value)
            .ToDictionary(g => g.Key, g => Net(g.Select(t => (Int(t, "element_out")!.Value, Int(t, "element_in")!.Value))));
        int Of(int gw, int player) => points.TryGetValue(gw, out var p) ? p.GetValueOrDefault(player) : 0;
        string Name(int id) => names.GetValueOrDefault(id) ?? $"Player {id}";
        var out_ = new List<Week>();
        foreach (var (gw, finished) in played.Reverse())
        {
            if (!byWeek.TryGetValue(gw, out var moves) || moves.Count == 0) continue;
            var freeHit = chips.GetValueOrDefault(gw) == "freehit";
            var swaps = moves.Select(m =>
            {
                // a Free Hit's squad goes back after its week; otherwise he is kept until a later week sells
                // him (a Free Hit in between only lends him out)
                var sold = byWeek.Where(w => w.Key > gw && chips.GetValueOrDefault(w.Key) != "freehit" && w.Value.Any(x => x.Out == m.In)).Select(w => w.Key).DefaultIfEmpty(int.MaxValue).Min();
                var span = played.Select(p => p.Id).Where(id => id >= gw && (freeHit ? id == gw : id < sold)).ToList();
                return new Swap(Name(m.Out), Name(m.In), Of(gw, m.Out), Of(gw, m.In), span.Sum(id => Of(id, m.Out)), span.Sum(id => Of(id, m.In)),
                    span.Count, !freeHit && !played.Any(p => p.Id >= sold));
            }).ToList();
            out_.Add(new Week(gw, costs.GetValueOrDefault(gw), chips.GetValueOrDefault(gw), !finished, swaps));
        }
        return out_;
    }
}
