using System.Net;

namespace TheCornerFC.Web.Tests;

// Every change to the model, on How the models work (/methodology#changes), drawn from a stand-in
// "model" document; The Model (/model) was retired on 2026-12-14 and sends its visitors there
public class ModelPageTests
{
    const string Site = """{"generated_at":"2026-10-18T01:40:00+00:00","competitions":{"39":{"name":"Premier League","country":"England","type":"League"}},"teams":{"42":"Arsenal","63":"Leeds"}}""";
    const string Doc = """
        {"generated_at":"2026-10-18T01:40:00+00:00",
         "current":{"version":"match-prediction 9afa9ed","n":3359,"period":{"from":"2025-10-18","to":"2026-10-17"},"log_loss":0.9781,"brier":0.5803,"accuracy":0.512,
           "vs_market":{"n":1200,"model_log_loss":0.99,"market_log_loss":0.97}},
         "series":[],
         "changes":[
           {"id":"MC-0028","title":"Club ranks from line-ups","model":"match","status":"Accepted","stage":"Deployed to production","deployed":true,"deployed_on":"2026-10-14",
            "expected":{"metrics":[]},"results":[{"type":"result","evaluation":"backtest","metric":"log_loss","delta":-0.0021,"n":44383,"baseline":0.99,"after":0.9879,"interval":[-0.003,-0.0012]}]},
           {"id":"MC-0031","title":"Shots in the attack rating","model":"match","status":"Rejected","stage":"Tested and rejected","deployed":false,
            "expected":{"metrics":[]},"results":[{"type":"result","evaluation":"backtest","metric":"log_loss","delta":-0.0011,"n":20000,"baseline":0.99,"after":0.9889,"interval":[-0.002,-0.0002]}]}],
         "tracking":null,
         "example":{"match":{"id":7,"kickoff":"2026-10-04T14:00:00+00:00","league":39,"round":"Regular Season - 7","home":42,"away":63,"status":"FT","hg":2,"ag":0,
             "p_home":0.62,"p_draw":0.213,"home_xg":1.8,"away_xg":1.07},
           "home_name":"Arsenal","away_name":"Leeds","competition":"Premier League",
           "why":{"current":[1094,1025],"baseline":[1096,1017],"match":[1095,1021],"margin":{"strength":0.74,"home_advantage":0.3},"exp_diff":1.04,"league_goals":2.9,
             "missing":[0.4,1.2],"captured_at":"2026-10-04T10:24:16+00:00","source":"prospective",
             "steps":{"now_share":0.6,"record":[[1.67,1.03,17],[1.1,1.5,16]],"league":[1.5,1.2],"shrunk":[1.62,1.39,1.13,1.12],"plain":[1.51,1.13],
               "open_total":null,"base":[1.6,1.2],"scale":1.123,"xg":[1.8,1.07],"poisson":[0.52,0.24,0.24],"boost":1.051,"chances":[0.508,0.252,0.24],"likely":"1-1",
               "weights":{"now":[0.6,0.2],"shrink":6,"open":0.75,"draw":[1.1,1.5],"absence":0.1,"line":0.005}}}}}
        """;

    const string Tracking = """
        {"protocol":"P17","generated_at":"2026-10-18T04:00:00+00:00","start":"2026-10-14","minimum":{"matches":500,"weeks":8},"n":310,"weeks":1,"to":"2026-10-18",
         "changes":{"MC-0031":{"n":310,"weeks":1,"gain":0.0012,"low":-0.01,"high":0.012,"verdict":null,
           "series":[{"week":202642,"n":120,"gain":0.002,"low":-0.02,"high":0.024},{"week":202643,"n":310,"gain":0.0012,"low":-0.01,"high":0.012}]}},"not_run":{},
         "scores":{"MC-0031":{"n":310,"log_loss":0.97,"right":0.53,"against_log_loss":0.9712,"against_right":0.52}}}
        """;

    [Fact]
    public async Task How_the_models_work_lists_every_change_in_the_model_and_tried_without_the_Admin_area()
    {
        var doc = Doc.Replace("\"tracking\":null", "\"tracking\":" + Tracking);
        using var site = new SiteFactory("production", r => StubHandler.Json(r.RequestUri!.Query.Contains("p_key=model") ? doc
            : r.RequestUri.Query.Contains("p_key=site") ? Site : "null"));
        var client = site.CreateClient(new() { AllowAutoRedirect = false, BaseAddress = new Uri("https://thecornerfc.com") });
        var r = await client.GetAsync("/methodology");
        Assert.Equal(HttpStatusCode.OK, r.StatusCode);
        var html = await r.Content.ReadAsStringAsync();
        Assert.Contains("<h2 id=\"changes\">Every change to the model</h2>", html);
        Assert.Contains("2 changes are on the record, and the live model is match-prediction 9afa9ed.", html);
        Assert.Contains("<details id=\"model-in\"><summary>In the model now (1)</summary>", html);
        Assert.Contains("<details id=\"model-tried\"><summary>Being tested on live matches (1)</summary>", html);
        Assert.Contains("<strong>Club ranks from line-ups</strong>", html);
        Assert.Contains("0.21% better", html);                                                 // 0.0021 of 0.99
        Assert.Contains("310 of 500 matches, against the live model", html);
        Assert.DoesNotContain("/admin", html);
        Assert.DoesNotContain("href=\"/model", html);
    }

    [Fact]
    public async Task The_live_model_is_named_with_its_code_as_the_Model_version_box_names_it()
    {
        const string Methodology = """{"generated_at":"2026-12-14T02:00:00+00:00","freshness":{"model":{"name":"match-prediction","code":"7dfb107","registered":"2026-12-14T01:00:00+00:00"}}}""";
        using var site = new SiteFactory("production", r => StubHandler.Json(r.RequestUri!.Query.Contains("p_key=model") ? Doc.Replace("match-prediction 9afa9ed", "match-prediction")
            : r.RequestUri.Query.Contains("p_key=methodology") ? Methodology : r.RequestUri.Query.Contains("p_key=site") ? Site : "null"));
        var client = site.CreateClient(new() { AllowAutoRedirect = false, BaseAddress = new Uri("https://thecornerfc.com") });
        var html = await client.GetStringAsync("/methodology");
        Assert.Contains("2 changes are on the record, and the live model is match-prediction (code 7dfb107).", html);
    }

    [Fact]
    public async Task Before_the_nightly_run_has_written_it_the_section_says_so()
    {
        using var site = new SiteFactory("production", r => StubHandler.Json(r.RequestUri!.Query.Contains("p_key=site") ? Site : "null"));
        var client = site.CreateClient(new() { AllowAutoRedirect = false, BaseAddress = new Uri("https://thecornerfc.com") });
        var html = await client.GetStringAsync("/methodology");
        Assert.Contains("The record of changes isn't available just now.", html);
    }

    [Fact]
    public async Task The_Model_sends_its_visitors_to_the_changes()
    {
        using var site = new SiteFactory("production", _ => StubHandler.Json("null"));
        var client = site.CreateClient(new() { AllowAutoRedirect = false, BaseAddress = new Uri("https://thecornerfc.com") });
        var r = await client.GetAsync("/model");
        Assert.Equal(HttpStatusCode.MovedPermanently, r.StatusCode);
        Assert.Equal("/methodology#changes", r.Headers.Location!.OriginalString);
    }
}
