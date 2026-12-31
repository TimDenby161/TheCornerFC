# The players list counts back from the last match played

Registered 2026-12-31 as MC-0150, before any result was seen.

**The fault.** A player is on the list while he has league minutes in his last 540 days
(`WINDOW_DAYS`). The 540 days are counted back from the last fixture on the calendar, not from
now. When Norway's 2027 season was added on 25 December 2026 that date became 4 December 2027, so
anyone without a match since mid-June 2026 fell off the list, and the window behind everyone's
role, minutes and skill scores got shorter. Predicting matches still to come shortens the windows
of the players in them too.

**The change.** Every window is kept as it stood after the last finished match, and the list, the
current role and minutes and the skill scores are read from that. Nothing else moves.

**Compared.** The live code against the same code with the change (`run.py` holds the change as
text and applies it to a copy), on the same rows, read-only.

**Pass rule, all five:**

1. Nobody on the list now drops off it.
2. Everyone added has league minutes in the 540 days before the last finished match and isn't
   known to have retired.
3. Predicted elevens, team ratings and each match's player ranks are identical.
4. This season's rank is identical for every outfield player on both lists.
5. Adding a made-up fixture two years ahead changes nothing on the new list.

It is a fault being put right, so no accuracy gain is claimed.
