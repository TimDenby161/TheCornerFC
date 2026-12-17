using System.Text.Json;

namespace TheCornerFC.Web.Site;

// The transfer planner's team for any signed-in visitor (owner's decision 2026-12-13: the planner is
// free for signed-in accounts): squad, selling prices, bank, free transfers and chips, worked out from
// FPL's public answers as the FPL job does for the owner's own team (thecornerfc/fantasy_games/fpl_team.py,
// team_payload: keep the two in step). Only FPL's player ids go back: the browser matches them to the
// points document by each player's fpl_id. Reading is kept apart from asking, so it can be tested.
public static class FplTeam
{
    public const int MaxFreeTransfers = 5;
    // the planner reads the same names as the FPL job's team doc (next_event, free_transfers, fpl_team)
    public static readonly JsonSerializerOptions Json = new(JsonSerializerDefaults.Web) { PropertyNamingPolicy = JsonNamingPolicy.SnakeCaseLower };
    // chips that keep banked free transfers (FPL's rules since 2024/25)
    static readonly HashSet<string> TransferChips = ["wildcard", "freehit"];
    static readonly Dictionary<int, string> Positions = new() { [1] = "G", [2] = "D", [3] = "M", [4] = "F" };

    public sealed record Player(int Fpl, string Name, string? Pos, int? FplTeam, int Price, int Sell, string? Status, int? Chance);
    public sealed record Move(int Out, int In, string? OutName, string? InName);
    public sealed record Chip(string Name, int Start, int Stop, int? Played);
    public sealed record Doc(int Entry, string Name, int Season, int NextEvent, DateTimeOffset NextDeadline, int Bank,
        int FreeTransfers, int? OverallPoints, int? OverallRank, IReadOnlyList<Chip> Chips, IReadOnlyList<Move> Made, IReadOnlyList<Player> Squad);

    static int? Int(JsonElement o, string k) =>
        o.ValueKind == JsonValueKind.Object && o.TryGetProperty(k, out var v) && v.ValueKind == JsonValueKind.Number && v.TryGetInt32(out var i) ? i : null;
    static string? Str(JsonElement o, string k) =>
        o.ValueKind == JsonValueKind.Object && o.TryGetProperty(k, out var v) && v.ValueKind == JsonValueKind.String ? v.GetString() : null;
    static IEnumerable<JsonElement> Arr(JsonElement o, string k) =>
        o.ValueKind == JsonValueKind.Object && o.TryGetProperty(k, out var v) && v.ValueKind == JsonValueKind.Array ? v.EnumerateArray() : [];
    static IEnumerable<JsonElement> Arr(JsonElement a) => a.ValueKind == JsonValueKind.Array ? a.EnumerateArray() : [];

    // FPL keeps half of any rise (rounded down to £0.1m) and passes on every fall
    public static int SellingPrice(int now, int bought) => now <= bought ? now : bought + (now - bought) / 2;

    // Free transfers for the week after the last one played: 1 from the week after the first, +1 a
    // week up to the most, less those used (hits don't go below zero); a Wildcard or Free Hit week
    // keeps what was banked
    public static int FreeTransfers(JsonElement history, int startedEvent)
    {
        var chips = Arr(history, "chips").Where(c => Int(c, "event") is not null)
            .GroupBy(c => Int(c, "event")!.Value).ToDictionary(g => g.Key, g => Str(g.First(), "name"));
        int? ft = null;
        foreach (var w in Arr(history, "current").Where(w => Int(w, "event") is not null).OrderBy(w => Int(w, "event")))
        {
            var ev = Int(w, "event")!.Value;
            if (ev <= startedEvent) { ft = 1; continue; }
            ft ??= 1;
            if (chips.TryGetValue(ev, out var chip) && chip is not null && TransferChips.Contains(chip)) continue;
            ft = Math.Min(MaxFreeTransfers, Math.Max(ft.Value - (Int(w, "event_transfers") ?? 0), 0) + 1);
        }
        return ft is null or 0 ? 1 : ft.Value;
    }

    // The gameweeks with their deadlines, in order
    public static List<(int Id, DateTimeOffset Deadline)> Weeks(JsonElement bootstrap) =>
        [.. Arr(bootstrap, "events")
            .Select(e => (Id: Int(e, "id"), At: DateTimeOffset.TryParse(Str(e, "deadline_time"), out var d) ? d : (DateTimeOffset?)null))
            .Where(e => e.Id is not null && e.At is not null).Select(e => (e.Id!.Value, e.At!.Value)).OrderBy(e => e.Item1)];

