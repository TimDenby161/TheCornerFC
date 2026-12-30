using System.Text.Json;
using Microsoft.AspNetCore.Mvc;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages.PlayerTabs;

// A player's Overview: his club's next match and whether he is in its predicted XI, his
// positions and this season
public sealed class IndexModel(Database db, IConfiguration settings, SiteEnvironment env) : PlayerPageModel(db, settings, env)
{
    static readonly HashSet<string> BanReasons = ["Red Card", "Yellow Cards", "Suspended"];
    sealed record NextXi(int Fixture, JsonElement[][]? Players, bool? Locked);

    // his club's next match from its side. Win: our chance that it wins; Locked: that is for subscribers
    public sealed record Coming(int Id, DateTimeOffset Kickoff, bool Live, bool Home, string Name, Shirt Shirt, int? Win, bool Locked);
    public Coming? Next { get; private set; }
    // our line-up for it is for subscribers, and there is nothing to say of him from the injury list
    public bool StartLocked { get; private set; }
    public List<Appearance> Season { get; private set; } = [];
    public List<(string, double)> Ability { get; private set; } = [];
    public List<List<PlayerView.Spot>> Pitch { get; private set; } = [];
    // his qualities are for subscribers, and he has played enough to have some
    public bool QualitiesLocked { get; private set; }
    // the fold has something in it for this visitor
    public bool Numbers { get; private set; }
    public (string Cls, string Text)? Status { get; private set; }
    public PlayerProfile.View? Profile { get; private set; }
    public PlayerQualities.View? Qualities { get; private set; }
    public string? Plays { get; private set; }
    public string? Listed { get; private set; }
    public PlayerSkills.View? Skills { get; private set; }

    protected override async Task<IActionResult?> Load()
    {
        var p = P;
        Skills = PlayerSkills.Of(p, Site, Paywall);
        // his club's next match: when, who, the model's view, and whether he is listed unavailable
        // for it (the injury itself isn't published: only "Doubtful", "Suspended" or "Out")
        TheCornerFC.Web.Data.Match? m = null;
        var held = false;
        if (p.Team is { } team)
        {
            var answer = await Db.AskAs<MatchesAnswer>(Visitor.Token, "site_matches", new { p_team = team });
            held = answer.Paywall == true;
            m = ClubData.Upcoming(ClubData.MatchRows(Site, answer)).FirstOrDefault();
        }
        // his club's predicted XI for that match (for subscribers: `Locked` for anyone else)
        NextXi? xi = null;
        if (m is not null)
            try { xi = await Db.AskAs<NextXi?>(Visitor.Token, "site_next_xi", new { p_team = p.Team }); }
            catch (Exception e) when (e is DatabaseException or HttpRequestException or TaskCanceledException or JsonException) { xi = null; }
        var xiHere = xi is not null && xi.Locked != true && xi.Players is not null && xi.Fixture == m?.Id;
        var inXi = xiHere ? xi!.Players!.FirstOrDefault(r => r[0].GetInt32() == p.Id) : null;
        var inj = Doc?.Injury is { ValueKind: JsonValueKind.Array } j ? j.EnumerateArray().ToArray() : null;
        string? InjType() => inj is not null && inj.Length > 1 ? inj[1].GetString() : null;
        string? InjBan() => inj is not null && inj.Length > 2 && inj[2].ValueKind == JsonValueKind.String ? inj[2].GetString() : null;
        bool Suspended() => InjType() == "Suspended" || (InjBan() is { } ban && BanReasons.Contains(ban));
        if (m is not null && p.Team is { } t)
        {
            var home = m.Home == t;
            var opp = home ? m.Away : m.Home;
            int? win = m.PHome is { } ph && m.PDraw is { } pd ? Cards.ShownProbs(ph, pd)[home ? 0 : 2] : null;
            Next = new(m.Id, DateTimeOffset.Parse(m.Kickoff, System.Globalization.CultureInfo.InvariantCulture), ClubData.Live.Contains(m.Status), home, FrontPage.Brief(Site.TeamName(opp)), ShirtOf(opp), win, win is null && held);
            Status = inj is not null && inj[0].GetInt32() == m.Id
                ? (InjType() == "Questionable" ? "m" : "b", InjType() == "Questionable" ? "Doubtful" : Suspended() ? "Suspended" : "Out")
                : inXi is not null ? ("", "In our line-up")
                : xiHere ? ("m", "Not in our line-up") : null;
            StartLocked = Status is null && xi?.Locked == true;
        }
        var chips = PlayerPage.PositionChips(p.Position, p.Rank, p.PositionRanks, Doc?.Positions);
        Profile = PlayerProfile.Of(p, Paywall);
        Qualities = PlayerQualities.Of(p, Site, Paywall);
        Plays = Keeper ? null : PlayerQualities.Plays(Doc?.Positions);
        QualitiesLocked = Qualities is null && (Paywall || p.Locked) && Lines.Where(l => l.Season >= Year - 1).Sum(l => l.Minutes) >= 900;
        Season = PlayerView.Season(Apps, Year, Now?.Apps);
        if (!p.Locked && p.Seasons is { } by)
            Ability = Enumerable.Reverse(Site.PlayerSeasons!.Select((y, k) => (y, v: k < by.Length ? by[k] : null)).Where(x => x.v is not null))
                .Select(x => (x.y == Year ? "Now" : ClubPage.SeasonShort(x.y), (double)Js.RoundInt(x.v!.Value))).ToList();
        Pitch = Keeper ? [] : PlayerView.Pitch(chips);
        Numbers = !p.Locked && p.Form is not null || Skills?.Scored == true || Profile is not null;
        Listed = inj is null ? null : InjType() == "Questionable" ? "doubtful" : Suspended() ? "suspended" : "out";
        return null;
    }
}
