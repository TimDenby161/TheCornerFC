using System.Net;
using System.Text.RegularExpressions;

namespace TheCornerFC.Web.Tests;

// A nation's pages and a country's served whole, against a stand-in database
public class NationPagesTests
{
    const string Site = """
        {"generated_at":"2026-12-29T01:40:00+00:00","competitions":{"39":{"name":"Premier League","country":"England","type":"League"},"40":{"name":"Championship","country":"England","type":"League"},"45":{"name":"FA Cup","country":"England","type":"Cup"}},
         "teams":{"42":"Arsenal","50":"Manchester City","46":"Leicester","60":"West Brom"},
         "player_fields":["id","name","position","rank","team","league","nationality","age","seasons","ord"]}
        """;
    // Leicester are stronger than the Premier League's average club, on a Championship ticket
    const string Rankings = """
        {"fields":["team","league","current","st","lt","played","form","in_league","attack","defence","home","away"],
         "rankings":[[50,39,1120,1120,1120,333,5,1,1100,1140,1,1],[42,39,900,900,900,333,15.1,1,890,910,1,1],[46,40,1050,900,900,333,0,1,1050,1050,1,1],[60,40,800,800,800,333,0,1,800,800,1,1]]}
        """;
    const string Nations = """{"latest_match":"2026-10-06","matches":3,"aliases":{},"nations":[{"name":"Spain","current":1400},{"name":"England","current":1361,"team_id":10},{"name":"Malta","current":700}]}""";
    static readonly string[] Roles = ["GK", "RB", "CB", "CB", "LB", "DM", "CM", "CM", "RW", "LW", "ST"];
    static readonly string[] Names = ["Raya", "White", "Saliba", "Gabriel", "Hall", "Rice", "Merino", "Eze", "Saka", "Gordon", "Kane"];
    static string Nation()
    {
        IEnumerable<string> Sheet(int m) => Roles.Select((r, i) => $"[{m},{i + 1},90,1,\"{r}\",{(i == 10 ? 2 : 0)},{(i == 8 ? 1 : 0)},{(i == 5 ? 1 : 0)},0]");
        return """
            {"id":10,"name":"England","coach":{"id":40,"name":"T. Tuchel","since":"2025-01-01"},"match_fields":["date","opp","venue","gf","ga","tournament","formation","coach","coach_id"],
             "matches":[["2024-10-10","Greece","H",1,2,"UEFA Nations League","4-3-3","L. Carsley",39],["2025-06-07","Andorra","A",1,1,"World Cup - Qualification","4-3-3","T. Tuchel",40],["2026-10-06","Spain","H",3,0,"UEFA Nations League","4-3-3","T. Tuchel",40]],
             "app_fields":["match","player","minutes","started","role","goals","assists","yellow","red"],"apps":[
            """ + string.Join(",", Sheet(1).Concat(Sheet(2))) + "],\"players\":{" + string.Join(",", Names.Select((n, i) => $"\"{i + 1}\":\"{n}\"")) + "}}";
    }
    // a visitor sees Saka's Ability only; Toney has never been picked
    static string Players(bool locked) => "{\"total\":12,\"paywall\":" + (locked ? "true" : "false") + ",\"rows\":["
        + string.Join(",", Names.Select((n, i) => (Id: i + 1, n, Roles[i])).Append((12, "Toney", "ST")).Select(p =>
            $"[{p.Item1},\"{p.Item2}\",\"{p.Item3}\",{(locked && p.Item1 != 9 ? "null" : $"{70 + p.Item1}")},42,39,\"England\",25,{(locked && p.Item1 != 9 ? "null" : "[80]")},{p.Item1}]")) + "]}";

    static async Task<(HttpStatusCode Status, string Html)> Get(string path, bool locked = true)
    {
        using var site = new SiteFactory("production", r =>
        {
            var (p, q) = (r.RequestUri!.AbsolutePath, r.RequestUri.Query);
            return StubHandler.Json(p.EndsWith("site_players") ? Players(locked) : q.Contains("p_key=site&") ? Site : q.Contains("p_key=rankings") ? Rankings
                : q.Contains("p_key=nations%2F10") || q.Contains("p_key=nations/10") ? Nation() : q.Contains("p_key=nations") ? Nations : "null");
        });
        var r = await site.CreateClient(new() { BaseAddress = new Uri("https://thecornerfc.com") }).GetAsync(path);
        var html = await r.Content.ReadAsStringAsync();
        var from = html.IndexOf("<main", StringComparison.Ordinal);
        return (r.StatusCode, WebUtility.HtmlDecode(html[from..html.IndexOf("</main>", from, StringComparison.Ordinal)]));
    }
    static int Count(string html, string what) => Regex.Matches(html, Regex.Escape(what)).Count;

