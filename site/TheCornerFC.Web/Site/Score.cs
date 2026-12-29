namespace TheCornerFC.Web.Site;

// How strength is shown: a score out of 100 with one decimal (owner, 2026-12-29). Every sum, rank,
// colour and sort keeps the rating the model uses (a goal a game is 100 of its points); only the
// figure a visitor reads goes through here. One straight scale, so gaps and averages still hold:
// 12.5 rating points is one point of a club's score, 15 of a nation's (nations run higher), which
// leaves room above today's best (a club's attack of 1235 is 98.8, a nation's 1404 is 93.6).
// A goal a game is so 8 points between clubs and about 7 between nations.
public static class Score
{
    public const double Club = 12.5, Nation = 15;

    static double Tenth(double v) => Math.Floor(v * 10 + 0.5) / 10;

    public static double Of(double rating, double point = Club) => Math.Clamp(Tenth(rating / point), 0, 99.9);
    public static string Text(double rating, double point = Club) => Js.ToFixed(Of(rating, point), 1);

    // From one rating to another, worked out from the two scores as shown, so the sum adds up
    public static double Change(double from, double to, double point = Club) => Tenth(Of(to, point) - Of(from, point));
    // The same where the rating after it and the move are what is known
    public static double Step(double after, double move, double point = Club) => Change(after - move, after, point);
    // A move with no rating beside it to add up to
    public static double Move(double rating, double point = Club) => Tenth(rating / point);

    // "+1.8", "−0.5", "0"
    public static string Signed(double score) => score == 0 ? "0" : $"{(score > 0 ? "+" : "−")}{Js.ToFixed(Math.Abs(score), 1)}";
}
