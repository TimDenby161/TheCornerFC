namespace TheCornerFC.Web.Data;

// born.json (site_players.export_birth_years), for the Club Planner's squad list count, which goes by
// birth date: the birth year of each listed player of 23 or under, and the two years possible for one
// known only by the age on his club's squad list. Never shown on a page. There is none before the
// first export that writes it: the count then goes by age.
public sealed record BornDoc(Dictionary<string, int>? Years, Dictionary<string, int[]>? Between = null)
{
    // [earliest, latest] year he can have been born in; null where nothing says
    public int[]? For(int player) =>
        Years?.TryGetValue(player.ToString(), out var year) == true ? [year, year]
        : Between?.GetValueOrDefault(player.ToString()) is [_, _] years ? years : null;
}
