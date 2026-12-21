using System.Text.Json;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Tests;

// The tracker's research list (Site/ResearchBoard.cs): every model's changes ranked, the one answer
// at the top, and each model's track record from the changes shipped
public class ResearchBoardTests
{
    static string Change(string id, string model, string status, bool deployed = false, string? deployedOn = null, string? releasedIn = null,
        string? result = null, string events = "[]", string kind = "experiment") => $$"""
        {"id":"{{id}}","title":"Title {{id}}","model":"{{model}}","status":"{{status}}","stage":"{{status}}","deployed":{{(deployed ? "true" : "false")}},
         "deployed_on":{{(deployedOn is null ? "null" : $"\"{deployedOn}\"")}},"released_in":{{(releasedIn is null ? "null" : $"\"{releasedIn}\"")}},
         "kind":"{{kind}}","date":"2026-12-01","results":[{{result ?? ""}}],"events":{{events}}}
        """;
    static string Result(string metric, double delta, double baseline, double lo, double hi, string date = "2026-12-20", string evaluation = "backtest") =>
        $$"""{"evaluation":"{{evaluation}}","metric":"{{metric}}","delta":{{delta}},"n":1000,"baseline":{{baseline}},"interval":[{{lo}},{{hi}}],"date":"{{date}}"}""";

    static ModelDoc Doc(params string[] changes) => JsonSerializer.Deserialize<ModelDoc>($$"""
        {"generated_at":"2026-12-21T02:00:00+00:00","changes":[{{string.Join(",", changes)}}],
         "ideas":[{"id":"I-002","model":"match","title":"Second","why":"W2","test":"T2","source":"S","added":"2026-12-21","rank":2},
                  {"id":"I-001","model":"player","title":"First","why":"W1","test":"T1","source":"S","added":"2026-12-21","rank":1}]}
        """, Database.Json)!;

    static readonly DateTimeOffset Now = new(2026, 12, 21, 12, 0, 0, TimeSpan.Zero);

    [Fact]
    public void Proven_gains_on_any_model_are_ready_and_the_largest_share_comes_first()
    {
        var doc = Doc(
            Change("MC-0001", "match", "Proposed", result: Result("log_loss", -0.001, 1.0, -0.002, -0.0005)),          // 0.10% better
            Change("MC-0002", "player", "Proposed", result: Result("mae", -0.05, 2.5, -0.08, -0.02)),                 // 2.00% better
            Change("MC-0003", "player", "Proposed", result: Result("mae", -0.05, 2.5, -0.08, -0.02, evaluation: "development")));
        var b = ResearchBoard.Of(doc, null, Now);
        Assert.Equal(["MC-0002", "MC-0001"], b.Ready.Select(i => i.Id));
        Assert.Equal("Proven 2.00% better: historical backtest on 1,000 rows", b.Ready[0].Evidence);
        Assert.Equal("Proven 0.10% better: historical backtest on 1,000 matches", b.Ready[1].Evidence);
        Assert.Equal("Players", b.Ready[0].Model);
        // a figure from the matches it was built on proves nothing yet
        Assert.Equal("MC-0003", Assert.Single(b.Testing).Id);
        Assert.True(b.Verdict.Better);
        Assert.Equal("Yes: 2 changes are proven better than what is live.", b.Verdict.Headline);
        Assert.StartsWith("Best: A2 · Title MC-0002 (Players), 2.00% better. Releasing it is your call.", b.Verdict.Note);
    }

    [Fact]
    public void A_test_with_no_gain_a_worse_one_and_a_rejection_are_ruled_out_with_their_reason()
    {
        var doc = Doc(
            Change("MC-0001", "player", "Proposed", result: Result("other", 0.0006, 0.27, 0.0005, 0.0008)),
            Change("MC-0002", "match", "Proposed", result: Result("log_loss", -0.0001, 1.0, -0.001, 0.0008)),
            Change("MC-0003", "lineup", "Rejected", result: Result("accuracy", 0.01, 0.6, 0.002, 0.02),
                events: """[{"type":"decision","date":"2026-12-20","status":"Rejected","reason":"Owner: too costly to run"}]"""));
        var b = ResearchBoard.Of(doc, null, Now);
        Assert.Empty(b.Ready);
        Assert.Equal(["MC-0001", "MC-0002", "MC-0003"], b.RuledOut.Select(i => i.Id).Order());
        Assert.Equal("Made it worse", b.RuledOut.First(i => i.Id == "MC-0001").Reason);
        Assert.Equal("worse", b.RuledOut.First(i => i.Id == "MC-0001").Mark);
        Assert.Equal("No proven gain", b.RuledOut.First(i => i.Id == "MC-0002").Reason);
        Assert.Equal("Owner: too costly to run", b.RuledOut.First(i => i.Id == "MC-0003").Reason);
        Assert.False(b.Verdict.Better);
        Assert.Equal("Not yet: nothing tested beats what is live.", b.Verdict.Headline);
        Assert.Equal("3 changes tested in the last 30 days, 3 ruled out. Next to test: First (Players).", b.Verdict.Note);
        // the queue, first to test first
        Assert.Equal(["I-001", "I-002"], b.Next.Select(i => i.Id));
    }

    [Fact]
    public void The_track_record_counts_each_shipped_change_once_through_the_experiment_released_inside_it()
    {
        var doc = Doc(
            Change("MC-0010", "player", "Accepted", releasedIn: "MC-0011", result: Result("mae", -0.05, 2.5, -0.08, -0.02)),   // 2.00%
            Change("MC-0011", "player", "Accepted", deployed: true, deployedOn: "2026-12-21", kind: "production change"),
            Change("MC-0012", "player", "Accepted", deployed: true, deployedOn: "2026-10-01", kind: "production change",
                result: Result("mae", -0.025, 2.5, -0.04, -0.01, date: "2026-09-30")),                                        // 1.00%
            Change("MC-0013", "match", "Accepted", deployed: true, deployedOn: "2026-11-01", kind: "production change"));
        var b = ResearchBoard.Of(doc, null, Now);
        var players = b.Track.First(t => t.Model == "Players");
        Assert.Equal(2, players.Shipped);
        Assert.Equal(2, players.Measured);
        Assert.Equal("3.00% better", players.Better);
        Assert.Equal("2026-10-01", players.First);
        Assert.Equal(1, players.Recent);
        var scores = b.Track.First(t => t.Model == "Scores");
        Assert.Equal("Not measured", scores.Better);
        // all three are in the model, none on the list to decide
        Assert.Equal(4, b.InModel.Count);
        Assert.Empty(b.Ready);
    }
}