    [Fact]
    public async Task The_overview_has_the_best_eleven_with_the_others_for_each_place_and_everyone_we_rate()
    {
        var (_, html) = await Get("/nation/England");
        Assert.Contains("2nd</b>best in the world", html);
        Assert.Contains("1</b>won of 2 under Tuchel", html);
        Assert.Equal(11, Count(html, "class=\"mz-man\" data-place"));
        // the right winger is on the watcher's right, the attack going up the page
        Assert.True(html.IndexOf("data-place=\"LW\"", StringComparison.Ordinal) < html.IndexOf("data-place=\"RW\"", StringComparison.Ordinal));
        Assert.Contains("Toney<small>Arsenal, never picked by Tuchel</small>", html);
        // a visitor's stars are the ones he may see, and the list keeps its order with locks
        Assert.Contains("<b>Saka</b>Wing<span class=\"mz-big\" title=\"Ability out of 100\">79</span>age 25", html);
        Assert.Contains("1. Raya<small>Arsenal, 25</small></span><span class=\"cb-lock\"", html);
        Assert.Contains("href=\"?all=1#everyone\">Show all 12</a>", html);
        Assert.DoesNotContain("style=", html);
    }

    [Fact]
    public async Task The_line_up_offers_the_locked_Abilities_to_a_visitor_only()
    {
        var (_, visitor) = await Get("/nation/England/xi");
        Assert.Equal(11, Count(visitor, "class=\"mz-man\""));
        Assert.Contains("See every Ability", visitor);
        var (_, open) = await Get("/nation/England/xi", locked: false);
        Assert.DoesNotContain("See every Ability", open);
        Assert.Contains("81</span>", open);
    }

    [Fact]
    public async Task The_shapes_have_their_record_and_each_match_opens_to_its_eleven()
    {
        var (_, html) = await Get("/nation/England/formations");
        Assert.Contains("Tuchel’s shapes", html);
        Assert.Contains("aria-label=\"1 won, 1 drawn, 0 lost\"", html);
        Assert.Equal(2, Count(html, "<details class=\"na-w\">"));
        Assert.Contains("Spain<small>Home, Nations League</small>", html);
        Assert.Contains("Andorra<small>Away, World Cup qualifying</small>", html);
        Assert.Contains("aria-label=\"2 goals\">⚽⚽</span>", html);
    }

    [Fact]
    public async Task The_players_are_counted_by_goals_assists_and_matches_with_the_rest_in_a_table_that_sorts()
    {
        var (_, html) = await Get("/nation/England/players");
        Assert.Contains("<b class=\"mz-big\">4</b><span><b>Kane</b>goals in 2 matches under Tuchel</span>", html);
        Assert.Contains("<b class=\"mz-big\">2</b><span><b>Saka</b>assists in 2 matches under Tuchel</span>", html);
        Assert.Contains("id=\"more\"><summary>Minutes, cards and last match", html);
        var (_, sorted) = await Get("/nation/England/players?sort=cards");
        Assert.Contains("id=\"more\" open=\"open\"", sorted);
        Assert.StartsWith("Rice", Regex.Replace(sorted[sorted.IndexOf("<tbody>", StringComparison.Ordinal)..], "<[^>]*>", "").Trim());
    }

    [Fact]
    public async Task A_nation_with_no_line_ups_or_players_says_so_and_an_unknown_one_is_not_found()
    {
        var (_, shapes) = await Get("/nation/Malta/formations");
        Assert.Contains("No line-ups for Malta yet.", shapes);
        var (_, home) = await Get("/nation/Malta");
        Assert.Contains("We don’t rate any players from Malta yet.", home);
        Assert.Contains("3rd</b>best in the world", home);
        Assert.Equal(HttpStatusCode.NotFound, (await Get("/country/Atlantis")).Status);
    }

    [Fact]
    public async Task A_country_has_its_leagues_its_clubs_too_good_for_theirs_its_cups_and_its_national_team()
    {
        var (_, html) = await Get("/country/England");
        Assert.Contains("2</b>leagues", html);
        Assert.Contains("1</b>cup<", html);
        Assert.Contains("Premier League<small>2 clubs, best is Man City</small>", html);
        Assert.Contains("Leicester<small>Championship, 2nd best in England</small>", html);
        Assert.Equal(4, Count(html, "class=\"lg-b\""));
        Assert.Contains("<a class=\"na-c\" href=\"/league/45\"><span>FA Cup</span>", html);
        Assert.Contains("England<small>2nd best in the world</small>", html);
        Assert.DoesNotContain("style=", html);
    }
}
