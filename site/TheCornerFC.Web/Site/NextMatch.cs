namespace TheCornerFC.Web.Site;

// A club's next match as its card shows it (NextMatchCard.svelte)
public sealed record NextMatch(DateTimeOffset Kickoff, bool Live, bool Home, int Opp, string OppName, string Comp, int? Win,
    double? Gf = null, double? Ga = null, string? Proj = null, double? Xi = null, double? Missing = null,
    // a line on his availability, on a player's page
    (string Cls, string Text)? Status = null,
    // the opponent's kit colours for its chip (KitsDoc), where the page has them
    string[]? OppKit = null);
