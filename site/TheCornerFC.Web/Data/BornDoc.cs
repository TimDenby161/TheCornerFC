namespace TheCornerFC.Web.Data;

// born.json: the birth year of each listed player of 23 or under (site_players.export_birth_years),
// for the Club Planner's squad list count, which goes by birth date. Never shown on a page. There
// is none before the first export that writes it: the count then goes by age.
public sealed record BornDoc(Dictionary<string, int>? Years)
{
    public int? For(int player) => Years?.TryGetValue(player.ToString(), out var year) == true ? year : null;
}
