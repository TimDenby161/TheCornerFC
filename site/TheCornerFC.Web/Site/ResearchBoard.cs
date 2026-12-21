using System.Text.Json;

namespace TheCornerFC.Web.Site;

// The Model Change Tracker as a research list (owner's request 2026-12-21: "tell me how I can make
// the model better"): one answer at the top (is anything tested better than what is live?), how much
// the changes shipped this way have improved each model, then every idea in rank order: proven better
// and waiting for the owner, being tested, next to test (the research queue, experiments/ideas.json),
// ruled out, and already in the model. Every model's changes count, whatever their measure: a
// change's gain is its strongest test's, as a share of where that test started.
public static class ResearchBoard
{
    public static readonly Dictionary<string, string> ModelNames = new()
    {
        ["match"] = "Scores", ["player"] = "Players", ["lineup"] = "Line-ups", ["fantasy"] = "Fantasy points",
        ["club"] = "Club ranks", ["national"] = "National teams", ["betting"] = "Betting",
    };
    public static string ModelName(string? model) => model is null ? "Other" : ModelNames.GetValueOrDefault(model, model);

    // One change on the list. Share: its gain as a share of where its test started (plus is better),
    // where that is known; Evidence: what its strongest test showed, in words
    public sealed record Item(string Id, string Short, string Title, string Model, string Evidence, double? Share, string Mark, string? Reason, string? Date);
    public sealed record Verdict(bool Better, string Headline, string Note);
    public sealed record TrackRow(string Model, int Shipped, int Measured, string Better, string First, string Last, int Recent);
    public sealed record Board(Verdict Verdict, List<TrackRow> Track, List<Item> Ready, List<Item> Testing, List<ModelDoc.Idea> Next,
        List<Item> RuledOut, List<Item> InModel, int TestedRecently, int RuledOutRecently);

    // The strongest result a change has: log loss where it has one (the match model's measure), else
    // its strongest kind of evidence on any measure, the first recorded of those
    public static ModelDoc.Result? Strongest(ModelDoc.Change c) =>
        ModelRecord.Headline(c) ?? (c.Results ?? []).OrderBy(r => ModelRecord.Rank.GetValueOrDefault(r.Evaluation, 99)).FirstOrDefault();

    // A result's gain as a share of where it started, plus is better; null where the start isn't recorded
    public static double? ShareOf(ModelDoc.Result r) =>
        r.Baseline is { } b && b != 0 ? ModelRecord.Gain(r.Metric, r.Delta) / Math.Abs(b) : null;

    static string Pct(double share) => $"{Js.ToFixed(Math.Abs(100 * share), 2)}%";

    // The last decision's reason, where one was recorded
    static string? Reason(ModelDoc.Change c)
    {
        string? reason = null;
        foreach (var e in c.Events ?? [])
            if (e.ValueKind == JsonValueKind.Object && e.TryGetProperty("type", out var t) && t.GetString() == "decision"
                && e.TryGetProperty("reason", out var r) && r.ValueKind == JsonValueKind.String)
                reason = r.GetString();
        return reason;
    }

    static string Evidence(ModelDoc.Result r)
    {
        var tone = ModelRecord.Tone(r);
        var share = ShareOf(r);
        var kind = ModelRecord.EvaluationLabels.GetValueOrDefault(r.Evaluation, "Test").ToLowerInvariant();
        var on = r.N is { } n && n != 0 ? $" on {Js.Num(n)} {(r.Metric is "log_loss" or "brier" or "rps" or "accuracy" ? "matches" : "rows")}" : "";
        var what = tone == "better" ? share is { } s ? $"Proven {Pct(s)} better" : "Proven better"
            : tone == "worse" ? share is { } w ? $"Proven {Pct(w)} worse" : "Proven worse"
            : share is { } u ? $"No proven gain ({(u >= 0 ? Pct(u) + " better" : Pct(u) + " worse")}, within the noise)" : "No proven gain";
        return $"{what}: {kind}{on}";
    }

