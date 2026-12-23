using TheCornerFC.Web.Data;

namespace TheCornerFC.Web.Site;

// Club announcements supplement the transfer feed, which misses non-league destinations.
// Reviewed 18 Dec 2026 against https://www.chesterfield-fc.co.uk/teams/
public static class ChesterfieldSquad
{
    public const int Club = 1345;
    static readonly DateOnly SeasonEnd = new(2027, 6, 30);
    static readonly ClubLoan[] Borrowed =
    [
        new(17611, 68, Club, new(2026, 8, 31), "Bolton Wanderers", "Chesterfield", null, null, null),
        new(365660, 49, Club, new(2026, 8, 31), "Chelsea", "Chesterfield", null, null, null),
        new(18080, 1373, Club, new(2026, 7, 8), "Leyton Orient", "Chesterfield", null, null, null),
        new(400340, 62, Club, new(2026, 8, 30), "Sheffield United", "Chesterfield", null, null, null),
        new(524516, 58, Club, new(2026, 7, 29), "Millwall", "Chesterfield", null, null, null)
    ];

    public static void Apply(List<Player> players, Dictionary<int, ClubLoan> loans, DateOnly today)
    {
        if (today > SeasonEnd) return;
        // https://www.chesterfield-fc.co.uk/news/2026/october/23/will-grigg-departs-chesterfield/
        if (today >= new DateOnly(2026, 10, 23)) players.RemoveAll(p => p.Id == 19915);
        foreach (var loan in Borrowed)
            if (today >= loan.Since && players.Any(p => p.Id == loan.Player) &&
                (!loans.TryGetValue(loan.Player, out var current) || current.Parent == loan.Parent))
                loans[loan.Player] = loan with { Term = "2026/27 season" };

        // https://www.solihullmoorsfc.co.uk/chey-dunkley-joins-moors-on-loan
        if (today >= new DateOnly(2026, 9, 29) && today < new DateOnly(2026, 12, 26))
        {
            players.RemoveAll(p => p.Id == 19542);
            loans[19542] = new(19542, Club, 1834, new(2026, 9, 29), "Chesterfield", "Solihull Moors",
                "Chey Dunkley", "CB", 34, "December 2026");
        }
        // Roles listed by the club when no match position is available.
        for (var i = 0; i < players.Count; i++)
            if (string.IsNullOrEmpty(players[i].Position))
                players[i] = players[i].Id switch
                {
                    402633 => players[i] with { Position = "CM" },
                    496955 => players[i] with { Position = "ST" },
                    _ => players[i]
                };

        // Club-listed professionals without a feed ID. Local keys never link to player pages.
        // Shown by surname, as every feed player is (ClubData.PlayerName drops the initials).
        void Include(int key, string name, string role, string? nationality = null)
        {
            var surname = name.Split(' ')[^1];
            if (!players.Any(p => p.Name.EndsWith(surname, StringComparison.OrdinalIgnoreCase)))
                players.Add(new(key, surname, role, null, Club, null, null, null, null, false, Nationality: nationality));
        }
        Include(-134501, "James Sissons", "GK", "Malta");
        Include(-134502, "Alex Whitney", "CB", "England");

        // Birth dates the feed lacks, given by Tim on 20 Dec 2026.
        for (var i = 0; i < players.Count; i++)
            if (players[i].Age == null && Born(players[i]) is { } born)
                players[i] = players[i] with { Age = AgeOn(born, today) };
        // Danny Anisjko is Latvian (Tim, 20 Dec 2026); the feed has no nationality.
        for (var i = 0; i < players.Count; i++)
            if (players[i].Id == 557398 && string.IsNullOrEmpty(players[i].Nationality))
                players[i] = players[i] with { Nationality = "Latvia" };
    }

    public static DateOnly? Born(Player p) =>
        p.Id == 557398 ? new(2006, 1, 11) // Danny Anisjko
        : p.Name.EndsWith("Sissons", StringComparison.OrdinalIgnoreCase) ? new(2007, 3, 26)
        : p.Name.EndsWith("Whitney", StringComparison.OrdinalIgnoreCase) ? new(2008, 6, 19)
        : null;

    static int AgeOn(DateOnly born, DateOnly today) =>
        today.Year - born.Year - (today < born.AddYears(today.Year - born.Year) ? 1 : 0);
}
