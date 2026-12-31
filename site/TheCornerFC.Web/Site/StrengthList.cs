using Microsoft.AspNetCore.Html;
using TheCornerFC.Web.Data;

namespace TheCornerFC.Web.Site;

// The Leagues and Nations lists (Pages/Shared/_StrengthList.cshtml): the top three on a podium, then a row
// each with a bar. A computer shows every column and sorts by its heading; a phone shows one figure at a
// time, picked over the list.
public sealed record StrengthList(string Id, string Title, string Many, FilterMenuModel Menu, string MenuId, string Path, Dictionary<string, string> Keep,
    string Sort, Func<string, string> Address, IReadOnlyList<StrengthList.Col> Cols, IReadOnlyList<StrengthList.Row> Rows)
{
    // Rows drawn before "Show all"
    public const int First = 30;

    // Short: the word on the phone's switch; Tip: what the column is, on hover
    public sealed record Col(string Key, string Label, string Short, string Tip);
    // Say: the line under the name; Width: the bar, 0 for none (a move or a count has none); Cells: the columns' figures in order, blank where there is none
    public sealed record Row(string Name, string? Href, string? Flag, Shirt Shirt, bool Wears, string Say, string? Tip, int Width, IReadOnlyList<Cell> Cells);
    // Way: 1 up, -1 down, 0 neither (only for moves)
    public sealed record Cell(string Text, int Way = 0);

    public static Cell Moved(double? v) => v is { } x ? new(Score.Signed(x), Math.Sign(x)) : new("–");
}