    public static Board Of(ModelDoc doc, ModelDoc.LiveDoc? live, DateTimeOffset now)
    {
        var since = now.AddDays(-30).ToString("yyyy-MM-dd");
        List<Item> ready = [], testing = [], ruledOut = [], inModel = [];
        foreach (var c in doc.Changes)
        {
            var r = Strongest(c);
            var standing = ModelRecord.LiveStanding(live, c.Id);
            var liveBetter = standing.Record?.Verdict == "better";
            var liveWorse = standing.Record?.Verdict == "worse";
            var tone = r is null ? "unclear" : ModelRecord.Tone(r);
            var share = r is null ? null : ShareOf(r);
            var evidence = r is not null ? Evidence(r) : standing.Record is not null ? standing.Text : c.Kind == "production change" ? "Waiting to go live" : "Registered; no result yet";
            if (standing.Record is not null && r is not null) evidence += $". Live: {standing.Text.ToLowerInvariant()}";
            Item Make(string mark, string? reason = null) =>
                new(c.Id, ModelRecord.ShortId(c.Id), c.Title, ModelName(c.Model), evidence, share, mark, reason, r?.Date ?? c.Date);
            if (ModelRecord.InProduction(c)) { inModel.Add(Make("none", c.DeployedOn is { } on ? $"Live since {on[..Math.Min(10, on.Length)]}" : c.Stage)); continue; }
            if (c.Status is "Rejected" or "Reverted") { ruledOut.Add(Make("worse", Reason(c) ?? c.Status)); continue; }
            if (liveWorse) { ruledOut.Add(Make("worse", "Proven worse on live matches")); continue; }
            if (liveBetter || (r is not null && r.Evaluation != "development" && tone == "better"))
            {
                ready.Add(Make("ready", liveBetter ? "Proven on live matches" : c.Status == "Testing" ? "Proven on past matches; being confirmed on new ones" : "Proven on matches it was not built on"));
                continue;
            }
            // tested, with no gain to show and nothing still running: ruled out
            var running = standing.Record is not null || (c.Live ?? []).Count > 0;
            if (r is not null && r.Evaluation != "development" && !running) { ruledOut.Add(Make(tone == "worse" ? "worse" : "none", Reason(c) ?? (tone == "worse" ? "Made it worse" : "No proven gain"))); continue; }
            testing.Add(Make("none", running ? "On live matches" : r is null ? null : "Only measured on the matches it was built on"));
        }
        static List<Item> Best(IEnumerable<Item> items) => items.OrderByDescending(i => i.Share ?? double.NegativeInfinity).ThenBy(i => i.Id, StringComparer.Ordinal).ToList();
        static List<Item> Latest(IEnumerable<Item> items) => items.OrderByDescending(i => i.Date ?? "", StringComparer.Ordinal).ThenByDescending(i => i.Id, StringComparer.Ordinal).ToList();
        ready = Best(ready);
        var next = (doc.Ideas ?? []).OrderBy(i => i.Rank).ToList();
        var tested = doc.Changes.Count(c => Strongest(c) is { Date: { } d } && string.CompareOrdinal(d, since) >= 0);
        var ruledRecently = ruledOut.Count(i => i.Date is { } d && string.CompareOrdinal(d, since) >= 0);
        return new(VerdictOf(ready, next, tested, ruledRecently), Track(doc.Changes, since), ready, Latest(testing), next, Latest(ruledOut), Latest(inModel), tested, ruledRecently);
    }

    static Verdict VerdictOf(List<Item> ready, List<ModelDoc.Idea> next, int tested, int ruled)
    {
        var research = $"{tested} change{(tested == 1 ? "" : "s")} tested in the last 30 days, {ruled} ruled out.";
        var up = next.Count > 0 ? $" Next to test: {next[0].Title} ({ModelName(next[0].Model)})." : " The research queue is empty.";
        if (ready.Count == 0)
            return new(false, "Not yet: nothing tested beats what is live.", research + up);
        var best = ready[0];
        return new(true, $"Yes: {ready.Count} change{(ready.Count == 1 ? " is" : "s are")} proven better than what is live.",
            $"Best: {best.Short} · {best.Title} ({best.Model}){(best.Share is { } s ? $", {Pct(s)} better" : "")}. Releasing it is your call. " + research);
    }

    // How much the changes that went live have improved each model: how many shipped, and the sum of
    // their own tests' gains as shares (an experiment released inside a production change speaks for
    // it, so each gain is counted once). Different tests on different samples: a running tally, not a
    // measured total, and the page says so.
    static List<TrackRow> Track(List<ModelDoc.Change> changes, string since)
    {
        var byId = changes.ToDictionary(c => c.Id);
        var shipped = changes.Where(c => c.Deployed && c.DeployedOn is not null).ToList();
        return shipped.GroupBy(c => c.Model ?? "").Select(g =>
        {
            double total = 0;
            var measured = 0;
            foreach (var c in g)
            {
                // the change's own result, or that of each experiment released inside it
                var tests = new[] { c }.Concat(changes.Where(x => x.ReleasedIn == c.Id)).Select(Strongest).Where(r => r is not null && r.Evaluation != "development").ToList();
                var shares = tests.Select(r => ShareOf(r!)).Where(s => s is not null).Select(s => s!.Value).ToList();
                if (shares.Count == 0) continue;
                measured++;
                total += shares.Max();
            }
            var days = g.Select(c => c.DeployedOn![..Math.Min(10, c.DeployedOn!.Length)]).OrderBy(d => d, StringComparer.Ordinal).ToList();
            return new TrackRow(ModelName(g.Key == "" ? null : g.Key), g.Count(), measured,
                measured == 0 ? "Not measured" : $"{Pct(total)} {(total >= 0 ? "better" : "worse")}", days[0], days[^1],
                days.Count(d => string.CompareOrdinal(d, since) >= 0));
        }).OrderByDescending(t => t.Shipped).ThenBy(t => t.Model, StringComparer.Ordinal).ToList();
    }
}