    // The season's start year (2026 = 2026/27), from the first deadline
    public static int Season(IReadOnlyList<(int Id, DateTimeOffset Deadline)> weeks)
    {
        var first = weeks.Min(w => w.Deadline);
        return first.Month >= 6 ? first.Year : first.Year - 1;
    }

    // Each chip this season with its window and the week it was played (null: not played)
    public static List<Chip> Chips(JsonElement bootstrap, JsonElement history)
    {
        var used = Arr(history, "chips").Select(c => (Name: Str(c, "name"), Event: Int(c, "event"))).ToList();
        return [.. Arr(bootstrap, "chips")
            .Select(c => (Name: Str(c, "name"), Start: Int(c, "start_event"), Stop: Int(c, "stop_event"), Id: Int(c, "id") ?? 0))
            .Where(c => c.Name is not null && c.Start is not null && c.Stop is not null)
            .OrderBy(c => c.Start).ThenBy(c => c.Id)
            .Select(c => new Chip(c.Name!, c.Start!.Value, c.Stop!.Value,
                used.Where(u => u.Name == c.Name && u.Event >= c.Start && u.Event <= c.Stop).Select(u => u.Event).FirstOrDefault()))];
    }

    // The team as it stands for the next deadline. picks: the latest gameweek's (the one before a Free
    // Hit, whose squad goes back); transfers already made for the next gameweek are applied, as FPL has.
    // Null when no deadline is ahead (the season is over).
    public static Doc? Build(JsonElement bootstrap, JsonElement entry, JsonElement history, JsonElement transfers, JsonElement picks, DateTimeOffset now)
    {
        var weeks = Weeks(bootstrap);
        if (weeks.Count == 0) return null;
        var ahead = weeks.Where(w => w.Deadline > now).ToList();
        if (ahead.Count == 0) return null;
        var next = ahead.MinBy(w => w.Deadline);
        var elements = Arr(bootstrap, "elements").Where(e => Int(e, "id") is not null).ToDictionary(e => Int(e, "id")!.Value);
        var squad = Arr(picks, "picks").OrderBy(p => Int(p, "position") ?? 99).Select(p => Int(p, "element")).OfType<int>().ToList();
        var bank = picks.ValueKind == JsonValueKind.Object && picks.TryGetProperty("entry_history", out var eh) ? Int(eh, "bank") ?? 0 : 0;
        var all = Arr(transfers).OrderBy(t => Str(t, "time") ?? "", StringComparer.Ordinal).ToList();
        var bought = new Dictionary<int, int>();
        foreach (var t in all)
            if (Int(t, "element_in") is { } i && Int(t, "element_in_cost") is { } c) bought[i] = c;
        var made = all.Where(t => Int(t, "event") == next.Id).ToList();
        foreach (var t in made)
        {
            var at = squad.IndexOf(Int(t, "element_out") ?? -1);
            if (at < 0 || Int(t, "element_in") is not { } inn) continue;
            squad[at] = inn;
            bank += (Int(t, "element_out_cost") ?? 0) - (Int(t, "element_in_cost") ?? 0);
        }
        string? NameOf(int? id) => id is { } x && elements.TryGetValue(x, out var e) ? Str(e, "web_name") : null;
        Player? Of(int fid)
        {
            if (!elements.TryGetValue(fid, out var e)) return null;
            var price = Int(e, "now_cost") ?? 0;
            var paid = bought.TryGetValue(fid, out var b) ? b : price - (Int(e, "cost_change_start") ?? 0);
            return new Player(fid, Str(e, "web_name") ?? $"Player {fid}", Positions.GetValueOrDefault(Int(e, "element_type") ?? 0),
                Int(e, "team"), price, SellingPrice(price, paid), Str(e, "status"), Int(e, "chance_of_playing_next_round"));
        }
        return new Doc(
            Int(entry, "id") ?? 0, Str(entry, "name") ?? "", Season(weeks), next.Id, next.Deadline, bank,
            FreeTransfers(history, Int(entry, "started_event") ?? 1),
            Int(entry, "summary_overall_points"), Int(entry, "summary_overall_rank"),
            Chips(bootstrap, history),
            [.. made.Select(t => new Move(Int(t, "element_out") ?? 0, Int(t, "element_in") ?? 0, NameOf(Int(t, "element_out")), NameOf(Int(t, "element_in"))))],
            [.. squad.Select(Of).OfType<Player>()]);
    }
}
