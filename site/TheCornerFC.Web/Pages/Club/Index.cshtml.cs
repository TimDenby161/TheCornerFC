using Microsoft.AspNetCore.Mvc;
using TheCornerFC.Web.Data;
using TheCornerFC.Web.Site;

namespace TheCornerFC.Web.Pages.ClubTabs;

// A club's Overview: the next match and the four after it, the squad on a pitch, its best players,
// who is missing, the race it is in, the last results and its strength over the seasons
public sealed class IndexModel(Database db, IConfiguration settings, SiteEnvironment env) : ClubPageModel(db, settings, env)
{
    static readonly HashSet<string> BanReasons = ["Red Card", "Yellow Cards", "Suspended"];

    // Link: he has a page (he is among the club's listed players); a long-term absentee who has
    // dropped out of the ranks has none, so his name isn't a link (found by the site sweep, 2026-10-22)
    public sealed record Missing(int Id, string Name, int Missed, string Word, string Cls, bool Link = true);
    public sealed record MissingList(bool Upcoming, string? Latest, List<Missing> Players);
    public sealed record Star(int Id, string Name, string Position, int? Ability, bool Locked, string? Note);
    public sealed record Played(int Gf, int Ga, int Opp, string Name, Shirt Shirt, string Where);

    public List<Coming> Next { get; private set; } = [];
    public MissingList? Out { get; private set; }
    public List<Star> Stars { get; private set; } = [];
    // the likely first choices, attack at the top, and who can play in each place
    public List<List<Lineups.XiRow>> Lines { get; private set; } = [];
    public List<ClubView.Place> Places { get; private set; } = [];
    // the chances of starting are for subscribers: this visitor isn't sent them
    public bool Locked { get; private set; }
    public List<Played> Results { get; private set; } = [];
    public List<(string, double)> Strength { get; private set; } = [];

    static string PositionWord(string? p) => p switch
    {
        "GK" => "Keeper", "CB" or "LB" or "RB" or "LWB" or "RWB" => "Defence", "DM" or "CM" or "AM" or "LM" or "RM" => "Midfield",
        "LW" or "RW" => "Wing", "ST" => "Striker", _ => "",
    };

    protected override async Task<IActionResult?> Load()
    {
        var squad = await C.SquadFor(Db, Visitor.Token);
        Locked = squad.Paywall;
        Next = ClubData.Upcoming(squad.Matches).Take(5).Select(m => Of(m, squad.Paywall)).ToList();
        // his best five by Ability: the export's order is by current rank, and a player whose rank
        // is hidden (the paywall) keeps his place in it
        Stars = squad.List.Where(p => p.Rank is not null || p.Locked).OrderBy(p => p.Ord ?? 1e9).ThenBy(p => p.Name, Js.Compare).Take(5).Select(p =>
        {
            string? Count(int? n, string one) => n is > 0 ? $"{n} {one}{(n == 1 ? "" : "s")}" : null;
            var (g, a) = (p.Season?.Goals ?? 0, p.Season?.Assists ?? 0);
            return new Star(p.Id, ClubPage.ShortName(p.Name), PositionWord(p.Position), p.Rank is { } r ? Js.RoundInt(r) : null, p.Rank is null, g >= a ? Count(g, "goal") : Count(a, "assist"));
        }).ToList();
        if (squad.Inj is { } inj)
        {
            var listed = squad.List.Select(p => p.Id).ToHashSet();
            var rank = squad.List.GroupBy(p => p.Id).ToDictionary(g => g.Key, g => g.First().Ord ?? 1e9);
            var past = inj.Upcoming ? null : C.Rows.FirstOrDefault(r => r.Date == inj.Kickoff[..10]);
            Out = new(inj.Upcoming, past is not null ? $"{(past.Home != 0 ? "v" : "at")} {C.Opponent(past.Opponent)}" : null,
                inj.Players.OrderBy(row => rank.GetValueOrDefault(row[0].GetInt32(), 2e9)).Select(row =>
                {
                    var type = row[2].GetString();
                    var ban = row[3].ValueKind == System.Text.Json.JsonValueKind.String ? row[3].GetString() : null;
                    var (word, cls) = type == "Questionable" ? ("Doubtful", "m") : type == "Suspended" || ban is not null && BanReasons.Contains(ban) ? ("Suspended", "b") : ("Out", "b");
                    return new Missing(row[0].GetInt32(), ClubPage.ShortName(ClubData.PlayerName(row[1].GetString() ?? "")), row[4].GetInt32(), word, cls, listed.Contains(row[0].GetInt32()));
                }).ToList());
        }
        if (squad.Depth is { } depth && Depth.PredictedXi(depth) is { } xi)
        {
            Places = ClubView.Places(depth, !Locked);
            // (no rank and no chance goes with a name on the pitch)
            Lines = ClubView.AttackFirst(xi.Select(p => new Lineups.XiRow(p.P.Id, ClubPage.ShortName(p.P.Name), p.Box.Label, null,
                StartPct: Locked ? null : p.Chance)));
        }
        Results = C.Rows.TakeLast(5).Reverse().Select(r => new Played(r.Gf, r.Ga, r.Opponent, FrontPage.Brief(C.Opponent(r.Opponent)), ShirtOf(r.Opponent, C.Opponent(r.Opponent)),
            r.Home == 2 ? "Neutral" : r.Home != 0 ? "Home" : "Away")).ToList();
        Strength = ClubView.SeasonLine(ClubPage.History(C.Rows, C.Doc?.Start, lg => C.Site.Comp(lg)?.Type == "Cup"), s => Score.Of(s.End));
        return null;
    }
}
