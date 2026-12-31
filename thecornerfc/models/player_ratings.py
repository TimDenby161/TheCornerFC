"""Player ranks (0-100) from per-match stats, and predicted-XI team ratings - all backdated.

Counted stats only (goals, passes, tackles, ...): API-Football's own match rating is not an input.

Everything is replayed in kickoff order, so every number is what could have been known before
that match:

Player rank
    window   = the player's last WINDOW_APPS appearances within WINDOW_DAYS (any team)
    role     = his most common starting role in the window (from line-up grids, positions.py:
               LB, CB, DM, RW, ...); players only seen off the bench use their broad position
    metrics  = per-90 stats and ratios from the window (see WEIGHTS), each turned into a
               z-score against players in the same role group (GK, CB, FB, WB, DM, CM, AM, W, ST;
               norms: player-seasons with 900+ minutes - a distribution, not any one player's future)
    score    = sum(weight * z) for the player's role group
    score    = (score x minutes + MINUTES_PRIOR x SHRINK_MINUTES) / (minutes + SHRINK_MINUTES)
               (few minutes -> pulled toward a below-average level, so they're marked down)
    stat pct = percentile of the score among regulars (900+ window minutes) in the same position
               across all matches (50 = an average regular in that position)
    club     = club LT ALGO going into each match, averaged over the window's matches by minutes (the clubs he
               actually played those matches for, as good as they were then)
    rank     = stat pct x sqrt(min(club / CLUB_RANK_MAX, 1)): even a perfect player is capped by his
               club's level, e.g. at a 966 club he can reach at most 100 x sqrt(966 / 1200) = 90

Season rank (player_season_ranks): every player follows the age curve through all his seasons,
and only leaves it where he has the minutes to (season_model)
    evidence = for each season he played: his clubs' LT ALGO over his matches (weighted by his
               minutes), moved by his stat score that season (percentile among 900+ minute
               seasons in his role group; the top decile spread up to the best on record):
               final_rank(pct, club), i.e. 100 x club / CLUB_RANK_MAX - offset + weight x (pct - 50)
               , scaled down up to 20% if he played under OUT_FULL_SHARE of his club's minutes
               (a rotation player at a top club is below its regulars). players.current_rank is
               his season rank for the current season
    curve    = the age curve for his role group (the one he's played most minutes in), in rank
               points, from how evidence changes between seasons (ANCHOR_MINUTES+ in the first,
               CURVE_NEXT_MINUTES+ in the next). Growth to CURVE_GROWTH_TO is measured, then a flat
               prime until DECLINE_FROM (31 outfield, 33 keepers), then decline that speeds up
               every year: beta x years past DECLINE_FROM, beta fitted per group (strikers
               ~-0.33, keepers ~-0.29 but from 33, defensive mids ~-0.10). The regression to the
               mean in the measured changes (seasons picked for minutes tend to be good ones) is
               taken off. Below 18 it's set by hand: YOUNG_STEP_17 a year at 17,
               YOUNG_STEP_EXTRA more each year younger. 0 at the peak, so a player's level is
               his rank at peak age
    level    = where he sits on the curve: the minutes-weighted average of (evidence - curve)
               over all his seasons, each weighted LEVEL_DECAY ^ years apart, plus PRIOR_LEVEL
               weighted as PRIOR_MINUTES, so a player with little data anywhere sits low
    rank     = level + curve for that season, plus the season's own difference from it, kept in
               proportion minutes / (minutes + DEVIATION_MINUTES): a thin season (an injury year,
               the start of this season, a teenager's debut) stays on his curve, and a full season
               moves off it most of the way
    elsewhere = seasons in the other player leagues (no per-match data: Portugal, Belgium, ...)
               use their season totals (player_seasons), scored the same way (without
               failed dribbles: no attempts there); the site shows them with the club (team_id)
               and real minutes
    gaps     = every season from FILL_FROM_SEASON to now with no minutes in these leagues gets
               level + curve (stored with minutes = 0, shown as an estimate). His club that season
               comes from player_career_teams; one we have fixtures for but no player data (a
               lower league) adds its level as a little evidence (GAP_CLUB_MINUTES)
    unrated  = players on a recent injury list or in a current squad (MC-0079) with no minutes in
               these leagues at all (a youngster out on loan in a lower league, Buchmann at Bayern,
               an academy player on the bench) get the same estimate from nothing: PRIOR_LEVEL on
               the age curve for his broad position, plus any gap-season club level, and a squad
               member the no-minutes markdown at his club (SQUAD_ABSENCE), so the club page can
               show a rank for everyone it lists
    future   = the FUTURE_SEASONS after the current one (player_projected_ranks): his current rank
               moved by his curve's change from this season's age to that season's: a decline as
               it is, growth added before the soft ceiling (so a 97 at 19 heads towards the high
               90s, not a pile at 100)
    retired  = players a current-club check (/players/squads) finds in no squad since their last
               season, aged RETIRED_AGE+,
               (retired_players, ingest.check_retired) get no current rank, so they leave the
               players list, and no estimated seasons after their last one

    early form = (MC-0139, early_form) an outfield player well above his past this season is moved by
               what his form so far says about the year ahead: nothing up to 2.5 points above it,
               all of it from 7.5. His projections and position ranks move with it

    positions = how good he is, or would be, in each outfield position (player_position_ranks):
               a level per position, his seasons elsewhere counted by how well that position
               fits it (GROUP_FIT) and scored on its weights, less for one he rarely starts in
               (season_model step 6), each pulled towards this season as his rank is. It
               needn't equal his rank, even in his own position: the site shows his rank as the
               rank of the position it lists him in (site_players.py)
    keepers  = rated on ability (MC-0074): no season-share markdown in their evidence and no
               backup rule; their current rank and projections lose up to DROPPED_POINTS by
               their share of starts among the league matches they were fit for (starts and
               bench appearances, this season and last; matches missed injured count neither
               way), nothing at GK_FULL_SHARE or more (dropped_penalty, compute_player_ratings);
               and (MC-0075, owner's decision) a fit keeper loses up to RECENT_POINTS for the
               share of his club's last RECENT_KEEPER_MATCHES league matches he didn't play

Team ratings per fixture and team
    predicted XI  = 1 goalkeeper + 10 outfielders with the best chance of starting (start_features,
                    START_WEIGHTS: experiments/lineup_accuracy) among those who played for the team
                    in its last START_HISTORY matches, placed into its usual formation for their roles,
                    excluding API injury reports and active manual absences for upcoming fixtures
                    (historical replay retains its existing injury lists); re-picked on match day
                    when the injury list changes (repick_lineups)
    predicted     = average rank of the predicted XI
    recent        = average rank of the XIs actually started in the last PREDICT_MATCHES matches
    actual        = average rank of this match's starting XI (finished matches)
"""
import bisect
import hashlib
import io
import json
import logging
import math
import re
from collections import Counter, defaultdict, deque
from functools import lru_cache
from datetime import date, datetime, time, timedelta, timezone

from . import availability
from ..evidence import lineup_snapshots, player_history
from ..pipeline.health import monitored
from .. import config
from ..pipeline.cache import WEEK, cached_rows, rank_history
from .positions import FALLBACK, group as role_group, role as slot_role

log = logging.getLogger(__name__)

WINDOW_APPS = 20
WINDOW_DAYS = 540
SHRINK_MINUTES = 900
CLUB_RANK_MAX = 1200       # club rank treated as the top of the scale (rank is scaled by club / this)
MINUTES_PRIOR = -0.5       # score a player with no minutes is pulled toward (below an average regular)
PREDICT_MATCHES = 5
# Predicted XI (experiments/lineup_accuracy): each candidate's chance of starting, a logistic
# model over START_FEATURES fitted on 2021-07 to 2023-06 league line-ups (results.json). A candidate is anyone
# who played for the team in its last START_HISTORY matches with data
START_HISTORY = 20
START_FEATURES = ("started_last", "starts_last2", "starts_last5", "starts_last10", "starts_last20",
                  "minutes_last5", "sub_apps_last5", "off_early_last", "injured_last3", "days_since_start")
START_WEIGHTS = (1.0789, 0.7725, -4.015, 0.3657, 0.662, 5.7511, 0.2473, -1.2353, 0.9325, -1.23)
START_INTERCEPT = -1.8576
LINEUP_RULE = "start-model"     # "minutes": the rule before (most minutes over PREDICT_MATCHES)
LISTED = {"GK": 2, "OUT": 16}   # a snapshot lists the likeliest keepers and outfielders (and counts the rest):
                                # enough for a match-day re-pick, without growing the snapshots (cost-checker)
START_FORMATION = False         # True: chances x role fit into the usual formation (lost on 2023/24 validation)
# The picked eleven are placed into the usual formation by the largest total role fit over all of
# them, his last start's role counting as much as his other starts in the window together
# (experiments/lineup_slots, MC-0049: +0.18 a team-match in the right role group). False: slot by
# slot from the likeliest starter down, as before
SLOT_BEST_FIT = True
# API-Football's match rating is not an input (since 2026-10): the ranks are built from counted
# stats only. _adjusted and this bonus are kept for experiments/player_club_strength, which read it
GOAL_RATING_BONUS = {"CB": 0.78, "FB": 0.82, "DM": 0.79}
# season-total metrics and the stats they need: left out (not counted as 0) when the API lacks them
METRIC_INPUTS = {"goals": {"goals"}, "assists": {"assists"}, "shots_on": {"shots_on"},
                 "key_passes": {"key_passes"}, "dribbles_won": {"dribbles_won"}, "tackles_int": {"tackles"},
                 "blocks": {"blocks"}, "passes": {"passes"}, "duels_pct": {"duels", "duels_won"},
                 "discipline": {"fouls_committed"}, "save_pct": {"saves"}, "conceded": {"goals_conceded"},
                 "dribbled_past": {"dribbled_past"}, "pens_conceded": {"penalties_committed"},
                 "dribbles_lost": {"dribbles"}, "xg_fin": {"goals", "shots_on"}}
REFERENCE = set(config.RATING_REFERENCE_LEAGUES)   # the players everyone is compared with
OUTFIELD_GROUPS = ("CB", "FB", "WB", "DM", "CM", "AM", "W", "ST")
POSITION_RANK_SEASONS = 3  # how familiar a position is: his starts over his last this-many seasons
FAMILIARITY_PENALTY = 0.0  # rank points off in a position he's never started in (10 until 2026-12-14: players who
                           # started out of position played 4.6 points better than that rank; at 0, 0.6 better.
                           # His stats scored as that position's and his seasons counted by fit already mark him
                           # down: experiments/position_penalty, MC-0051), ...
FAMILIAR_SHARE = 0.4       # ... none once it's this share of his starting minutes, ...
UNRELATED_MAX = 1.4        # ... x 2 (1 - fit of his usual position to it, GROUP_FIT), at most this
BACKUP_GAMES = 5           # a keeper with no minutes once his club has played this many is a backup
ANCHOR_MINUTES = 1500      # a season with this many minutes measures the age curve
FILL_FROM_SEASON = 2021    # every season from here to now gets a number (estimated where he has no minutes)
CURVE_MIN_PAIRS = 30       # an age needs this many season pairs to measure the curve there
CURVE_NEXT_MINUTES = 900   # ... and the season after needs this many (so players losing their place count)
CURVE_GROWTH_TO = 24       # the curve's growth is measured up to this age
DECLINE_FROM = {"GK": 33, "OUT": 31}   # flat prime until this age, then decline that speeds up
CURVE_FIT_TO = 38          # oldest age used to fit the decline
CURVE_PRIOR_PAIRS = 200    # an outfield group's decline leans on the pooled outfield one, weighted as this many pairs
YOUNG_STEP_17 = 3.4        # age curve below the measured ages (too few regulars): yearly gain at 17,
YOUNG_STEP_EXTRA = 1.7     # plus this for each year younger, in rank points
PRIOR_MINUTES = 450        # a player's level starts as PRIOR_LEVEL, weighted as this many minutes
PRIOR_LEVEL = {"GK": 64.3, "OUT": 64.3}   # rank at peak age of a player we know nothing about
LEVEL_DECAY = 0.5          # a season's weight in his level for another season, per year apart
DEVIATION_MINUTES = 1500   # a season keeps minutes / (minutes + this) of its difference from the curve
GAP_CLUB_MINUTES = 450     # weight of a gap season's club level (a lower league we have no player data for)
UNPROVEN_PCT = 25          # MC-0071: an unproven player's season at a club we track reads as its 25th-percentile regular
ASSUMED_AGE = 21           # MC-0071: a player with no birth date reads as this age in his latest season rated
BIRTH_AGES = (13, 50)      # MC-0080: a birth date giving an age outside this at the latest season's start is ignored
SQUAD_ABSENCE = True       # MC-0077 (owner's judgement, MC-0076 did not pass): seasons at a club without playing count against him
EXACT_ROLE_PCT = True      # MC-0081 (owner's decision): a season's stat percentile is among regulars in his exact role
ROLE_POOL_MIN = 100        # (LB apart from RB, LM apart from LW), blended by his starting minutes in each; a role
                           # with fewer reference seasons than this uses his role group's percentile
MATCH_SPREADS = True       # MC-0082 (owner's decision): each role group's season ranks are mapped onto the spread of
SPREAD_MINUTES = 900       # every position's together, among that season's regulars (this many minutes), so each
SPREAD_MIN_PLAYERS = 30    # group has the same share at 90+, 80+ ...; a group with fewer regulars than this is left
SPREAD_SCALED = True       # MC-0092 (from MC-0091): in the season under way a regular has SPREAD_MINUTES x the share
                           # of its league fixtures played (December ranks 3% closer to the season's end)
SPREAD_GROUPS = {"GK": "GK", "CB": "D", "FB": "D", "WB": "D", "DM": "M", "CM": "M", "AM": "M", "W": "F", "ST": "F"}
                           # MC-0095 (from MC-0094, the owner's request): season ranks are matched in these four broad
                           # groups, not the nine role groups, so an AM no longer drops below a CM he out-ranks
TOP_GAPS_Q = 0.99          # MC-0108 (from MC-0101, the owner's request): above his group's 99th-percentile regular a
                           # rank is all regulars' 99th percentile plus his distance above his group's, scaled so the
                           # furthest-clear group's best reaches the top: each group's best no longer shares one number
TOP_CAP = {"GK": 95.0, "D": 95.0}   # MC-0108 (the owner's decision): a keeper's or defender's matched rank tops out
                           # here, the gaps above his group's top 1% squeezed in below it ("a defender can't be the
                           # best player in the world")
OWN_BEST_CAP = {"M"}       # MC-0120 (the owner's decision, from MC-0118): these groups' matched ranks top out at their
                           # own best regular's rank before matching, so matching no longer lifts the best midfielder
                           # past forwards who were ahead of him
MATCH_DAY_SPREADS = True   # MC-0083 (owner's decision): match-day ranks (predicted XIs, predictions) matched the same way
FUTURE_SEASONS = 5         # seasons after the current one projected along his age curve

STATS = ("minutes", "rating_mins", "rated_mins", "goals", "assists", "shots_on", "key_passes",
         "passes", "passes_accurate", "tackles", "interceptions", "blocks", "duels", "duels_won",
         "dribbles_won", "fouls_committed", "yellow_cards", "red_cards", "saves", "goals_conceded",
         "dribbled_past", "penalties_committed", "dribbles")
# rating_mins / rated_mins are no longer filled (the match rating isn't an input); they keep their
# place so the appearance rows and STATS[3:] line up as before. dribbles = dribbles attempted
# plus, from the opponent's xG in matches with xG: xga = opponent xG x his minutes, xg_mins = those minutes;
# and pxg, his expected goals (player_xg)
# starts and full (starts of 85+ minutes), for the skill lists (MC-0122)
SUMS = STATS + ("xga", "xg_mins", "pxg", "starts", "full")

# Finishing from expected goals (MC-0084, owner's decision 2026-12-21: match results from the
# predicted XIs were better, log loss 1.00522 to 1.00457). The feed has no player xG, so a
# player's xG in a match is his side's xG split by his share of its shots on target, times
# XG_SCALE (so goals = xG); in a match or season without the side's xG, GOALS_PER_SHOT_ON x his
# shots on target. Finishing is his xG plus his goals above it counted by n / (n + FINISHING_K),
# n his shots on target: how much of beating xG repeats, measured on 2021-23 player-seasons
# (experiments/xg_finishing). Penalties stay in both (the feed's penalty counts are mostly empty)
XG_SCALE = 0.9534
GOALS_PER_SHOT_ON = 0.3134
FINISHING_K = 141

# weight per metric by role group, as shares that add up to 1 (a window's score is pulled towards
# MINUTES_PRIOR, so the scale has to be the same for every group); negative weight = lower is
# better. Counted stats only: no
# match rating from the feed, and no fouls or cards ("discipline": the owner found it no guide to
# quality). Set by the owner position by position (2026-10-05, experiments/player_no_rating),
# judged on where known players land, starting from the weights that were tested against results
# (2021-26, club rank as the baseline: shots on target, key passes, passing volume and duels won
# added to it; goals, assists and save % beyond those mostly reflected luck that evened out).

# Skills (owner, 2026-10-21, MC-0030, experiments/skill_ranks): each one recipe of counted stats
# for every position (shares summing to 1 in size; negative = lower is better). A recipe's shares
# are each stat's total weight across the outfield groups in the weights the owner set on
# 2026-10-05 (above), so the skills start from them. There are no aerial duels, crosses or
# per-player xG in the data: duels are all duels.
SKILLS = {
    "finishing": {"xg_fin": 1.0},          # {"goals": .5439, "shots_on": .4561} until MC-0084
    "creating": {"key_passes": .6643, "assists": .3357},
    "passing": {"passes": .6836, "pass_acc": .3164},
    "dribbling": {"dribbles_won": .8393, "dribbles_lost": -.1607},
    "ball_winning": {"tackles_int": .8781, "blocks": .1219},
    "duels": {"duels_pct": 1.0},
    "solidity": {"dribbled_past": -.8497, "team_xga": -.1503},
}
# Each outfield position's rank is a mix of skills, shares summing to 1. Each started as the share
# that position gave the skill's stats on 2026-10-05; the owner tunes them from here
SKILL_MIX = {
    # centre-backs: duels .2346 and solidity .2345 until 2026-12-15; duels count every duel as a
    # share won, which marked down centre-backs at sides that dominate the ball (MC-0062)
    "CB": {"passing": .2963, "ball_winning": .2346, "duels": .10, "solidity": .3691},
    "FB": {"creating": .26, "passing": .21, "solidity": .15, "ball_winning": .13, "finishing": .11, "dribbling": .10,
           "duels": .04},
    "WB": {"creating": .34, "passing": .16, "finishing": .13, "dribbling": .13, "ball_winning": .12, "solidity": .07,
           "duels": .05},
    "DM": {"passing": .3253, "ball_winning": .2289, "duels": .1807, "creating": .1205, "solidity": .1205,
           "finishing": .0241},
    "CM": {"passing": .2966, "creating": .2519, "finishing": .1627, "duels": .1312, "ball_winning": .0919,
           "dribbling": .0656},
    "AM": {"creating": .37, "finishing": .357, "passing": .105, "dribbling": .105, "duels": .063},
    # wingers: finishing 47% until 2026-12-14; at 35% (the rest in the same proportions) their
    # next matches are predicted 0.2% better (experiments/winger_finishing, MC-0053; owner's call,
    # under the registered 0.5% bar)
    "W": {"finishing": .35, "creating": .3674, "dribbling": .1413, "passing": .0707, "duels": .0707},
    "ST": {"finishing": .6445, "creating": .1667, "duels": .0889, "passing": .0556, "dribbling": .0444},
}


# Skills players are listed by but no rank uses (MC-0122, the owner's request 2026-12-24): recipe, and
# the positions scored on it. The qualities of guide/player-qualities.md that SKILLS doesn't have,
# compared across every league as SKILLS are
OUTFIELD = ("CB", "FB", "WB", "DM", "CM", "AM", "W", "ST")
LIST_SKILLS = {
    "threat": ({"xg90": 1.0}, ("CM", "AM", "W", "ST")),
    "security": ({"kept": 1.0}, OUTFIELD),
    "tackling": ({"tackles": 1.0}, ("CB", "FB", "WB", "DM", "CM")),
    "reading": ({"interceptions": 1.0}, ("CB", "FB", "WB", "DM", "CM")),
    "blocking": ({"blocks": 1.0}, ("CB", "FB", "WB", "DM")),
    "hard_to_pass": ({"dribbled_past": -1.0}, ("CB", "FB", "WB", "DM")),
    "discipline": ({"fouls": -1.0}, ("CB", "FB", "WB", "DM", "CM")),
    "lasts": ({"full_share": 1.0}, OUTFIELD),
    "forward": ({"attacking": 1.0}, OUTFIELD),
}
RECIPES = {**SKILLS, **{skill: recipe for skill, (recipe, _) in LIST_SKILLS.items()}}


def skills_scored(pos):
    """The outfield skills a position is scored on: those in its mix, and its LIST_SKILLS."""
    return [s for s in SKILLS if SKILL_MIX[pos].get(s, 0) > 0] + [s for s, (_, groups) in LIST_SKILLS.items() if pos in groups]


def _skill_weights(mix):
    """A position's weight on each stat: its share of each skill times the skill's recipe."""
    out = defaultdict(float)
    for skill, share in mix.items():
        for k, w in SKILLS[skill].items():
            out[k] += share * w
    return dict(out)


WEIGHTS = {
    # Keepers: save % (repeats 0.18 from one season to the next: noisy, but his own), pass
    # accuracy (0.69, and 0.54 for keepers who changed club: a trait, though partly style) and
    # goals conceded (0.34; mostly the defence in front of him, kept at the owner's choice).
    # Goalkeeping is their one skill, with these as its recipe
    "GK": {"save_pct": .50, "pass_acc": .25, "conceded": -.25},
    **{group: _skill_weights(mix) for group, mix in SKILL_MIX.items()},
}


def metrics(s):
    """Metric values from summed stats s (dict)."""
    m = s["minutes"]
    if m <= 0:
        return None
    p90 = lambda k: s[k] * 90 / m
    ratio = lambda a, b: s[a] / s[b] if s[b] else None
    tries = s["passes"] + s.get("dribbles", 0)
    lost = tries - s["passes_accurate"] - s["dribbles_won"]
    front = s["shots_on"] + s["key_passes"] + s.get("dribbles", 0)
    back = s["tackles"] + s["interceptions"] + s["blocks"]
    return {
        "goals": p90("goals"), "assists": p90("assists"), "shots_on": p90("shots_on"),
        "key_passes": p90("key_passes"), "dribbles_won": p90("dribbles_won"),
        "tackles_int": (s["tackles"] + s["interceptions"]) * 90 / m, "blocks": p90("blocks"),
        "passes": p90("passes"), "pass_acc": ratio("passes_accurate", "passes"),
        "duels_pct": ratio("duels_won", "duels"),
        "discipline": (s["fouls_committed"] + 3 * s["yellow_cards"] + 6 * s["red_cards"]) * 90 / m,
        "save_pct": s["saves"] / (s["saves"] + s["goals_conceded"]) if s["saves"] + s["goals_conceded"] else None,
        "conceded": p90("goals_conceded"),
        "dribbled_past": p90("dribbled_past"), "pens_conceded": p90("penalties_committed"),
        # dribbles he tried and lost (attempts - won): possession given away
        "dribbles_lost": max(s.get("dribbles", 0) - s["dribbles_won"], 0) * 90 / m,
        # his team's xG conceded per 90 while he was on the pitch (matches with xG only)
        "team_xga": s["xga"] / s["xg_mins"] if s.get("xg_mins") else None,
        # expected goals per 90 plus the part of his goals above them that repeats (MC-0084)
        "xg_fin": (s.get("pxg", 0.0) + (s["goals"] - s.get("pxg", 0.0)) * s["shots_on"]
                   / (s["shots_on"] + FINISHING_K)) * 90 / m,
        # for LIST_SKILLS: chances he gets, passes and dribbles not lost, starts that go 85 minutes
        # or more, and the attacking share of his actions
        "xg90": s.get("pxg", 0.0) * 90 / m, "tackles": p90("tackles"), "interceptions": p90("interceptions"),
        "fouls": p90("fouls_committed"), "kept": 1 - lost / tries if tries >= 100 and lost >= 0 else None,
        "full_share": s["full"] / s["starts"] if s.get("starts", 0) >= 8 else None,
        "attacking": front / (front + back) if front + back > 0 else None,
    }


# Possession-adjusted defending (MC-0062, 2026-12-15): a side that has the ball most of the time
# gives its defenders fewer chances to tackle, intercept, block or be dribbled past, so each
# match's counts are scaled by 0.5 / the opponent's share of the match's passes (possession
# isn't stored; passes stand in for it), clamped. For the ranks only: the player pages show the
# counts as played.
POSSESSION_STATS = ("tackles", "interceptions", "blocks", "dribbled_past")
POSSESSION_CLAMP = (0.5, 2.0)


def possession_adjusted(appearances):
    """_appearances rows with POSSESSION_STATS scaled by possession; a match without both sides'
    passes is left as it is."""
    at = {k: 11 + i for i, k in enumerate(STATS[3:])}
    passes = defaultdict(float)
    for r in appearances:
        passes[(r[0], r[1])] += r[at["passes"]] or 0
    sides = defaultdict(list)
    for (fid, team), n in passes.items():
        sides[fid].append((team, n))
    lo, hi = POSSESSION_CLAMP
    out = []
    for r in appearances:
        s = sides[r[0]]
        own = next((n for t, n in s if t == r[1]), 0)
        opp = next((n for t, n in s if t != r[1]), 0)
        if len(s) != 2 or own <= 0 or opp <= 0:
            out.append(r)
            continue
        f = min(max(0.5 * (own + opp) / opp, lo), hi)
        r = list(r)
        for k in POSSESSION_STATS:
            if r[at[k]] is not None:
                r[at[k]] *= f
        out.append(tuple(r))
    return out


def player_xg(appearances):
    """_appearances rows with his expected goals (MC-0084) put in before the opponent's xG: his
    side's xG (the opponent's rows carry it) x XG_SCALE x his share of its shots on target, or
    GOALS_PER_SHOT_ON x his shots on target where the side has no xG."""
    at = 11 + STATS.index("shots_on") - 3
    son, xg = defaultdict(float), {}
    for r in appearances:
        son[(r[0], r[1])] += r[at] or 0
        if r[-1] is not None:
            xg[(r[0], r[1])] = r[-1]          # the opponent's xG, seen from this side
    sides = defaultdict(set)
    for fid, team in son:
        sides[fid].add(team)
    out = []
    for r in appearances:
        n = r[at] or 0
        other = [xg[(r[0], t)] for t in sides[r[0]] if t != r[1] and (r[0], t) in xg]
        own = other[0] if len(other) == 1 else None
        x = (XG_SCALE * own * n / son[(r[0], r[1])] if son[(r[0], r[1])] else 0.0) if own is not None \
            else GOALS_PER_SHOT_ON * n
        out.append(tuple(r[:-1]) + (x, r[-1]))
    return out


def _row_xg(stats):
    """His expected goals from an appearance's stats after STATS[3:] (player_xg), else from his shots on target."""
    n = len(STATS) - 3
    if len(stats) == n + 2:
        return stats[n] or 0.0
    return GOALS_PER_SHOT_ON * (stats[STATS.index("shots_on") - 3] or 0)


def _row_stats(r):
    """Stat dict for one appearance row from fixture_players."""
    d = dict(zip(STATS[3:], (x or 0 for x in r["stats"])))
    d["minutes"] = r["minutes"]
    d["pxg"] = _row_xg(r["stats"])
    d["starts"] = int(bool(r.get("started")))
    d["full"] = int(d["starts"] and (r["minutes"] or 0) >= 85)
    if r.get("opp_xg") is not None:
        d["xga"] = r["opp_xg"] * r["minutes"]
        d["xg_mins"] = r["minutes"]
    return d


class Window:
    """A player's last WINDOW_APPS appearances with running sums."""
    __slots__ = ("apps", "sums", "roles", "broad")

    def __init__(self):
        self.apps = deque()                # (kickoff, stats dict, role, broad position)
        self.sums = dict.fromkeys(SUMS + ("club_mins",), 0.0)   # club_mins: club rank x minutes; ("lg", league): minutes there
        self.roles = Counter()             # starting roles (LB, DM, ...)
        self.broad = Counter()             # API positions (G/D/M/F)

    def add(self, kickoff, stats, role, broad):
        self.apps.append((kickoff, stats, role, broad))
        for k, v in stats.items():
            self.sums[k] = self.sums.get(k, 0.0) + v
        if role:
            self.roles[role] += 1
        self.broad[broad] += 1
        while len(self.apps) > WINDOW_APPS:
            self._pop()

    def copy(self):
        w = Window()
        w.apps, w.sums, w.roles, w.broad = self.apps.copy(), self.sums.copy(), self.roles.copy(), self.broad.copy()
        return w

    def expire(self, now):
        while self.apps and self.apps[0][0] < now - timedelta(days=WINDOW_DAYS):
            self._pop()

    def _pop(self):
        _, stats, role, broad = self.apps.popleft()
        for k, v in stats.items():
            self.sums[k] -= v
        if role:
            self.roles[role] -= 1
        self.broad[broad] -= 1

    def label(self):
        """Most common starting role, else the fallback group for his broad position."""
        roles = +self.roles
        if roles:
            return roles.most_common(1)[0][0]
        broad = +self.broad
        return FALLBACK.get(broad.most_common(1)[0][0]) if broad else None

    def position(self):
        """Role group used for comparison (GK, CB, FB, DM, CM, AM, W, ST)."""
        return role_group(self.label()) if self.apps else None


def _appearances(conn):
    """Every appearance, from the local cache (cache.py), in fixture order:
    (fixture_id, team, player, minutes, started, position, role, rating, season, league_id,
    status, *STATS[3:], opponent xG). The rating column is the feed's match rating: the
    player pages show it (export.py); the ranks don't use it."""
    fcols = ", ".join(f"fp.{c}" for c in STATS[3:])
    return cached_rows(conn, "appearances", f"""
        select {WEEK.format('f.kickoff')} as part, fp.fixture_id, fp.team_id, fp.player_id,
               fp.minutes, fp.started, fp.position, fp.role, fp.rating::float8 as rating, f.season,
               f.league_id, f.status_short, {fcols}, ox.expected_goals::float8 as opp_xg
        from fixture_players fp join fixtures f using (fixture_id)
        left join fixture_team_stats ox on ox.fixture_id = fp.fixture_id and ox.team_id <> fp.team_id""",
        order_by="fixture_id, team_id, player_id")


def _other_seasons(conn):
    """Season totals (player_seasons) in the player leagues without per-match data, from the
    local cache: (player, team, league, season, broad position, minutes, appearances, rating,
    goals, assists, shots_on, key_passes, passes, pass_accuracy, tackles, interceptions, blocks,
    duels, duels_won, dribbles_won, fouls_committed, yellow, yellow-red, red, saves,
    goals_conceded, dribbled_past, penalties_committed). Also read by export.py."""
    return cached_rows(conn, "other_seasons", """
            select ps.season as part, ps.player_id, ps.team_id, ps.league_id, ps.season, left(ps.position, 1),
                   ps.minutes, ps.appearances, ps.rating::float8, ps.goals, ps.assists, ps.shots_on,
                   ps.key_passes, ps.passes, ps.pass_accuracy, ps.tackles, ps.interceptions, ps.blocks,
                   ps.duels, ps.duels_won, ps.dribbles_won, ps.fouls_committed, ps.yellow_cards,
                   ps.yellow_red_cards, ps.red_cards, ps.saves, ps.goals_conceded, ps.dribbled_past,
                   ps.penalties_committed
            from player_seasons ps where ps.minutes > 0 and not (ps.league_id = any(%s))""",
        [config.MATCH_PLAYER_LEAGUES], order_by="player_id, team_id, league_id")


def _adjusted(row, offsets):
    """Not used by the ranks; kept for experiments/player_club_strength. League-adjusted match
    rating of an appearance row (offsets: {(league, position): offset}), or None if unrated,
    with GOAL_RATING_BONUS taken off per goal for defensive roles."""
    if row[7] is None:
        return None
    r = row[7] - offsets.get((row[9], row[5]), 0.0)
    if row[11] and row[6]:
        r -= GOAL_RATING_BONUS.get(role_group(row[6]), 0.0) * row[11]
    return r


def _add_season(entry, row, rating=None):
    """Add one appearance row to a player-season's running sums, roles and positions (rating
    is ignored: an old argument experiments still pass)."""
    mins = row[3] or 0
    sums = entry["sums"]
    sums["minutes"] += mins
    for k, v in zip(STATS[3:], row[11:]):
        sums[k] += v or 0
    sums["pxg"] = sums.get("pxg", 0.0) + _row_xg(row[11:])
    if row[4]:
        sums["starts"] = sums.get("starts", 0) + 1
        sums["full"] = sums.get("full", 0) + (mins >= 85)
    if row[-1] is not None:              # opponent's xG in the match
        sums["xga"] += row[-1] * mins
        sums["xg_mins"] += mins
    if row[6]:
        entry["roles"][row[6]] += mins
    entry["broad"][row[5]] += mins


def season_group(entry):
    """The role group he started the most minutes in that season (starting roles summed by group:
    30% LW + 30% RW + 40% ST is a winger, not a striker); only off the bench: his broad position."""
    groups = Counter()
    for role, mins in entry["roles"].items():
        if mins > 0 and role_group(role):
            groups[role_group(role)] += mins
    if groups:
        return groups.most_common(1)[0][0]
    broad = +entry["broad"]
    return FALLBACK.get(broad.most_common(1)[0][0]) if broad else None


def _norms(apps):
    """{position: {metric: (mean, sd)}} from player-seasons with 900+ minutes in
    config.RATING_REFERENCE_LEAGUES."""
    seasons = defaultdict(lambda: {"sums": dict.fromkeys(SUMS, 0.0), "roles": Counter(), "broad": Counter()})
    for row in apps:
        if row[9] in REFERENCE:
            _add_season(seasons[(row[2], row[8])], row)
    groups = defaultdict(list)
    for entry in seasons.values():
        if entry["sums"]["minutes"] < 900:
            continue
        pos = season_group(entry)
        m = metrics(entry["sums"])
        if pos in WEIGHTS and m:
            groups[pos].append(m)
    norms = {}
    for pos, rows in groups.items():
        norms[pos] = {}
        for k in WEIGHTS[pos]:
            vals = [r[k] for r in rows if r[k] is not None]
            mean = sum(vals) / len(vals)
            sd = math.sqrt(sum((v - mean) ** 2 for v in vals) / len(vals)) or 1
            norms[pos][k] = (mean, sd)
    return norms


def _skill_norms(apps):
    """{metric: (mean, sd)} over every outfield player-season with 900+ minutes in
    config.RATING_REFERENCE_LEAGUES, all positions together: a skill is compared across the
    whole list, so a centre-back's finishing is set against everyone's."""
    seasons = defaultdict(lambda: {"sums": dict.fromkeys(SUMS, 0.0), "roles": Counter(), "broad": Counter()})
    for row in apps:
        if row[9] in REFERENCE:
            _add_season(seasons[(row[2], row[8])], row)
    rows = [m for entry in seasons.values() if entry["sums"]["minutes"] >= 900 and season_group(entry) in SKILL_MIX
            for m in [metrics(entry["sums"])] if m]
    out = {}
    for k in {k for recipe in RECIPES.values() for k in recipe}:
        vals = [r[k] for r in rows if r[k] is not None]
        mean = sum(vals) / len(vals) if vals else 0.0
        sd = math.sqrt(sum((v - mean) ** 2 for v in vals) / len(vals)) if vals else 0.0
        out[k] = (mean, sd or 1)
    return out


SKILL_SAMPLE_MINUTES = 900     # the players a skill score is a percentile among: listed outfield players with this many window minutes
SKILL_UNIT_MINUTES = 900       # a player's season in one league counts towards the league offsets from this many minutes
SKILL_OFFSET_MOVERS = 30       # a league's offset is shrunk towards 0 by n / (n + this), n its units of players seen in another league
MEMORY_APPS = 100              # a skill score reads his last this-many league appearances within this many days,
MEMORY_DAYS = 1100             # each counting half as much as one MEMORY_HALF_LIFE appearances later (finishing: MC-0119,
MEMORY_HALF_LIFE = 30          # from MC-0116; the rest: MC-0122, from MC-0121), ...
WINDOW_SKILLS = ("passing", "security", "goals_prevented", "distribution")   # ... but these, no better for it, read his window
SKILL_LEVEL_PULL = 0.75        # skill z moved down by this per 100 points of club strength below the reference level (MC-0033: the owner's judgement)


def _club_level(sums):
    """His minutes-weighted club strength over the window, or None with no minutes."""
    return sums["club_mins"] / sums["minutes"] if sums.get("minutes") and "club_mins" in sums else None


def skill_reference_level(players):
    """The minutes-weighted club strength of the listed outfield players with SKILL_SAMPLE_MINUTES
    or more whose window minutes are mostly in the reference leagues (MC-0033), or None."""
    total = weight = 0.0
    for sums, pos in players.values():
        minutes = sums.get("minutes") or 0
        if pos not in SKILL_MIX or minutes < SKILL_SAMPLE_MINUTES or "club_mins" not in sums:
            continue
        played = {k[1]: v for k, v in sums.items() if isinstance(k, tuple) and k[0] == "lg"}
        if sum(v for lg, v in played.items() if lg in REFERENCE) * 2 <= sum(played.values()):
            continue
        total += sums["club_mins"]
        weight += minutes
    return total / weight if weight else None


def _skill_z(m, norms, skill):
    """A skill's recipe over metrics m, per 90, against the skill norms (no pull towards the prior),
    or None if none of its stats is known."""
    known = [(k, w) for k, w in RECIPES[skill].items() if m[k] is not None]
    return sum(w * (m[k] - norms[k][0]) / norms[k][1] for k, w in known) if known else None


def skill_units(apps, norms):
    """[(player, season, league, minutes, {skill: z})]: every outfield player's season in each
    league with per-match data and SKILL_UNIT_MINUTES or more there (MC-0031)."""
    seasons = defaultdict(lambda: {"sums": dict.fromkeys(SUMS, 0.0), "roles": Counter(), "broad": Counter()})
    for row in apps:
        _add_season(seasons[(row[2], row[8], row[9])], row)
    out = []
    for (player, season, league), entry in seasons.items():
        if entry["sums"]["minutes"] < SKILL_UNIT_MINUTES or season_group(entry) not in SKILL_MIX:
            continue
        m = metrics(entry["sums"])
        if m:
            z = {skill: v for skill in RECIPES for v in [_skill_z(m, norms, skill)] if v is not None}
            out.append((player, season, league, entry["sums"]["minutes"], z))
    return out


def skill_league_offsets(units):
    """{league: {skill: offset}}: how much higher a skill's z runs in each league than in the
    reference leagues for the same player (MC-0031, experiments/skill_league/DESIGN.md). For each
    skill, z = player + league fitted by alternating means over the units, shifted so the reference
    leagues' units average 0, each league's offset shrunk towards 0 by n / (n + SKILL_OFFSET_MOVERS)
    with n its units whose player has a unit in another league."""
    leagues_of = defaultdict(set)
    for player, _, league, _, _ in units:
        leagues_of[player].add(league)
    movers = Counter(league for player, _, league, _, _ in units if len(leagues_of[player]) > 1)
    out = defaultdict(dict)
    for skill in RECIPES:
        rows = [(player, league, z[skill]) for player, _, league, _, z in units if skill in z]
        if not rows:
            continue
        lg = {league: 0.0 for _, league, _ in rows}
        for _ in range(200):
            by_p = defaultdict(list)
            for player, league, z in rows:
                by_p[player].append(z - lg[league])
            pl = {player: sum(v) / len(v) for player, v in by_p.items()}
            by_l = defaultdict(list)
            for player, league, z in rows:
                by_l[league].append(z - pl[player])
            new = {league: sum(v) / len(v) for league, v in by_l.items()}
            moved = max(abs(new[k] - lg[k]) for k in new)
            lg = new
            if moved <= 1e-6:
                break
        ref = [lg[league] for _, league, _ in rows if league in REFERENCE]
        centre = sum(ref) / len(ref) if ref else 0.0
        for league, v in lg.items():
            n = movers[league]
            out[league][skill] = (v - centre) * n / (n + SKILL_OFFSET_MOVERS)
    return dict(out)


# Keepers' skills (MC-0037): each from one figure over his rating window, set against other keepers
KEEPER_SKILLS = {
    "shot_stopping": lambda m: m["save_pct"],                                   # saves / shots on target faced
    "goals_prevented": lambda m: m["team_xga"] - m["conceded"]                  # his team's xG conceded less goals
                       if m["team_xga"] is not None and m["conceded"] is not None else None,   # conceded, per 90 (no post-shot xG)
    "distribution": lambda m: m["pass_acc"],
}


def _keeper_skills(players, pull, reference, memory=None):
    """{keeper: {skill: raw score}} with the window minutes: each KEEPER_SKILLS figure standardised
    against the keepers with SKILL_SAMPLE_MINUTES or more, moved down by the one-way level pull as
    the outfield skills are, then pulled towards MINUTES_PRIOR with few minutes. memory: as skill_scores."""
    figures, read = {}, {}
    for player, (sums, pos) in players.items():
        if pos != "GK" or not sums.get("minutes"):
            continue
        read[player] = {skill: sums if skill in WINDOW_SKILLS else (memory or {}).get(player, sums) for skill in KEEPER_SKILLS}
        figures[player] = (sums, {skill: v for skill, f in KEEPER_SKILLS.items() for v in [f(metrics(read[player][skill]))]
                                  if v is not None})
    norms = {}
    for skill in KEEPER_SKILLS:
        vals = [f[skill] for sums, f in figures.values() if skill in f and sums["minutes"] >= SKILL_SAMPLE_MINUTES]
        if vals:
            mean = sum(vals) / len(vals)
            norms[skill] = (mean, math.sqrt(sum((v - mean) ** 2 for v in vals) / len(vals)) or 1)
    out = {}
    for player, (sums, f) in figures.items():
        scores = {}
        for skill, v in f.items():
            if skill in norms:
                minutes, club = read[player][skill]["minutes"], _club_level(read[player][skill])
                lift = pull * min(club - reference, 0.0) / 100 if reference is not None and club is not None else 0.0
                scores[skill] = ((((v - norms[skill][0]) / norms[skill][1] + lift) * minutes + MINUTES_PRIOR * SHRINK_MINUTES)
                                 / (minutes + SHRINK_MINUTES))
        out[player] = (sums["minutes"], scores)
    return out


def memory_sums(appearances, listed):
    """{player: sums} for the skill scores (MC-0119, MC-0122): the listed players' stats, club strength
    and league minutes over their last MEMORY_APPS appearances within MEMORY_DAYS of the newest,
    weighted 0.5 ^ (appearances since / MEMORY_HALF_LIFE).
    appearances: (kickoff, player, _row_stats dict with club_mins and ("lg", league)), newest first."""
    out, seen, oldest = {}, Counter(), None
    for kickoff, player, stats in appearances:
        oldest = oldest or kickoff - timedelta(days=MEMORY_DAYS)
        if kickoff < oldest:
            break
        if player not in listed or not stats["minutes"] or seen[player] >= MEMORY_APPS:
            continue
        sums = out.setdefault(player, dict.fromkeys(SUMS + ("club_mins",), 0.0))
        w = 0.5 ** (seen[player] / MEMORY_HALF_LIFE)
        seen[player] += 1
        for k, v in stats.items():
            sums[k] = sums.get(k, 0.0) + w * v
    return out


def skill_scores(players, norms, offsets=None, level_pull=None, memory=None):
    """{player: {skill: 0-100}} for players {player: (window sums, role group)}: each skill's
    recipe over his rating window, per 90, against every outfield regular (norms, _skill_norms),
    less his leagues' offsets (skill_league_offsets, weighted by his window minutes in each:
    MC-0031), moved down by level_pull (SKILL_LEVEL_PULL unless given) per 100 points his club
    strength sits below the reference level (skill_reference_level: MC-0033), pulled towards MINUTES_PRIOR with few minutes as a position score is, then as a
    percentile among the listed outfield players with SKILL_SAMPLE_MINUTES or more. Only the skills
    his position is scored on (skills_scored), each against the players of positions that use it (MC-0035):
    a centre-back has no finishing score, a winger no solidity. Keepers have their own three
    (KEEPER_SKILLS, MC-0037), against other keepers. memory: {player: sums} to score every
    skill but WINDOW_SKILLS on instead of his window (memory_sums). For the lists on the site: nothing in the
    ranks reads them."""
    raw = {}
    pull = SKILL_LEVEL_PULL if level_pull is None else level_pull
    reference = skill_reference_level(players) if pull else None

    def score(sums, skill):
        m, minutes, club = metrics(sums), sums["minutes"], _club_level(sums)
        # one way only (owner, 2026-10-22): below the reference level a player comes down, above it
        # nobody is lifted, so a strong club doesn't hand out skills its players don't show
        lift = pull * min(club - reference, 0.0) / 100 if reference is not None and club is not None else 0.0
        played = {k[1]: v for k, v in sums.items() if isinstance(k, tuple) and k[0] == "lg" and v > 0}
        total = sum(played.values())
        level = sum(v * (offsets or {}).get(lg, {}).get(skill, 0.0) for lg, v in played.items()) / total if total else 0.0
        z = sum(w * (m[k] - norms[k][0]) / norms[k][1] for k, w in RECIPES[skill].items() if m[k] is not None)
        return ((z - level + lift) * minutes + MINUTES_PRIOR * SHRINK_MINUTES) / (minutes + SHRINK_MINUTES)

    for player, (sums, pos) in players.items():
        if pos not in SKILL_MIX or not metrics(sums):
            continue
        longer = (memory or {}).get(player, sums)
        read = {skill: sums if skill in WINDOW_SKILLS else longer for skill in skills_scored(pos)}
        raw[player] = (sums["minutes"], {skill: score(s, skill) for skill, s in read.items()
                                         if any(metrics(s)[k] is not None for k in RECIPES[skill])})
    raw.update(_keeper_skills(players, pull, reference, memory))
    sample = {skill: sorted(v[skill] for mins, v in raw.values() if mins >= SKILL_SAMPLE_MINUTES and skill in v)
              for skill in (*RECIPES, *KEEPER_SKILLS)}
    pct = lambda ref, x: 100 * bisect.bisect_left(ref, x) / len(ref) if ref else None
    return {player: {skill: round(pct(sample[skill], x), 3) for skill, x in v.items() if sample[skill]}
            for player, (_, v) in raw.items()}


SOFT_FROM = 86             # ranks above this bend smoothly towards 100 instead of piling up at a hard
                           # cap: SOFT_FROM + (100 - SOFT_FROM) x (1 - exp(-(r - SOFT_FROM) / (100 - SOFT_FROM)))


GAP_SCALE = 0.85           # every rank's gap to 100 is scaled by this, so low ranks are lifted more than
                           # high ones (95 -> 95.8, 75 -> 78.8, 60 -> 66): the lower half was spread too far down


def soft_ceiling(r):
    """Squeeze ranks above SOFT_FROM so the best spread out below 100 (Van Dijk's seasons were
    all ~99 against the hard cap) instead of being clipped, then scale every rank's gap to 100
    by GAP_SCALE. Order is kept."""
    if r > SOFT_FROM:
        room = 100 - SOFT_FROM
        r = SOFT_FROM + room * (1 - math.exp(-(r - SOFT_FROM) / room))
    return 100 - (100 - max(r, 0)) * GAP_SCALE


def unsoft_ceiling(r):
    """The rank before soft_ceiling (its inverse), so points can be added where they aren't squeezed."""
    r = 100 - (100 - r) / GAP_SCALE
    if r > SOFT_FROM:
        room = 100 - SOFT_FROM
        r = SOFT_FROM - room * math.log(max(1 - (r - SOFT_FROM) / room, 1e-9))
    return r


SQUAD_MARKDOWN = 0.2       # a player under his FULL_SHARE of club minutes is scaled down by up to this
GK_RANK_REDUCTION = 5.0   # MC-0068: applied once to finished ranks, after fitting the age curve
GK_CLUB_OFFSET = 6         # keeper rank = 100 x club / CLUB_RANK_MAX - this + GK_RATING_WEIGHT x (pct - 50)
GK_RATING_WEIGHT = 0.2
GK_FULL_SHARE = 0.8        # keepers playing less than this share of their club's minutes are scaled down, up to 20% (backups)
DROPPED_POINTS = 0.0       # MC-0074: most a keeper loses for being on the bench when fit (dropped_penalty); the data chose 0 of 0-3
RECENT_POINTS = 4.0        # MC-0075 (owner's decision): most a fit keeper loses for not starting his club's recent league matches
RECENT_KEEPER_MATCHES = 5  # MC-0075: of his club's last this-many league matches this season


def published_rank(rank, group):
    """The common Ability scale for seasons, projections and match-day ranks."""
    value = round(rank, 1)
    return max(0.0, round(value - GK_RANK_REDUCTION, 1)) if group == "GK" else value


def first_choice_share(benches, player, seasons):
    """MC-0074: a keeper's starts / (starts + bench appearances) over these seasons' league totals
    ({(player, season): [starts, bench]}); None with neither (injured, away or new)."""
    starts = sum(benches.get((player, y), (0, 0))[0] for y in seasons)
    bench = sum(benches.get((player, y), (0, 0))[1] for y in seasons)
    return starts / (starts + bench) if starts + bench else None


def recent_share(matches, player):
    """MC-0075: his minutes over these matches ({player: minutes} each) as a share of all of them, at most 1."""
    return min(sum(m.get(player, 0) or 0 for m in matches) / (90 * len(matches)), 1.0) if matches else 0.0


def dropped_penalty(rank, share, points=None):
    """MC-0074: a keeper's published rank less up to `points` (DROPPED_POINTS) for being dropped
    when fit: nothing at GK_FULL_SHARE of the matches he was fit for or more, all of it at none."""
    if share is None:
        return rank
    cut = DROPPED_POINTS if points is None else points
    return max(0.0, round(rank - cut * min(1.0, max(0.0, (GK_FULL_SHARE - share) / GK_FULL_SHARE)), 1))



RATING_CAPS_FILE = __import__("pathlib").Path(__file__).with_name("rating_caps.json")
CAP_RELEASE_MINUTES = 450  # MC-0078: a hand-set cap holds until he plays this many league minutes after it was set


def load_rating_caps(path=None):
    """MC-0078 (the owner's decision): {player: (most his current rating may be, date set)} from the
    hand-kept rating_caps.json (not fingerprinted; the version configuration records it). No file: no caps."""
    try:
        entries = json.loads((path or RATING_CAPS_FILE).read_text())["caps"]
    except FileNotFoundError:
        return {}
    return {int(e["player"]): (float(e["rating"]), date.fromisoformat(e["set"])) for e in entries}


def held_caps(caps, fixtures, apps):
    """The caps still holding: a player's cap lapses once he has played CAP_RELEASE_MINUTES league
    minutes in matches from the day it was set (specific evidence of his own, which the model then
    rates). fixtures: (fixture, kickoff, home, away, upcoming, season); apps: {fixture: [appearance]}."""
    played = Counter()
    for fid, kick, _, _, upcoming, _ in fixtures:
        if upcoming:
            continue
        for a in apps.get(fid, ()):
            cap = caps.get(a["player"])
            if cap and kick.date() >= cap[1]:
                played[a["player"]] += a["minutes"] or 0
    return {p: r for p, (r, _) in caps.items() if played[p] < CAP_RELEASE_MINUTES}


def apply_caps(held, this_season, season_rows, projections, position_ranks):
    """His current season rank, projections and position ranks at most his held cap (never raised)."""
    rows = [(p, y, min(r, held[p]) if y == this_season and p in held else r, m, t) for p, y, r, m, t in season_rows]
    for p in set(held) & set(projections):
        projections[p] = {y: min(r, held[p]) for y, r in projections[p].items()}
    for p in set(held) & set(position_ranks):
        position_ranks[p] = {g: min(r, held[p]) for g, r in position_ranks[p].items()}
    return rows


EARLY_FORM = True          # MC-0139 (the owner's request, from MC-0138): breakouts are moved by early_form
EARLY_FORM_FILE = __import__("pathlib").Path(__file__).with_name("early_form.json")
EARLY_FORM_SHA = "14f972669ff701dad78423d09a02dd21daa9a1977d2609ca9da9d34e4d7944b8"   # its bytes, so a refit is a new model version
EARLY_FORM_MINUTES = 270   # league minutes in a season before it says anything
EARLY_FORM_SEEN = 120      # days since his last match after which it stops
EARLY_FORM_RAMP = (2.5, 7.5)   # points above his past where the move starts, and where it is whole
EARLY_FORM_STATS = ("xg_fin", "goals", "assists", "shots_on", "key_passes", "dribbles_won", "passes", "pass_acc",
                    "duels_pct", "tackles_int", "dribbled_past")


def load_early_form():
    """The averages, spreads and weights early_form uses (experiments/breakouts_only/release.py)."""
    raw = EARLY_FORM_FILE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != EARLY_FORM_SHA:
        raise RuntimeError("early_form.json is not the file this model was released with")
    return json.loads(raw)


def early_form(apps, kicks, team_rank, born, now, fit=None):
    """MC-0139: ({player: points to move his rank this season}, {player: role group}) for outfield
    players with EARLY_FORM_MINUTES in the season they last played in. The season under way is left
    out until he has them in it (MC-0141, from MC-0140), so last season's move lasts through the
    summer and his first matches, until EARLY_FORM_SEEN days after last season's last one. apps: player_xg rows; kicks: {fixture: kickoff};
    now: {player: his season rank as it stands}. As tested in experiments/breakouts_only, so its
    averages, percentiles and age curve are that test's (the file's), not this run's."""
    fit = fit or load_early_form()
    norms, wide, ref = fit["norms"], fit["all_norms"], fit["percentiles"]
    slope, start = fit["age_slope"]
    peak = min(max(-start / slope if slope < 0 else 27, 22), 31)

    def curve(age):                      # points below his peak at an age, flat outside 17 to 36
        a = min(max(age, 17), 36)
        return slope * (a * a - peak * peak) / 2 + start * (a - peak)

    def blank():
        return {"sums": dict.fromkeys(SUMS, 0.0), "roles": Counter(), "broad": Counter(), "club": [0.0, 0.0]}

    def add(e, r):
        _add_season(e, r)
        lt = team_rank.get((r[0], r[1]))
        if lt is not None:
            e["club"][0] += lt * r[3]
            e["club"][1] += r[3]

    def evidence(e):                     # (rank these matches alone give him, club level, role group)
        g = season_group(e)
        if g == "GK" or g not in norms or not e["club"][1]:
            return None
        m, club = e["sums"]["minutes"], e["club"][0] / e["club"][1]
        score = (_stat_score(e["sums"], g, norms) * m + MINUTES_PRIOR * SHRINK_MINUTES) / (m + SHRINK_MINUTES)
        return final_rank(stretched_pct(score, ref[g]), club, g), club, g

    leagues, by = set(config.MATCH_PLAYER_LEAGUES), defaultdict(list)
    for r in apps:
        if r[10] == "FT" and r[9] in leagues and r[3] and r[0] in kicks:
            by[r[2]].append(r)
    if not by:
        return {}, {}
    cut = max(kicks[r[0]] for rows in by.values() for r in rows)
    newest = max(r[8] for rows in by.values() for r in rows)
    born, moves, groups = dict(born), {}, {}
    for player, rows in by.items():
        if player not in now or player not in born:
            continue
        if sum(r[3] for r in rows if r[8] == newest) < EARLY_FORM_MINUTES:
            rows = [r for r in rows if r[8] != newest]
            if not rows:
                continue
        rows.sort(key=lambda r: kicks[r[0]])
        season = rows[-1][8]
        if kicks[rows[-1][0]] < cut - timedelta(days=EARLY_FORM_SEEN):
            continue
        age = (cut - datetime.combine(born[player], time(), timezone.utc)).days / 365.25
        if not BIRTH_AGES[0] <= age <= BIRTH_AGES[1]:
            continue
        seasons = defaultdict(blank)
        for r in rows:
            add(seasons[r[8]], r)
        this = seasons[season]
        mins = this["sums"]["minutes"]
        if mins < EARLY_FORM_MINUTES:
            continue
        ev = {y: v for y, e in seasons.items() for v in [evidence(e)] if v}
        if season not in ev:
            continue
        rank, club, g = ev[season]
        groups[player] = g
        total, weight = PRIOR_LEVEL["OUT"] * PRIOR_MINUTES, PRIOR_MINUTES
        for y, v in ev.items():          # his level from the seasons before
            if y != season:
                w = seasons[y]["sums"]["minutes"] * LEVEL_DECAY ** (season - y)
                total += w * (v[0] - curve(age - (season - y)))
                weight += w
        gap = rank - total / weight - curve(age)
        gate = min(max((gap - EARLY_FORM_RAMP[0]) / (EARLY_FORM_RAMP[1] - EARLY_FORM_RAMP[0]), 0), 1)
        if not gate:
            continue
        last = blank()
        for r in rows[-8:]:
            add(last, r)
        late = evidence(last)
        up, young = gap / 10, max(22 - age, 0) / 3
        stepped = float(season - 1 in ev and club >= ev[season - 1][1] + 40)
        m = metrics(this["sums"])
        r0 = (now[player] - 70) / 10
        x = {"live": r0, "live_squared": r0 * r0, "age": (age - 25) / 5, "old": max(age - 29, 0) / 5,
             "club": (club - 900) / 100, "above": up, "below": 0.0, "above_young": up * young,
             "above_new_level": up * stepped, "young": young, "new_level": stepped,
             "last_eight": min(max(late[0] - rank, -20), 20) / 10 if late else 0.0,
             "starts": this["sums"].get("starts", 0) / sum(r[8] == season for r in rows),
             "minutes": math.log(mins / 900),
             "past_minutes": math.log1p(sum(seasons[y]["sums"]["minutes"] for y in ev if y != season) / 900),
             "group_" + g: 1.0}
        for k in EARLY_FORM_STATS:
            mean, sd = wide[g][k]
            x["stat_" + k] = min(max((m[k] - mean) / sd, -4), 4) if m[k] is not None else 0.0
        moves[player] = gate * (fit["start"] + sum(fit["weights"][k] * v for k, v in x.items()))
    return moves, groups


def apply_early_form(moves, groups, this_season, season_rows, projections, position_ranks):
    """His rank this season, projections and position ranks moved by early_form, none of them raised
    past the best rank its line (SPREAD_GROUPS) had before: TOP_CAP and OWN_BEST_CAP still hold."""
    top = defaultdict(float)
    for p, y, r, _, _ in season_rows:
        if y == this_season and p in groups:
            line = SPREAD_GROUPS[groups[p]]
            top[line] = max(top[line], r)

    def moved(r, by, line):
        return round(max(min(r + by, max(r, top.get(line, 100.0))), 0.0), 1)
    rows = [(p, y, moved(r, moves[p], SPREAD_GROUPS[groups[p]]) if y == this_season and p in moves else r, m, t)
            for p, y, r, m, t in season_rows]
    for p in set(moves) & set(projections):
        projections[p] = {y: moved(r, moves[p], SPREAD_GROUPS[groups[p]]) for y, r in projections[p].items()}
    for p in set(moves) & set(position_ranks):
        position_ranks[p] = {g: moved(r, moves[p], SPREAD_GROUPS[g]) for g, r in position_ranks[p].items()}
    return rows


def keeper_rank(pct, club, share=None):
    """Keepers: a keeper's rating percentile is mostly noise (season ratings repeat ~0.3, and
    regular Premier League keepers all sit within 6.8-7.05), so stretching it over the whole
    scale gave near-random ranks. The rank leans on club level instead - good clubs sign good
    keepers - and the rating moves it by up to about +/-10. A keeper who plays less than
    GK_FULL_SHARE of his club's minutes (a backup) is scaled down by up to 20%, so a No. 2 at a
    top club isn't rated as elite; it's a share of the games so far, so early season is fine."""
    r = 100 * min(club / CLUB_RANK_MAX, 1) - GK_CLUB_OFFSET + GK_RATING_WEIGHT * (pct - 50)
    if share is not None:
        r *= min(1.0, 1 - SQUAD_MARKDOWN + SQUAD_MARKDOWN * share / GK_FULL_SHARE)
    return soft_ceiling(r)


OUT_CLUB_OFFSET = 8        # outfield rank = 100 x club / CLUB_RANK_MAX - this + OUT_STATS_WEIGHT x (pct - 50)
OUT_STATS_WEIGHT = 0.3     # stats move an outfield player up to about +/-15 (keepers +/-10: noisier)
OUT_FULL_SHARE = 0.7       # outfield players under this share of club minutes are scaled down, up to 20%
ELITE_FROM = 90            # outfield stats above this percentile earn ELITE_WEIGHT more per percentile,
ELITE_WEIGHT = 1.0         # up to +10: great players at clubs below the very top can reach the high 90s
# Positions aren't worth the same: a 97th-percentile full-back isn't a 94th-percentile striker.
# How far stats move each role group (x the stats part), and a flat offset per group. Set by
# judgement, not measured: results can't separate position value (XI ratings added nothing on
# top of club rank). With these Haaland (94-96) is above Davies (89-90), Kane above Alexander-Arnold.
# Defenders and midfielders since 2026-12-15 (MC-0062; were CB, FB, WB .7, DM, CM .85): club level
# carries more of their rank, as the owner asked ("defenders need to be stronger linked to teams")
POSITION_STATS = {"ST": 1.0, "W": 1.0, "AM": 1.0, "CM": 0.70, "DM": 0.60, "CB": 0.40, "FB": 0.40, "WB": 0.45}
POSITION_OFFSET = {"ST": 2, "W": 1, "AM": 1, "CM": 0, "DM": -1, "CB": -2, "FB": -3, "WB": -3}
# Stats move a player further from his club's level the stronger the club: as OUT_STATS_WEIGHT
# at a club rated TOP_STATS_FROM or below, rising to TOP_STATS times it at TOP_STATS_FULL and
# above. An average season at a top club used to cost nothing (the club's level alone put an
# ordinary regular in the world's top ten for his position); at weaker clubs nothing changes, so
# big numbers in weaker leagues count as they did
TOP_STATS = 2.0
TOP_STATS_FROM = 950.0
TOP_STATS_FULL = 1080.0


def outfield_rank(pct, club, share=None, pos=None):
    """Outfield players, like keepers, start from club level - a regular for a strong club is
    good evidence of quality - and their stats move them up or down. Elite stats (above
    ELITE_FROM) earn extra, so the club's level doesn't cap a great player (Messi at PSG, ~1040:
    87 -> 92.5 with the soft ceiling). A player under OUT_FULL_SHARE of his club's minutes (squad player) is scaled
    down by up to 20%. pos (role group) weights the stats and adds its offset (POSITION_STATS,
    POSITION_OFFSET)."""
    top = 1 + (TOP_STATS - 1) * min(max((club - TOP_STATS_FROM) / (TOP_STATS_FULL - TOP_STATS_FROM), 0.0), 1.0)
    stats = OUT_STATS_WEIGHT * top * (pct - 50) + ELITE_WEIGHT * max(0.0, pct - ELITE_FROM)
    r = (100 * min(club / CLUB_RANK_MAX, 1) - OUT_CLUB_OFFSET + POSITION_STATS.get(pos, 1.0) * stats
         + POSITION_OFFSET.get(pos, 0))
    if share is not None:
        r *= min(1.0, 1 - SQUAD_MARKDOWN + SQUAD_MARKDOWN * share / OUT_FULL_SHARE)
    return soft_ceiling(r)


def final_rank(pct, club, pos, share=None):
    return keeper_rank(pct, club, share) if pos == "GK" else outfield_rank(pct, club, share, pos)


def stretched_pct(score, ref):
    """Percentile of score in sorted ref, except the top decile, which is spread by how far the
    score is above the 90th percentile (90 there, 100 at the 99.9th), so the best stand apart
    instead of all sitting at ~99."""
    n = len(ref)
    p = 100 * bisect.bisect_left(ref, score) / n
    if p < 90:
        return p
    lo, hi = ref[int(0.9 * n)], ref[min(int(0.999 * n), n - 1)]
    return 90 + 10 * min(max((score - lo) / (hi - lo), 0), 1) if hi > lo else p


def club_factor(club):
    """Multiplier for club level: sqrt(club / CLUB_RANK_MAX), capped at 1. The square root keeps
    the club's level in the rank but halves the gaps (Real Madrid 1063 vs Bayern 1121: 0.94 vs
    0.97 rather than 0.89 vs 0.93)."""
    return math.sqrt(min(club / CLUB_RANK_MAX, 1))


def _stat_score(sums, pos, norms):
    m = metrics(sums)
    if not m or pos not in norms:
        return None
    return sum(w * (m[k] - norms[pos][k][0]) / norms[pos][k][1]
               for k, w in WEIGHTS[pos].items() if m[k] is not None)


def _season_ranks(conn, norms, apps, team_rank, retired, position_ranks=None, projections=None,
                  keeper_share_markdown=True, unmatched=None, spread_marks=None):
    """[(player, season, rank, minutes, gap-season club or None)] (see module docstring).
    team_rank: {(fixture, team): LT ALGO going into the match}."""
    q = lambda sql, p=None: conn.execute(sql, p).fetchall()
    return season_model(
        norms, apps, team_rank,
        born=q("select player_id, birth_date from players where birth_date is not null"),
        team_level=q("""select h.team_id, f.season, avg(h.lt_before), count(*) from team_rank_history h
                        join fixtures f using (fixture_id) group by 1, 2"""),
        careers=q("select player_id, season, team_id from player_career_teams where season > 0"),
        covered=q("select distinct fp.team_id, f.season from fixture_players fp join fixtures f using (fixture_id)"),
        team_games=q("""select team_id, season, count(*) from (
               select home_team_id as team_id, season from fixtures
               where league_id = any(%(l)s) and status_short in ('FT', 'AET', 'PEN')
               union all
               select away_team_id, season from fixtures
               where league_id = any(%(l)s) and status_short in ('FT', 'AET', 'PEN')) g
           group by 1, 2""", {"l": config.PLAYER_LEAGUES}),
        other_seasons=_other_seasons(conn),
        retired=retired, position_ranks=position_ranks, projections=projections,
        keeper_share_markdown=keeper_share_markdown, squad_absence=SQUAD_ABSENCE,
        exact_role_pct=EXACT_ROLE_PCT, match_spreads=MATCH_SPREADS, unrated=q(UNRATED_SQL), unmatched=unmatched,
        spread_marks=spread_marks)


# Players to rate from nothing if they have no minutes here (season_model's unrated): anyone on an
# injury list in the last 60 days, and every current squad member (MC-0079) with his club. Broad
# position from his club's latest squad list, else his latest player_seasons row; Attacker is F
UNRATED_SQL = """
    with candidates as (
             select i.player_id, null::int as team_id from injuries i join fixtures f using (fixture_id)
             where f.kickoff > now() - interval '60 days'
             union all
             select player_id, team_id from team_squads),
         latest as (select distinct on (team_id) team_id, players from squad_snapshots
                    order by team_id, captured_at desc, snapshot_id desc),
         listed as (select (x->>'player')::int as player_id, left(x->>'position', 1) as broad
                    from latest, jsonb_array_elements(players) x where x->>'player' is not null),
         recent as (select distinct on (player_id) player_id, left(position, 1) as broad from player_seasons
                    where player_id in (select player_id from candidates) order by player_id, season desc)
    select distinct on (c.player_id) c.player_id, translate(coalesce(l.broad, r.broad, 'M'), 'A', 'F'), c.team_id
    from candidates c left join listed l using (player_id) left join recent r using (player_id)
    order by c.player_id, c.team_id nulls last"""


def season_model(norms, apps, team_rank, born, team_level, careers, covered, team_games=(),
                 other_seasons=(), retired=None, detail=None, position_ranks=None,
                 projections=None, unrated=(), keeper_share_markdown=True, unproven_start=False,
                 squad_absence=False, exact_role_pct=False, match_spreads=False, unmatched=None,
                 spread_marks=None):
    """Season ranks: every player follows the age curve through all his seasons, from a level
    of his own, and only leaves it where he has the minutes to (see module docstring). Query
    results come in as rows so this can be run offline. other_seasons: player_seasons rows
    (season totals) from leagues without per-match data. retired: {player: last season}, no
    estimates after it (retired_players). detail: a dict to fill with the
    workings per (player, season): (evidence, weight, level, curve), for checking.
    position_ranks: a dict to fill with {player: {role group: rank}} (see below). projections: a
    dict to fill with {player: {season: rank}} for the FUTURE_SEASONS after the current one.
    unrated: (player, broad position letter) rows; those with no minutes anywhere here are rated
    from the prior and their age curve alone. keeper_share_markdown=False: keepers' evidence takes
    no season-share markdown (MC-0074: a keeper is rated on ability, not selection).
    unproven_start (MC-0071): a season at a club we track with no minutes, or fewer than
    GAP_CLUB_MINUTES, reads as that club's UNPROVEN_PCT regular (blended with what he did
    play), his prior starts there instead of PRIOR_LEVEL, and a player with no birth date reads
    as ASSUMED_AGE in his latest season, not as peak age.
    squad_absence (MC-0076): an outfield season at a club we track with under GAP_CLUB_MINUTES
    adds evidence of his own level + curve that season, times the squad markdown at his share of
    the club's minutes (0.8 with none), weighted GAP_CLUB_MINUTES less his minutes, so seasons
    without playing count against him; a player with no birth date reads as ASSUMED_AGE.
    exact_role_pct (MC-0081): a season's stat percentile is a blend, by his starting minutes in each
    role of his role group, of the percentile among reference regulars whose main role in that
    group was the same (LB and RB apart, LM and RM apart from LW and RW), so every role has the
    same share of players in each percentile band; a role with under ROLE_POOL_MIN reference
    seasons, and a season with no start in the group, use the role group's percentile.
    match_spreads (MC-0082): at the end, each season's ranks in each role group (the one he started
    most minutes in that season, else his own) are mapped onto the spread of all that season's regulars, keeping each group's
    order (match_spreads below); projections use the latest season's maps, and position ranks the
    map of the position's group."""
    seasons = defaultdict(lambda: {"sums": dict.fromkeys(SUMS, 0.0), "roles": Counter(), "broad": Counter(),
                                   "club": [0.0, 0.0], "games": 0, "ref_mins": 0})
    team_games = {(t, y): n for t, y, n in team_games}
    team_level = {(t, y): (float(r), n) for t, y, r, n in team_level}
    for row in apps:
        if row[10] not in ("FT", "AET", "PEN"):
            continue
        e = seasons[(row[2], row[8])]
        _add_season(e, row)
        club = team_rank.get((row[0], row[1]))
        if club is not None:
            e["club"][0] += club * (row[3] or 0)
            e["club"][1] += row[3] or 0
        e["games"] = max(e["games"], team_games.get((row[1], row[8]), 0))
        if row[9] in REFERENCE:
            e["ref_mins"] += row[3] or 0
    born = dict(born)
    top = max((row[8] for row in apps), default=None)   # MC-0080: an impossible birth date is no birth date
    if top is not None:                                  # (the feed's 2026-09-23 placeholder, coaches' dates)
        born = {p: b for p, b in born.items()
                if BIRTH_AGES[0] <= top - b.year - ((b.month, b.day) > (7, 1)) <= BIRTH_AGES[1]}

    # 1. Each season's evidence: his clubs' LT ALGO over his matches, moved by his stat score
    #    that season (percentile among 900+ minute seasons in his role group), scaled down up to
    #    20% if he played under OUT_FULL_SHARE of his club's minutes (GK_FULL_SHARE for keepers):
    #    a rotation player at a top club is evidence of being below its regulars, not at them
    raw = {}                   # (player, season) -> (stat score, minutes, role group, club)
    share = {k: min(e["sums"]["minutes"] / (90 * e["games"]), 1.0) for k, e in seasons.items() if e["games"]}
    for (player, season), e in seasons.items():
        mins = e["sums"]["minutes"]
        if mins <= 0 or not e["club"][1]:
            continue
        pos = season_group(e)
        sc = _stat_score(e["sums"], pos, norms)
        if sc is not None:
            raw[(player, season)] = (sc, mins, pos, e["club"][0] / e["club"][1])
    ref = defaultdict(list)              # percentiles are among 900+ minute seasons in the reference leagues
    role_ref = defaultdict(list)         # MC-0081: and among those whose main role in the group was the same

    def in_group(key, pos):              # {role: starting minutes} in his season's role group
        return {r: m for r, m in seasons[key]["roles"].items() if m > 0 and role_group(r) == pos}
    for key, (sc, mins, pos, _) in raw.items():
        if seasons[key]["ref_mins"] >= 900:
            ref[pos].append(sc)
            roles = in_group(key, pos)
            if roles:
                role_ref[max(sorted(roles), key=roles.get)].append(sc)
    for v in (*ref.values(), *role_ref.values()):
        v.sort()

    def pct(score, pos):
        return stretched_pct(score, ref[pos]) if ref.get(pos) else 50.0

    def season_pct(key, score, pos):
        if not exact_role_pct:
            return pct(score, pos)
        roles = in_group(key, pos)
        if not roles:                                      # never started in the group: the group's
            return pct(score, pos)
        return sum(m * (stretched_pct(score, role_ref[r]) if len(role_ref[r]) >= ROLE_POOL_MIN
                        else pct(score, pos)) for r, m in roles.items()) / sum(roles.values())
    marked = lambda k, pos: None if pos == "GK" and not keeper_share_markdown else share.get(k)
    evidence = {k: (final_rank(season_pct(k, sc, pos), club, pos, marked(k, pos)), mins, pos)
                for k, (sc, mins, pos, club) in raw.items()}

    #    Seasons in leagues without per-match data (Portugal, Belgium, ...) from their season
    #    totals (player_seasons), scored the same way against the same players, at the club's
    #    real level that season. Pass accuracy is left out where the API has none, and failed
    #    dribbles everywhere (the season totals have no attempts). Merged, minutes-weighted, with any per-match evidence
    #    for the same season (a January move)
    main_pos = {}
    for (player, season), (sc, mins, pos, club) in raw.items():
        main_pos.setdefault(player, Counter())[pos] += mins
    other = defaultdict(lambda: {"sums": dict.fromkeys(SUMS, 0.0), "acc": True, "club": [0.0, 0.0],
                                 "teams": Counter(), "broad": Counter(), "games": 0, "known": set(), "apps": 0})
    for (player, team, league, season, broad, mins, n_apps, rating, goals, assists, shots_on, key_passes,
         passes, pass_acc, tackles, interceptions, blocks, duels, duels_won, dribbles_won, fouls, yellow,
         yellow_red, red, saves, conceded, dribbled_past, pens_committed) in other_seasons:
        e = other[(player, season)]
        sums = e["sums"]
        sums["minutes"] += mins
        for k, v in (("goals", goals), ("assists", assists), ("shots_on", shots_on), ("key_passes", key_passes),
                     ("passes", passes), ("tackles", tackles), ("interceptions", interceptions),
                     ("blocks", blocks), ("duels", duels), ("duels_won", duels_won),
                     ("dribbles_won", dribbles_won), ("fouls_committed", fouls),
                     ("yellow_cards", (yellow or 0) + (yellow_red or 0)), ("red_cards", red), ("saves", saves),
                     ("goals_conceded", conceded), ("dribbled_past", dribbled_past),
                     ("penalties_committed", pens_committed)):
            sums[k] += v or 0
            if v is not None:
                e["known"].add(k)
        sums["pxg"] += GOALS_PER_SHOT_ON * (shots_on or 0)   # no side's xG in season totals (MC-0084)
        e["apps"] += n_apps or 0
        if pass_acc is None:
            e["acc"] = False
        else:
            sums["passes_accurate"] += pass_acc * (n_apps or 0)
        if (team, season) in team_level:
            e["club"][0] += team_level[(team, season)][0] * mins
            e["club"][1] += mins
        e["teams"][team] += mins
        e["broad"][{"A": "F"}.get(broad, broad)] += mins
        e["games"] = max(e["games"], team_games.get((team, season), 0))
    other_team = {}                      # (player, season) -> club, for the site's hover
    for key, e in other.items():
        if not e["club"][1]:
            continue
        player = key[0]
        pos = (main_pos[player].most_common(1)[0][0] if player in main_pos
               else FALLBACK.get((+e["broad"]).most_common(1)[0][0]) if +e["broad"] else None)
        m = metrics(e["sums"])
        if not m or pos not in norms:
            continue
        if not e["acc"]:
            m["pass_acc"] = None
        for k, need in METRIC_INPUTS.items():   # stats the API doesn't have are unknown, not 0
            if not e["known"] >= need:
                m[k] = None
        sc = sum(w * (m[k] - norms[pos][k][0]) / norms[pos][k][1] for k, w in WEIGHTS[pos].items() if m[k] is not None)
        mins = e["sums"]["minutes"]
        sh = min(mins / (90 * e["games"]), 1.0) if e["games"] and (pos != "GK" or keeper_share_markdown) else None
        ev = final_rank(pct(sc, pos), e["club"][0] / e["club"][1], pos, sh)
        if key in evidence:
            ev0, mins0, pos0 = evidence[key]
            evidence[key] = ((ev0 * mins0 + ev * mins) / (mins0 + mins), mins0 + mins, pos0)
        else:
            evidence[key] = (ev, mins, pos)
            other_team[key] = e["teams"].most_common(1)[0][0]

    # 2. Age curve (rank points), per role group, from how evidence changes from one season to
    #    the next (ANCHOR_MINUTES+ in the first, CURVE_NEXT_MINUTES+ in the next, so players
    #    losing their place still count). Seasons picked for their minutes tend to be good ones,
    #    so the next is worse on average at every age (regression to the mean): measured as the
    #    constant in the decline fit and taken off everything. The shape:
    #    - growth to CURVE_GROWTH_TO: average change at each age (outfield pooled, keepers apart)
    #    - a flat prime until DECLINE_FROM (31 outfield, 33 keepers)
    #    - then decline that speeds up every year: change = beta x (age - DECLINE_FROM), beta
    #      fitted per group (strikers fastest); outfield groups lean on the pooled outfield
    #      beta, weighted as CURVE_PRIOR_PAIRS pairs past DECLINE_FROM
    def age(player, season):             # age at the start of the season (1 July)
        b = born.get(player)
        return None if b is None else season - b.year - ((b.month, b.day) > (7, 1))
    young = {"GK": defaultdict(list), "OUT": defaultdict(list)}
    old = defaultdict(list)              # group -> [(age, change)]
    for (player, season), (ev, mins, pos) in evidence.items():
        nxt = evidence.get((player, season + 1))
        a = age(player, season)
        if a is None or mins < ANCHOR_MINUTES or not nxt or nxt[1] < CURVE_NEXT_MINUTES:
            continue
        if a <= CURVE_GROWTH_TO:
            young["GK" if pos == "GK" else "OUT"][max(a, 17)].append(nxt[0] - ev)
        elif a <= CURVE_FIT_TO:
            old[pos].append((a, nxt[0] - ev))
            if pos != "GK":
                old["OUT"].append((a, nxt[0] - ev))

    def hinge(pairs, start, const=None):  # change = const + beta x max(0, age - start)
        xs = [max(0, a - start) for a, _ in pairs]
        ys = [d for _, d in pairs]
        if const is None:
            mx, my = sum(xs) / len(xs), sum(ys) / len(ys)
            beta = sum((x - mx) * (y - my) for x, y in zip(xs, ys)) / (sum((x - mx) ** 2 for x in xs) or 1)
            return my - beta * mx, beta
        return const, sum(x * (y - const) for x, y in zip(xs, ys)) / (sum(x * x for x in xs) or 1)
    bias, beta = {}, {}
    for kind in ("OUT", "GK"):
        bias[kind], beta[kind] = hinge(old[kind], DECLINE_FROM[kind])
    for g, pairs in old.items():
        if g in ("OUT", "GK"):
            continue
        n = sum(1 for a, _ in pairs if a > DECLINE_FROM["OUT"])
        _, b = hinge(pairs, DECLINE_FROM["OUT"], bias["OUT"])
        beta[g] = (b * n + beta["OUT"] * CURVE_PRIOR_PAIRS) / (n + CURVE_PRIOR_PAIRS)
    growth = {}
    for kind, by_age in young.items():
        # smoothed over neighbouring ages (one age's average is noisy), less the bias, never below 0
        ages = {a for a in by_age if len(by_age[a]) >= CURVE_MIN_PAIRS}
        growth[kind] = {a: max(0.0, sum(x for b in (a - 1, a, a + 1) if b in ages for x in by_age[b])
                               / sum(len(by_age[b]) for b in (a - 1, a, a + 1) if b in ages) - bias[kind])
                        for a in ages}
    log.info("Age curve: growth to %d %s; regression to the mean %s; decline after %s: "
             "beta x years past it %s", CURVE_GROWTH_TO,
             {k: {a: round(v, 1) for a, v in sorted(c.items())} for k, c in growth.items()},
             {k: round(v, 2) for k, v in bias.items()}, DECLINE_FROM,
             {g: round(v, 3) for g, v in beta.items()})

    def step(a, g):                      # typical change from age a to a + 1
        kind = "GK" if g == "GK" else "OUT"
        c = growth[kind] or growth["OUT"]
        if a > CURVE_GROWTH_TO:          # flat prime, then decline
            return beta.get(g, beta["OUT"]) * max(0, min(a, 40) - DECLINE_FROM[kind])
        if a < 18:                       # too few regulars this young to measure: teenagers
            return max(c[min(c)], YOUNG_STEP_17 + YOUNG_STEP_EXTRA * (17 - a))   # develop fast
        if not c:
            return 0.0
        return c.get(min(max(a, min(c)), max(c)), 0.0)

    # curve position by age, 0 at the peak, so a player's level is his rank at peak age
    table = {}
    for g in beta:
        cum, t = 0.0, {}
        for a in range(14, 46):
            t[a] = cum
            cum += step(a, g)
        top = max(t.values())
        table[g] = {a: v - top for a, v in t.items()}

    assumed_end = {}                     # MC-0071: player without a birth date -> his latest season rated

    def curve(player, season, g):
        a = age(player, season)
        if a is None and player in assumed_end:
            a = ASSUMED_AGE - (assumed_end[player] - season)
        return 0.0 if a is None else table.get(g, table["OUT"])[min(max(a, 14), 45)]

    # 3. Seasons to rate: every season with minutes, and every season from FILL_FROM_SEASON to
    #    now (estimated) for anyone with at least one. A gap season at a club we have fixtures
    #    for but no player data (a lower league) takes the club's level as a little evidence
    career = defaultdict(list)
    for p, y, t in careers:
        career[(p, y)].append(t)
    covered = set(covered)
    by_player = defaultdict(dict)        # player -> {season: (evidence, weight, pos, gap club)}
    shown_minutes = {}                   # MC-0071: real minutes where the weight was raised
    unproven = {}                        # MC-0071: player -> {season: u} for his unproven seasons
    absent = {}                          # MC-0076: player -> {season: (minutes, share of club minutes)}
    for (player, season), (ev, mins, pos) in evidence.items():
        if squad_absence and mins < GAP_CLUB_MINUTES and (player, season) in raw and pos != "GK":
            absent.setdefault(player, {})[season] = (mins, share.get((player, season), 0.0))
        if unproven_start and mins < GAP_CLUB_MINUTES and (player, season) in raw:
            u = final_rank(UNPROVEN_PCT, raw[(player, season)][3], pos)
            unproven.setdefault(player, {})[season] = u
            shown_minutes[(player, season)] = mins
            ev, mins = (ev * mins + u * (GAP_CLUB_MINUTES - mins)) / GAP_CLUB_MINUTES, GAP_CLUB_MINUTES
        by_player[player][season] = (ev, mins, pos, None)
    last_season = max(y for _, y in evidence)
    for player, broad, *club in unrated:
        if player not in by_player and player not in (retired or {}):
            pos = FALLBACK.get(broad, "CM")
            team = club[0] if club and club[0] and (club[0], last_season) in team_level else 0
            by_player[player] = {last_season: (None, 0, pos, team)}
            if squad_absence and team and pos != "GK":   # MC-0079: in a squad we track, no minutes
                absent.setdefault(player, {})[last_season] = (0, 0.0)
    for player, have in by_player.items():
        real = sorted(have)
        end = (retired or {}).get(player, last_season)   # retired: nothing after his last season
        for season in range(min(FILL_FROM_SEASON, real[0] + 1), end + 1):
            if season in have:
                continue
            pos = have[min(real, key=lambda y: abs(y - season))][2]
            known = [(team_level[(t, season)][1], t) for t in career.get((player, season), [])
                     if (t, season) in team_level]
            team = max(known)[1] if known else 0
            if team and (team, season) not in covered:
                have[season] = (final_rank(50, team_level[(team, season)][0], pos), GAP_CLUB_MINUTES, pos, team)
            elif unproven_start and team:  # MC-0071: a club we track where he didn't play
                u = final_rank(UNPROVEN_PCT, team_level[(team, season)][0], pos)
                unproven.setdefault(player, {})[season] = u
                have[season] = (u, GAP_CLUB_MINUTES, pos, team)
            else:                        # no club data, or a club we track where he didn't play
                have[season] = (None, 0, pos, team)
                if squad_absence and team and pos != "GK":   # MC-0076: in a squad we track, no minutes
                    absent.setdefault(player, {})[season] = (0, 0.0)
        if (unproven_start or squad_absence) and player not in born:
            assumed_end[player] = end

    # 4. His level off the curve: minutes-weighted average of (evidence - curve) over all his
    #    seasons (weighted LEVEL_DECAY ^ years apart), plus PRIOR_MINUTES of a below-average
    #    level, so a player with little data sits low
    # 5. Season rank = level + curve, plus the season's own difference from that, kept in
    #    proportion minutes / (minutes + DEVIATION_MINUTES): thin seasons stay on the curve
    rows = []
    own = {}                             # player -> his role group
    for player, have in by_player.items():
        mins_in = Counter()              # his role group: the one he's played most minutes in
        for _, w, pos, team in have.values():
            if team is None:
                mins_in[pos] += w
        g = mins_in.most_common(1)[0][0] if mins_in else next(iter(have.values()))[2]   # unrated: broad position
        own[player] = g
        kind = "GK" if g == "GK" else "OUT"
        off = {y: (ev - curve(player, y, g), w) for y, (ev, w, _, _) in have.items() if w > 0}
        prior = PRIOR_LEVEL[kind]
        if player in unproven:             # MC-0071: start from his latest unproven season's club level
            y0 = max(unproven[player])
            prior = unproven[player][y0] - curve(player, y0, g)
        if player in absent and kind == "OUT":   # MC-0076: each absent season, his own level marked down
            def level_at(season):
                t, ws = prior * PRIOR_MINUTES, PRIOR_MINUTES
                for y, (o, wy) in off.items():
                    k = wy * LEVEL_DECAY ** abs(y - season)
                    t += o * k
                    ws += k
                return t / ws
            extra = {}
            for y, (m, s) in absent[player].items():
                c = curve(player, y, g)
                e = (level_at(y) + c) * min(1.0, 1 - SQUAD_MARKDOWN + SQUAD_MARKDOWN * s / OUT_FULL_SHARE)
                extra[y] = (e - c, GAP_CLUB_MINUTES - m)
            for y, (o, w) in extra.items():
                o0, w0 = off.get(y, (0.0, 0))
                off[y] = ((o0 * w0 + o * w) / (w0 + w), w0 + w)
        for season, (ev, w, pos, team) in have.items():
            c = curve(player, season, g)
            wsum = PRIOR_MINUTES
            level = prior * PRIOR_MINUTES
            for y, (o, wy) in off.items():
                k = wy * LEVEL_DECAY ** abs(y - season)
                level += o * k
                wsum += k
            level /= wsum
            r = level + c
            if ev is not None and team is None:
                r += (ev - r) * w / (w + DEVIATION_MINUTES)
            if detail is not None:
                detail[(player, season)] = (ev, w, level, c)
            rows.append((player, season, published_rank(min(max(r, 0), 100), g),
                         0 if team is not None else int(shown_minutes.get((player, season), w)),
                         team or other_team.get((player, season))))
            # Future seasons: his current rank moved along his age curve (the curve's change from
            # this season's age). The curve is measured in rank points, so a decline is taken off
            # as it is; growth is added before the soft ceiling so the best don't all reach 100
            if projections is not None and season == last_season and player not in (retired or {}):
                now = min(max(r, 0), 99.9)
                projections[player] = {
                    y: published_rank(min(max(now + d if d < 0 else soft_ceiling(unsoft_ceiling(now) + d), 0), 100), g)
                    for y in range(last_season + 1, last_season + FUTURE_SEASONS + 1)
                    for d in [curve(player, y, g) - c]}

    # 6. How good he is in each outfield position, played or not, not how good he is: a
    #    level per position, as in step 4, where each season's stats are scored with that
    #    position's weights against its players and a season played in another position counts
    #    by how well it fits (GROUP_FIT: a winger's seasons count 0.4 towards his level as a
    #    centre mid, an attacking mid's 0.05 towards his level as a wing-back). Then less for a
    #    position he rarely starts in: up to FAMILIARITY_PENALTY if he's never started there in
    #    his last POSITION_RANK_SEASONS seasons, none once it's FAMILIAR_SHARE of his
    #    (recency-weighted) starting minutes, times 2 x (1 - how well his usual position fits
    #    it), at most UNRELATED_MAX: a full-back at wing-back pays 0.3 of it, a winger there all
    #    of it, an attacking mid 1.4 times it.
    #    Each position is then pulled towards this season's evidence scored as it, as step 5
    #    pulls his rank: by w / (w + DEVIATION_MINUTES), w being the season's weight in that
    #    position's level. So the rank in his own position needn't equal his current rank:
    #    Foden, a winger who moved into midfield, is rated lower as a centre mid than overall,
    #    on the one season he has played there.
    #    A position he has never started in is ranked the same way and pays the whole penalty
    #    for its fit: Haaland on the wing is his seasons as a striker scored as a winger's, at
    #    the weight a striker's count there, less what a striker pays for never playing there
    if position_ranks is not None:
        started = defaultdict(Counter)       # player -> {group: recency-weighted starting minutes}
        for (player, season), e in seasons.items():
            for role, rm in e["roles"].items():
                g = role_group(role)
                if rm > 0 and g and season > last_season - POSITION_RANK_SEASONS:
                    started[player][g] += rm * LEVEL_DECAY ** (last_season - season)
        now = {p for p, y, _, _, _ in rows if y == last_season}
        mine = defaultdict(dict)             # player -> {season: (evidence, minutes, group)}
        for (player, season), (ev, mins, pos) in evidence.items():
            if player in now and pos != "GK":
                mine[player][season] = (ev, mins, pos)
        for player, have in mine.items():
            starts = sum(started[player].values())
            usual = started[player].most_common(1)[0][0] if starts else own[player]   # no recent starts: his own
            out = {}
            for g in OUTFIELD_GROUPS:
                total, wsum = PRIOR_LEVEL["OUT"] * PRIOR_MINUTES, PRIOR_MINUTES
                this = None                          # this season as a g: (evidence, weight)
                for season, (ev, mins, pos) in have.items():
                    key = (player, season)
                    if pos != g and key in raw:      # his stats that season, had a g produced them
                        sc_g = _stat_score(seasons[key]["sums"], g, norms)
                        if sc_g is not None:
                            ev = final_rank(pct(sc_g, g), raw[key][3], g, share.get(key))
                    fit = 1.0 if pos == g else GROUP_FIT.get(frozenset((pos, g)), OFF_ROLE_FIT)
                    w = mins * LEVEL_DECAY ** (last_season - season) * fit
                    total += (ev - curve(player, season, g)) * w
                    wsum += w
                    if season == last_season:
                        this = (ev, w)
                fam = min(started[player][g] / starts / FAMILIAR_SHARE, 1) if starts else 0.0
                fit = 1.0 if usual == g else GROUP_FIT.get(frozenset((usual, g)), OFF_ROLE_FIT)
                penalty = FAMILIARITY_PENALTY * (1 - fam) * min(2 * (1 - fit), UNRELATED_MAX)
                r = total / wsum + curve(player, last_season, g)
                if this:
                    r += (this[0] - r) * this[1] / (this[1] + DEVIATION_MINUTES)
                out[g] = round(min(max(r - penalty, 0), 100), 1)
            position_ranks[player] = out
    if match_spreads:                     # each season's group: the one he started most minutes in, else his own
        group_of = {(p, y): season_group(seasons[(p, y)]) if (p, y) in seasons else None for p, y, *_ in rows}
        group_of = {(p, y): g or own.get(p) for (p, y), g in group_of.items()}
        if unmatched is not None:         # MC-0090: the latest season's ranks before matching, to order equal ranks
            unmatched.update({p: r for p, y, r, *_ in rows if y == last_season})
        rows = _match_spreads(rows, group_of, last_season, projections, position_ranks, spread_marks)
    return rows


def _spread_maps(rows, group_of, marks=None):
    """{season: {group: (its regulars' sorted ranks, every regular's sorted ranks)}} from season
    rows, regulars being SPREAD_MINUTES or more that season (marks: {season: minutes} instead,
    MC-0092); groups with too few left out."""
    by = defaultdict(lambda: defaultdict(list))
    for p, y, r, m, _ in rows:
        if m >= (marks or {}).get(y, SPREAD_MINUTES) and group_of.get((p, y)):
            by[y][group_of[(p, y)]].append(r)
            by[y]["*"].append(r)
    maps = {}
    for y, groups in by.items():
        pooled = sorted(groups.pop("*"))
        maps[y] = {g: (sorted(v), pooled) for g, v in groups.items() if len(v) >= SPREAD_MIN_PLAYERS}
    return maps


def spread_rank(r, mine, pooled):
    """r's quantile among mine (interpolated between neighbours), as the same quantile of pooled;
    below mine's lowest, the same distance below pooled's; above mine's best, pooled's best
    (MC-0088, the owner's decision: a non-regular whose rank is carried from earlier seasons
    no longer goes past every regular, as Kimmich did on 785 minutes in December 2026)."""
    if r <= mine[0]:
        out = pooled[0] + r - mine[0]
    elif r >= mine[-1]:
        out = pooled[-1]
    else:
        i = bisect.bisect_right(mine, r) - 1
        q = (i + (r - mine[i]) / (mine[i + 1] - mine[i]) if mine[i + 1] > mine[i] else i) / (len(mine) - 1)
        x = q * (len(pooled) - 1)
        j = min(int(x), len(pooled) - 2)
        out = pooled[j] + (pooled[j + 1] - pooled[j]) * (x - j)
    return round(min(max(out, 0.0), 100.0), 1)


def current_spread_marks(conn):
    """MC-0092: {season under way: SPREAD_MINUTES x the share of its fixtures in config.PLAYER_LEAGUES
    played (cancelled and abandoned ones left out)}, or {} once it is complete."""
    row = conn.execute(
        """select season, count(*) filter (where status_short in ('FT', 'AET', 'PEN')),
                  count(*) filter (where status_short not in ('CANC', 'ABD', 'AWD', 'WO'))
           from fixtures where league_id = any(%(l)s)
             and season = (select max(season) from fixtures where league_id = any(%(l)s)
                           and status_short in ('FT', 'AET', 'PEN'))
           group by season""", {"l": config.PLAYER_LEAGUES}).fetchone()
    if not row or not row[2] or row[1] >= row[2]:
        return {}
    return {row[0]: SPREAD_MINUTES * row[1] / row[2]}


def _match_spreads(rows, group_of, last_season, projections=None, position_ranks=None, marks=None):
    """MC-0082: season rows, projections and position ranks mapped so each group (SPREAD_GROUPS:
    GK, D, M, F since MC-0095) has the same spread of ranks as all regulars together that season
    (see spread_rank). Above a group's TOP_GAPS_Q regular (MC-0108) the rank keeps its distance
    above that line instead, scaled so the furthest-clear group's best reaches the best regular's
    rank, GK and D top out at TOP_CAP, and M at its own best before matching (OWN_BEST_CAP)."""
    group_of = {k: SPREAD_GROUPS.get(g, g) for k, g in group_of.items()}
    maps = _spread_maps(rows, group_of, marks)
    tops = {}
    for y, groups in maps.items():
        if not groups:
            continue
        pooled = next(iter(groups.values()))[1]
        lines = {g: (_quantile(mine, TOP_GAPS_Q), mine[-1]) for g, (mine, _) in groups.items()}
        widest = max((best - line for line, best in lines.values()), default=0.0)
        tops[y] = (_quantile(pooled, TOP_GAPS_Q), pooled[-1], widest, lines)

    def remap(r, season, group):
        g = SPREAD_GROUPS.get(group, group)
        m = maps.get(season, {}).get(g)
        if not m:
            return r
        p99, best, widest, lines = tops[season]
        top = min(TOP_CAP.get(g, best), best, lines[g][1] if g in OWN_BEST_CAP else best)
        line = lines[g][0]
        if r <= line or widest <= 0 or p99 >= top:
            return min(spread_rank(r, *m), top)
        return round(min(p99 + (r - line) * (top - p99) / widest, top), 1)
    rows = [(p, y, remap(r, y, group_of.get((p, y))), m, t) for p, y, r, m, t in rows]
    for p, ys in (projections or {}).items():
        projections[p] = {y: remap(r, last_season, group_of.get((p, last_season))) for y, r in ys.items()}
    for p, gs in (position_ranks or {}).items():
        position_ranks[p] = {g: remap(r, last_season, g) for g, r in gs.items()}
    return rows


def _quantile(sorted_v, q):
    """The q quantile of a sorted list, interpolated between neighbours."""
    if len(sorted_v) == 1:
        return sorted_v[0]
    x = q * (len(sorted_v) - 1)
    j = min(int(x), len(sorted_v) - 2)
    return sorted_v[j] + (sorted_v[j + 1] - sorted_v[j]) * (x - j)


RETIRED_AGE = 34           # a player in no club's squad counts as retired from this age (younger ones
                           # are usually free agents or late transfers; they leave the list anyway once
                           # their last match is WINDOW_DAYS old)


def retired_players(conn, apps):
    """{player: last season} for players we know have retired: a current-club check made after
    his last season here (ingest.check_retired) found him in no club's squad, aged RETIRED_AGE+."""
    last = {}
    for row in apps:
        if row[3]:
            last[row[2]] = max(last.get(row[2], row[8]), row[8])
    return {p: last[p] for p, checked, age in conn.execute(
                """select c.player_id, c.season, extract(year from age(p.birth_date))
                   from player_career_checks c left join players p using (player_id)
                   where c.team_id is null""")
            if p in last and checked > last[p] and (age or 0) >= RETIRED_AGE}


# XI line for the per-line averages: the role he started in (positions.role), else his broad
# API position. LM/RM count as midfield here, although they're rated with the wingers.
LINES = ("GK", "DEF", "MID", "FWD")
LINE_OF_ROLE = {"GK": "GK", "CB": "DEF", "LB": "DEF", "RB": "DEF", "LWB": "DEF", "RWB": "DEF",
                "DM": "MID", "CM": "MID", "AM": "MID", "LM": "MID", "RM": "MID",
                "LW": "FWD", "RW": "FWD", "ST": "FWD"}
LINE_OF_BROAD = {"G": "GK", "D": "DEF", "M": "MID", "F": "FWD"}


def line_of(role, broad=None):
    return LINE_OF_ROLE.get(role) or LINE_OF_BROAD.get(broad)


def _mean(xs):
    xs = list(xs)
    return sum(xs) / len(xs) if xs else None


def _by_line(ranked):
    """[(rank, line)] -> mean rank per line, in LINES order (None for a line with nobody)."""
    return [_mean(r for r, l in ranked if l == line) for line in LINES]


# How well a player who starts in one role group fills another (either way round); unlisted
# pairs get OFF_ROLE_FIT, and a keeper only ever fills the keeper's slot
GROUP_FIT = {frozenset(k): v for k, v in (
    (("CB", "FB"), 0.5), (("CB", "DM"), 0.4), (("FB", "W"), 0.5), (("FB", "CM"), 0.3),
    (("FB", "DM"), 0.2), (("DM", "CM"), 0.8), (("DM", "AM"), 0.4), (("CM", "AM"), 0.7),
    (("CM", "W"), 0.4), (("AM", "W"), 0.7), (("AM", "ST"), 0.6), (("W", "ST"), 0.6),
    # wing-backs fit other positions as full-backs do, and full-back itself as the same group did
    (("FB", "WB"), 0.85), (("CB", "WB"), 0.5), (("WB", "W"), 0.5), (("WB", "CM"), 0.3), (("WB", "DM"), 0.2))}
SAME_GROUP_FIT = 0.85      # e.g. a right-back at right wing-back, a DM in the other DM slot
OFF_ROLE_FIT = 0.05
WRONG_SIDE = 0.7           # a left-sided player on the right, or the other way round
# MC-0067 (owner's decision 2026-12-17, released without an experiment): where a predicted XI
# places its players only (role_fit), not the ranks, a defensive midfielder covers full-back
# (and wing-back) better than centre-back. Consecutive starts: DM then CB 675, DM then LB/RB 1,126.
# With GROUP_FIT's 0.4 and 0.2, Liverpool's XI put Szoboszlai at CB and Araujo at RB
SLOT_GROUP_FIT = {**GROUP_FIT, frozenset(("CB", "DM")): 0.3, frozenset(("FB", "DM")): 0.4,
                  frozenset(("WB", "DM")): 0.4}


def _side(role):
    return role[0] if role and role[0] in "LR" else None


def role_fit(played, slot):
    """0-1: how well a player who started as `played` fills a `slot` role."""
    if played == slot:
        return 1.0
    a, b = role_group(played) or played, role_group(slot)      # played may be a bare group ('W')
    if "GK" in (a, b):
        return 0.0
    fit = SAME_GROUP_FIT if a == b else SLOT_GROUP_FIT.get(frozenset((a, b)), OFF_ROLE_FIT)
    sa, sb = _side(played), _side(slot)
    return fit * WRONG_SIDE if sa and sb and sa != sb else fit


def formation_slots(formation):
    """Slot roles for a formation, back to front and left to right ('3-4-2-1' -> GK CB CB CB
    LWB CM CM RWB AM AM ST), or None if it isn't a usable 10-outfielder shape."""
    try:
        lines = [int(x) for x in formation.split("-")]
    except (AttributeError, ValueError):
        return None
    if sum(lines) != 10:
        return None
    slots = ["GK"] + [slot_role(formation, f"{row}:{col}") for row, n in enumerate(lines, 2)
                      for col in range(1, n + 1)]
    return slots if all(slots) else None


def likely_formation(recent):
    """The team's most used formation in `recent` (oldest first), the latest of any tie."""
    counts = Counter(f for f in recent if formation_slots(f))
    if not counts:
        return None
    top = max(counts.values())
    return next(f for f in reversed(recent) if counts.get(f) == top)


def start_features(history, player, kickoff):
    """START_FEATURES for a player before a team's match: history is the team's previous matches
    with data, oldest first, as [(kickoff, {player: (minutes, started)}, players on its injury
    list)], at most START_HISTORY of them and at least one."""
    def starts(n):
        g = history[-n:]
        return sum(1 for _, xi, _ in g if xi.get(player, (0, False))[1]) / len(g)
    last5 = history[-5:]
    last = history[-1][1].get(player)
    last_start = next((k for k, xi, _ in reversed(history) if xi.get(player, (0, False))[1]), None)
    return (starts(1), starts(2), starts(5), starts(10), starts(20),
            sum(xi.get(player, (0, False))[0] or 0 for _, xi, _ in last5) / (90 * len(last5)),
            sum(1 for _, xi, _ in last5 if player in xi and not xi[player][1] and xi[player][0]) / len(last5),
            1.0 if last and last[1] and (last[0] or 0) < 60 else 0.0,
            1.0 if any(player in out for _, _, out in history[-3:]) else 0.0,
            min((kickoff - last_start).days, 60) / 60 if last_start else 1.0)


def start_probability(features):
    """A candidate's chance of starting, from start_features."""
    z = START_INTERCEPT + sum(w * x for w, x in zip(START_WEIGHTS, features))
    return 1 / (1 + math.exp(-z))


# MC-0148 (experiments/lineup_short_rest, MC-0147, passed: +0.15 correct starters a match from
# 2024-07, +0.20 on short rest): his chance from what start_features sees and how long his club has
# rested, how much it rotates, who else plays his position and who started its cup matches, in 300
# small trees fitted on 2021/22 and 2022/23. cover_chances then shares out the missing players' places
REST_MODEL = True
REST_FROM = date(2023, 7, 1)     # matches before it are what the trees were fitted on: they keep the chances without them
REST_FILE = __import__("pathlib").Path(__file__).with_name("rest_model.json")
REST_SHA = "720be6da8c4adeff4d49cb75892d0eb7cfe77470676f6b26b54d0f545bd0059a"   # its bytes, so a refit is a new model version
CUP_DAYS = 30              # cup and European elevens looked back at
CUP_START_MINUTES = 75     # what a cup start counts as in his recent load (no cup minutes are stored)
HABIT_CHANGES, HABIT_WEIGHT = 3.0, 2.0    # a club's changes on short rest, before any are seen
ROLE_CODE = {"GK": 0, "CB": 1, "FB": 2, "WB": 2, "DM": 3, "CM": 3, "AM": 4, "W": 4, "ST": 5}
REST_PLAYER = ("chance", "started1", "started2", "started3", "started4", "started5", "minutes1", "minutes2",
          "minutes3", "starts5", "starts10", "starts20", "minutes5", "subs5", "squad1", "squad3", "out1", "out5",
          "fit_starts5", "fit_starts10", "known", "run", "days_since_start", "load7", "load14", "age", "role")
REST_RIVAL = ("rank", "places", "role_rank", "role_rivals", "best_rival", "role_total")
REST_TEAM = ("rest", "next", "gap2", "span5", "changes1", "changes", "short_changes")
REST_CUP = ("cup_before", "cup_next", "cup_known", "cup_started", "cup_share", "cup_regulars", "any_started1", "any_started2",
       "any_run")
REST_FEATURES = REST_PLAYER + REST_RIVAL + REST_TEAM + REST_CUP


def _days(a, b):
    return (a - b).total_seconds() / 86400


def rest_features(history, squads, cups, calendar, kickoff, chance, role, born, places):
    """{player: REST_FEATURES} for everyone in chance, before a team's match.

    history   the team's last START_HISTORY league matches, as start_features takes them
    squads    who was in the squad (played or on the bench) for each match of history
    cups      its cup and European matches, oldest first: [(kickoff, the eleven, or None if not held)]
    calendar  (its match before in any competition, whether a cup, its next, whether a cup); None if none
    chance    {player: start_probability over clear_history}, for everyone who may be picked if fit
    role      {player: role group}
    born      {player: birth date}
    places    {role code: slots in the usual formation}

    Nobody's availability for this match is read, so a missing man's place is shared out afterwards."""
    before, before_cup, after, after_cup = calendar
    elevens = [frozenset(p for p, v in xi.items() if v[1]) for _, xi, _ in history]
    n = len(history)
    changes = [len(b - a) for a, b in zip(elevens, elevens[1:])]
    short = [c for c, (a, *_), (b, *_) in zip(changes, history, history[1:]) if _days(b, a) < 4.5]
    rest = min(_days(kickoff, before), 15.0) if before else 15.0
    team = (rest, min(_days(after, kickoff), 15.0) if after else 15.0,
            min(_days(history[-1][0], history[-2][0]), 15.0) if n > 1 else 15.0,
            min(_days(kickoff, history[-5:][0][0]), 90.0), changes[-1] if changes else HABIT_CHANGES,
            sum(changes) / len(changes) if changes else HABIT_CHANGES,
            (sum(short) + HABIT_CHANGES * HABIT_WEIGHT) / (len(short) + HABIT_WEIGHT))
    recent = [(k, xi) for k, xi in cups if xi and _days(kickoff, k) <= CUP_DAYS]
    lately = sorted([(k, xi) for k, xi in recent] + [(h[0], xi) for h, xi in zip(history, elevens)], key=lambda x: x[0])
    last_cup = recent[-1][1] if recent and recent[-1][0] > history[-1][0] else None
    cup_team = (float(bool(before_cup)), float(bool(after_cup)), float(last_cup is not None))
    regulars = len(elevens[-1] & last_cup) if last_cup else -1.0
    order = sorted(chance, key=lambda p: (-chance[p], p))
    code = {p: ROLE_CODE.get(role.get(p), 3) for p in chance}
    ranks, seen, by_role = {}, 0, defaultdict(list)
    for p in order:
        if code[p]:
            seen += 1
        ranks[p] = seen if code[p] else 0
        by_role[code[p]].append(p)
    totals = {c: sum(chance[p] for p in ps) for c, ps in by_role.items()}
    out = {}
    for p in order:
        line = [xi.get(p, (0, False)) for _, xi, _ in history]
        starts = [1.0 if v[1] else 0.0 for v in line]
        mins = [v[0] or 0 for v in line]
        gone = [p in o for _, _, o in history]

        def back(xs, i):
            return xs[-i] if n >= i else 0.0
        fit5 = [s for s, g in zip(starts[-5:], gone[-5:]) if not g or s]
        fit10 = [s for s, g in zip(starts[-10:], gone[-10:]) if not g or s]
        first = next(i for i, (_, xi, _) in enumerate(history) if p in xi)
        run = 0
        for s in reversed(starts):
            if not s:
                break
            run += 1
        last_start = next((h[0] for h, s in zip(reversed(history), reversed(starts)) if s), None)
        ago = [(_days(kickoff, h[0]), m) for h, m in zip(history[-6:], mins[-6:])]
        ago += [(_days(kickoff, k), CUP_START_MINUTES) for k, xi in recent if p in xi]
        birth = born.get(p)
        c, mine = code[p], chance[p]
        others = [q for q in by_role[c] if q != p]
        anywhere = [p in xi for _, xi in lately]
        any_run = 0
        for s in reversed(anywhere):
            if not s:
                break
            any_run += 1
        out[p] = (
            mine, starts[-1], back(starts, 2), back(starts, 3), back(starts, 4), back(starts, 5),
            mins[-1] / 90, back(mins, 2) / 90, back(mins, 3) / 90,
            sum(starts[-5:]) / len(starts[-5:]), sum(starts[-10:]) / len(starts[-10:]), sum(starts) / n,
            sum(mins[-5:]) / (90 * len(mins[-5:])),
            sum(1 for s, m in zip(starts[-5:], mins[-5:]) if m and not s) / len(starts[-5:]),
            float(p in squads[-1]), sum(p in q for q in squads[-3:]) / len(squads[-3:]),
            float(gone[-1]), sum(gone[-5:]) / len(gone[-5:]),
            (sum(fit5) + 0.5) / (len(fit5) + 1), (sum(fit10) + 0.5) / (len(fit10) + 1), (n - first) / n,
            float(min(run, 10)), min(_days(kickoff, last_start), 60.0) if last_start else 60.0,
            sum(m for d, m in ago if d <= 7.5) / 90, sum(m for d, m in ago if d <= 14.5) / 90,
            min(max((kickoff.date() - birth).days / 365.25, 15.0), 42.0) if birth else 26.0, float(c),
            float(ranks[p]), float(places.get(c, 1)), float(by_role[c].index(p) + 1),
            float(sum(chance[q] >= 0.3 for q in others)), max((chance[q] for q in others), default=0.0), totals[c] - mine,
            *team, *cup_team,
            0.5 if last_cup is None else float(p in last_cup),
            sum(p in xi for _, xi in recent[-3:]) / len(recent[-3:]) if recent else 0.5, float(regulars),
            float(anywhere[-1]), float(anywhere[-2]) if len(anywhere) > 1 else 0.0, float(min(any_run, 10)))
    return out


def _compiled(model):
    """[functions of a REST_FEATURES row] that add up to the log-odds of starting: the trees as plain
    comparisons, twice as fast as walking them. Each tree is its features and cuts in level order,
    then its leaves; a value at or under the cut goes left."""
    def tree(features, cuts, leaves, i=0):
        if i >= len(features):
            return repr(float(leaves[i - len(features)]))
        left, right = tree(features, cuts, leaves, 2 * i + 1), tree(features, cuts, leaves, 2 * i + 2)
        return left if left == right else f"({right} if x[{int(features[i])}] > {float(cuts[i])!r} else {left})"
    parts = [repr(float(model["base"]))] + [tree(*t) for t in model["trees"]]
    return [eval("lambda x: " + " + ".join(parts[i:i + 100])) for i in range(0, len(parts), 100)]


@lru_cache(maxsize=1)
def load_rest_model():
    """The trees rest_chances reads (experiments/lineup_short_rest/release.py), compiled: the file's
    hash is checked first, so only the released numbers are."""
    raw = REST_FILE.read_bytes()
    if hashlib.sha256(raw).hexdigest() != REST_SHA:
        raise RuntimeError("rest_model.json is not the file this model was released with")
    return _compiled(json.loads(raw))


def rest_chances(history, squads, cups, calendar, kickoff, chance, role, born, places):
    """{player: chance of starting} for everyone in chance: rest_features' arguments."""
    model = load_rest_model()
    rows = rest_features(history, squads, cups, calendar, kickoff, chance, role, born, places)
    return {p: 1 / (1 + math.exp(-max(-30.0, min(30.0, sum(part(x) for part in model))))) for p, x in rows.items()}


def _match_calendar(matches, cup_ids, elevens):
    """({team: [(kickoff, whether a cup)]}, {team: [(kickoff, its eleven or None)] of its cups}),
    oldest first, from (fixture, kickoff, home, away, ...) rows, for rest_features."""
    calendar, cups = defaultdict(list), defaultdict(list)
    for fid, kickoff, home, away, *_ in matches:
        for team in (home, away):
            calendar[team].append((kickoff, fid in cup_ids))
            if fid in cup_ids:
                cups[team].append((kickoff, elevens.get((fid, team))))
    for team in calendar:
        calendar[team].sort()
        cups[team].sort(key=lambda x: x[0])
    return calendar, cups


def _around(calendar, cups, team, kickoff):
    """(rest_features' cups, its calendar) for a team's match at kickoff."""
    cal, ks = calendar.get(team, []), cups.get(team, [])
    i, j = bisect.bisect_left(cal, (kickoff, False)), bisect.bisect_right(cal, (kickoff, True))
    c = bisect.bisect_left(ks, kickoff, key=lambda x: x[0])
    before = cal[i - 1] if i else (None, False)
    after = cal[j] if j < len(cal) else (None, False)
    return ks[max(0, c - 8):c], (*before, *after)


# MC-0142 (experiments/lineup_cover, MC-0132, passed: log loss of starting -0.0033, +0.010 correct
# starters a match): a missing outfielder's chance is shared among the available who fit his roles,
# and a club's chances add up to the usual number of starters. Fitted on 2021/22 and 2022/23
COVER = True
COVER_FIT = (-0.11396244656178098, 1.0303954461660885, 3.4535237530780654)   # 1, log-odds, inherited (fitted again for REST_MODEL, MC-0147)
COVER_TOTAL = {"OUT": 9.850902092855424, "GK": 0.9681982198700986}
COVER_MIN_CHANCE = 0.02    # a missing player's place is shared out from this chance
_fits = lru_cache(maxsize=None)(role_fit)


def clear_history(history, player, banned):
    """history without the matches he missed through a ban: they say nothing of his place in the
    team (Kelleher, Brentford's keeper, read 70% the match after a one-match ban). banned:
    {(kickoff, player)}. All of it if nothing would be left."""
    return [h for h in history if player in h[1] or (h[0], player) not in banned] or history


def _shifted(zs, target):
    """The chances from log-odds zs after one equal shift that makes them add up to target."""
    target, d = min(target, 0.97 * len(zs)), 0.0
    for _ in range(30):
        ps = [1 / (1 + math.exp(-max(-30.0, min(30.0, z + d)))) for z in zs]
        step = (target - sum(ps)) / max(sum(p * (1 - p) for p in ps), 1e-9)
        step = max(-2.0, min(2.0, step))
        d += step
        if abs(step) < 1e-6:
            break
    return [1 / (1 + math.exp(-max(-30.0, min(30.0, z + d)))) for z in zs]


def cover_chances(weight, out, raw_score, kickoff, roles_of):
    """weight (each player's own chance of starting) with the missing players' places shared out:
    a Counter of the available players' chances. Players with no score keep their own."""
    def logit(p):
        p = min(max(p, 0.001), 0.999)
        return math.log(p / (1 - p))

    def shares(p, pos):
        roles = +roles_of(p) or Counter({pos: 1})
        total = sum(roles.values())
        return [(r, n / total) for r, n in roles.items()]
    got, sides, gone = Counter({p: m for p, m in weight.items() if p not in out}), {"GK": [], "OUT": []}, []
    for p, m in weight.items():
        s, pos, _ = raw_score(p, kickoff)
        if s is None:
            continue
        if p not in out:
            sides["GK" if pos == "GK" else "OUT"].append((p, m, pos))
        elif pos != "GK" and m >= COVER_MIN_CHANCE:
            gone.append((m, shares(p, pos)))
    outfield = [(p, m, shares(p, pos)) for p, m, pos in sides["OUT"]]
    inherited = [0.0] * len(outfield)
    for chance, theirs in gone:
        parts = [m * (1 - m) * sum(a * b * _fits(r, t) for r, a in mine for t, b in theirs) for _, m, mine in outfield]
        total = sum(parts)
        if total > 0:
            inherited = [v + chance * part / total for v, part in zip(inherited, parts)]
    a, b, c = COVER_FIT
    for side, zs in (("OUT", [a + b * logit(m) + c * v for (_, m, _), v in zip(outfield, inherited)]),
                     ("GK", [logit(m) for _, m, _ in sides["GK"]])):
        if zs:
            for (p, *_), chance in zip(sides[side], _shifted(zs, COVER_TOTAL[side])):
                got[p] = chance
    return got


def _select_lineup(minutes, out, raw_score, kickoff, formation=None, roles_of=None):
    """Predicted XI [(player, position group, raw score, recent minutes, role)] from the players
    with recent minutes, less those ruled out. With the team's usual formation, each slot goes
    to the player with the most (recent minutes x fit to that role, from the roles he has
    started in: roles_of(player) -> Counter), so a 3-4-2-1 gets three centre-backs, a wing-back
    each side, two central mids, two No. 10s and a striker. Without one (or if the slots can't
    be filled), the keeper with the most minutes and the ten outfielders with the most."""
    candidates = [(p, m) for p, m in minutes.most_common() if p not in out]
    scored = []
    for p, m in candidates:
        s, pos, _ = raw_score(p, kickoff)
        if s is not None:
            scored.append((p, pos, s, m))
    slots = formation_slots(formation) if roles_of else None
    if slots:
        pairs = []
        for i, (p, pos, s, m) in enumerate(scored):
            played = +roles_of(p) or Counter({"GK" if pos == "GK" else pos: 1})
            total = sum(played.values())
            for j, slot in enumerate(slots):
                fit = sum(n * role_fit(r, slot) for r, n in played.items()) / total
                if fit > 0:
                    pairs.append((m * fit, fit, -i, j))
        filled, used = {}, set()
        for _, _, neg_i, j in sorted(pairs, reverse=True):
            if j not in filled and -neg_i not in used:
                filled[j] = -neg_i
                used.add(-neg_i)
        if len(filled) == len(slots):
            return candidates, scored, [(*scored[filled[j]], slot) for j, slot in enumerate(slots)]
    keepers = [x for x in scored if x[1] == "GK"][:1]
    outfield = [x for x in scored if x[1] != "GK"][:10]
    return candidates, scored, [(*x, None) for x in keepers + outfield]


def _assign(cost):
    """The cheapest one-to-one assignment of rows to columns of a square matrix (the Hungarian
    method, O(n^3)): the column for each row."""
    n, inf = len(cost), float("inf")
    u, v, p, way = [0.0] * (n + 1), [0.0] * (n + 1), [0] * (n + 1), [0] * (n + 1)
    for i in range(1, n + 1):
        p[0], j0 = i, 0
        minv, used = [inf] * (n + 1), [False] * (n + 1)
        while True:
            used[j0] = True
            i0, delta, j1 = p[j0], inf, 0
            for j in range(1, n + 1):
                if not used[j]:
                    cur = cost[i0 - 1][j - 1] - u[i0] - v[j]
                    if cur < minv[j]:
                        minv[j], way[j] = cur, j0
                    if minv[j] < delta:
                        delta, j1 = minv[j], j
            for j in range(n + 1):
                if used[j]:
                    u[p[j]] += delta
                    v[j] -= delta
                else:
                    minv[j] -= delta
            j0 = j1
            if p[j0] == 0:
                break
        while j0:
            j1 = way[j0]
            p[j0] = p[j1]
            j0 = j1
    col = [0] * n
    for j in range(1, n + 1):
        col[p[j] - 1] = j - 1
    return col


def _place_best(predicted, slots, roles_of, last_role_of):
    """The eleven placed into the slots by the largest total role fit (SLOT_BEST_FIT): his roles in
    the window, with his last start's role counting as much as the rest together; chance x fit
    only breaks ties. None if that would leave anyone in a slot he doesn't fit."""
    fit = []
    for p, pos, s, m, _ in predicted:
        played = +roles_of(p) or Counter({"GK" if pos == "GK" else pos: 1})
        last = last_role_of(p) if last_role_of else None
        if last:
            played = played + Counter({last: sum(played.values())})
        total = sum(played.values())
        fit.append([sum(n * role_fit(r, slot) for r, n in played.items()) / total for slot in slots])
    col = _assign([[-(f + 1e-3 * x[3] * f) for f in row] for x, row in zip(predicted, fit)])
    if any(fit[i][j] <= 0 for i, j in enumerate(col)):
        return None
    return [(*x[:4], slots[j]) for x, j in zip(predicted, col)]


def _pick_lineup(weight, out, raw_score, kickoff, formation, roles_of, start_model, last_role_of=None):
    """_select_lineup as the line-up rule says. The start model without START_FORMATION picks the
    best keeper and the ten best outfielders by chance of starting (experiments/lineup_accuracy),
    then places those same eleven into the usual formation for their roles where they fill it,
    so the pitch shows the team's shape; who is picked doesn't change. With SLOT_BEST_FIT the
    places are then the best total fit (_place_best) where it fills every slot. weight is each
    player's own chance; with COVER the chances picked by, and returned, are cover_chances()."""
    if not start_model or START_FORMATION:
        return _select_lineup(weight, out, raw_score, kickoff, formation, roles_of)
    if COVER:
        weight = cover_chances(weight, out, raw_score, kickoff, roles_of)
    candidates, scored, predicted = _select_lineup(weight, out, raw_score, kickoff, None, roles_of)
    if formation and len(predicted) == 11:
        _, _, placed = _select_lineup(Counter({x[0]: weight[x[0]] for x in predicted}), out, raw_score,
                                      kickoff, formation, roles_of)
        if {x[0] for x in placed} == {x[0] for x in predicted} and all(x[4] for x in placed):
            predicted = placed
            if SLOT_BEST_FIT:
                predicted = _place_best(predicted, [x[4] for x in placed], roles_of, last_role_of) or predicted
            predicted = _swap_misfits(predicted, scored, roles_of, last_role_of)
            predicted = _with_striker(predicted, scored, roles_of, last_role_of)
            predicted = _with_defenders(predicted, scored, roles_of, last_role_of)
    return candidates, scored, predicted


# MC-0066 (owner's decision 2026-12-15, released without an experiment): a placed player who only
# fits his slot off-role (a centre-back at AM after the AMs were ruled out: Cuenca, Fulham) gives
# it to the likeliest unpicked outfielder who fits it at least MISFIT_MIN
MISFIT_MIN = 0.3
# MC-0143 (owner's decision 2026-12-29, though experiments/lineup_swap failed its rule on the arm it
# chose): the least needed outfielder makes way, not whoever stood in the slot (Acheampong, 92% to
# start, was the spare man at striker for Chelsea). This arm, some_fit: +0.26 correct starters and
# +0.03 in the right place in the 12% of elevens it changes
SWAP_FIT_WEIGHT = 0.3


def _fit(p, pos, slot, roles_of):
    played = +roles_of(p) or Counter({"GK" if pos == "GK" else pos: 1})
    return sum(n * role_fit(r, slot) for r, n in played.items()) / sum(played.values())


def _swap_misfits(predicted, scored, roles_of, last_role_of):
    """The placed eleven with someone who fits each slot: while anyone is off-role (fit below
    MISFIT_MIN), the likeliest unpicked candidate who fits such a slot comes in, and the outfielder
    makes way whose removal leaves the fewest off-role, then the most chance and, at
    SWAP_FIT_WEIGHT, role fit, the eleven placed again by best fit. scored: most likely first."""
    def fit(x):
        return _fit(x[0], x[1], x[4], roles_of)

    def wrong(eleven):
        return [x[4] for x in eleven if x[4] != "GK" and fit(x) < MISFIT_MIN]
    slots, best = [x[4] for x in predicted], list(predicted)
    while wrong(best):
        picked, options = {x[0] for x in best}, []
        for slot in dict.fromkeys(wrong(best)):
            new = next((c for c in scored if c[0] not in picked and c[1] != "GK"
                        and _fit(c[0], c[1], slot, roles_of) >= MISFIT_MIN), None)
            if not new:
                continue
            for i, x in enumerate(best):
                if x[4] == "GK":
                    continue
                got = _place_best(best[:i] + [(*new, x[4])] + best[i + 1:], slots, roles_of, last_role_of)
                if got and len(wrong(got)) < len(wrong(best)):
                    options.append((-len(wrong(got)), sum(y[3] + SWAP_FIT_WEIGHT * fit(y) for y in got), -len(options), got))
        if not options:
            break
        best = max(options, key=lambda o: o[:3])[3]
    return best


# MC-0117 (owner's decision 2026-12-24, after experiments/lineup_striker failed its rule: +0.21
# players in the right place, -0.06 correct starters, in the 3% of elevens it changes): only a
# striker is placed at striker while the club has one with this chance of starting or more
STRIKER_MIN_CHANCE = 0.05


def _is_striker(p, pos, roles_of, last_role_of):
    """He has started at ST in his window, or in his last start, or has no known starting role and
    is listed as a forward."""
    roles = +roles_of(p)
    last = last_role_of(p) if last_role_of else None
    return roles["ST"] > 0 or last == "ST" or (not roles and not last and pos == "ST")


def _place_strikers(eleven, slots, roles_of, last_role_of):
    """(placed eleven, total fit), as _place_best but with strikers first in the striker slots;
    None if anyone is left in a slot he doesn't fit."""
    fit, cost = [], []
    for p, pos, s, m, _ in eleven:
        played = +roles_of(p) or Counter({"GK" if pos == "GK" else pos: 1})
        last = last_role_of(p) if last_role_of else None
        if last:
            played = played + Counter({last: sum(played.values())})
        total = sum(played.values())
        row = [sum(n * role_fit(r, slot) for r, n in played.items()) / total for slot in slots]
        striker = _is_striker(p, pos, roles_of, last_role_of)
        fit.append(row)
        cost.append([-(f + 1e-3 * m * f) + (100 if slot == "ST" and not striker else 0)
                     for f, slot in zip(row, slots)])
    col = _assign(cost)
    if any(fit[i][j] <= 0 for i, j in enumerate(col)):
        return None
    return [(*x[:4], slots[j]) for x, j in zip(eleven, col)], sum(fit[i][j] for i, j in enumerate(col))


def _with_striker(predicted, scored, roles_of, last_role_of):
    """The placed eleven with strikers in the striker slots where the club has any (Hume, a
    right-back, was Sunderland's striker with Isidor and Brobbey missing). If the eleven hold too
    few, the likeliest unpicked one comes in for the non-striker outfielder whose removal leaves
    the most chance and role fit. scored: most likely first."""
    def striker(x):
        return _is_striker(x[0], x[1], roles_of, last_role_of)
    if all(striker(x) for x in predicted if x[4] == "ST"):
        return predicted
    slots, out = [x[4] for x in predicted], list(predicted)
    picked = {x[0] for x in out}
    spare = [c for c in scored if c[0] not in picked and c[1] != "GK" and c[3] >= STRIKER_MIN_CHANCE and striker(c)]
    while sum(map(striker, out)) < slots.count("ST") and spare:
        new = (*spare.pop(0), "ST")
        options = []
        for i, x in enumerate(out):
            if x[4] == "GK" or striker(x):
                continue
            eleven = out[:i] + [new] + out[i + 1:]
            got = _place_strikers(eleven, slots, roles_of, last_role_of)
            if got:
                options.append((got[1] + sum(y[3] for y in eleven), -i, got[0]))
        if not options:
            break
        out = max(options)[2]
    got = _place_strikers(out, slots, roles_of, last_role_of)
    return got[0] if got else predicted


# MC-0129 (experiments/lineup_defenders, passed: +0.23 players in the right place and +0.05 correct
# starters in the 4% of elevens it changes): a defensive slot goes only to someone who has started in
# defence (wingers and wide midfielders too at wing-back), while the club has one with this chance
DEFENDER_MIN_CHANCE = 0.05


def _plays(p, pos, slot, roles_of, last_role_of):
    """He plays the slot, from his starting roles in his window and his last start (or his listed
    position, with none recorded). Only the striker and defensive slots ask anything."""
    if slot == "ST":
        return _is_striker(p, pos, roles_of, last_role_of)
    want = role_group(slot)
    if want not in ("CB", "FB", "WB"):
        return True
    roles = set(+roles_of(p))
    last = last_role_of(p) if last_role_of else None
    roles = roles | {last} if last else roles or {pos}
    groups = {role_group(r) or r for r in roles}
    return bool(groups & {"CB", "FB", "WB"}) or (want == "WB" and "W" in groups)


def _place_in_position(eleven, slots, roles_of, last_role_of):
    """(slots held by someone who doesn't play them, total fit, placed eleven), as _place_best but
    with the first counted heavily against a placing; None if anyone is in a slot he doesn't fit."""
    fit, bad, cost = [], [], []
    for p, pos, s, m, _ in eleven:
        played = +roles_of(p) or Counter({"GK" if pos == "GK" else pos: 1})
        last = last_role_of(p) if last_role_of else None
        if last:
            played = played + Counter({last: sum(played.values())})
        total = sum(played.values())
        row = [sum(n * role_fit(r, slot) for r, n in played.items()) / total for slot in slots]
        no = [not _plays(p, pos, slot, roles_of, last_role_of) for slot in slots]
        fit.append(row)
        bad.append(no)
        cost.append([-(f + 1e-3 * m * f) + (100 if b else 0) for f, b in zip(row, no)])
    col = _assign(cost)
    if any(fit[i][j] <= 0 for i, j in enumerate(col)):
        return None
    return (sum(bad[i][j] for i, j in enumerate(col)), sum(fit[i][j] for i, j in enumerate(col)),
            [(*x[:4], slots[j]) for x, j in zip(eleven, col)])


def _with_defenders(predicted, scored, roles_of, last_role_of):
    """The placed eleven with defenders in the defensive slots where the club has any (Merino, a
    midfielder, was Arsenal's right-back with White next in line). The eleven are placed again
    first; while someone is still in a slot he doesn't play, one of the two likeliest unpicked
    players who play it comes in for the outfielder whose removal leaves the fewest such slots,
    then the most chance and role fit. scored: most likely first."""
    def wrong(eleven):
        return [x[4] for x in eleven if not _plays(x[0], x[1], x[4], roles_of, last_role_of)]
    start = len(wrong(predicted))
    if not start:
        return predicted
    slots, best = [x[4] for x in predicted], (start, 0.0, predicted)
    got = _place_in_position(predicted, slots, roles_of, last_role_of)
    if got and got[0] < start:
        best = got
    while best[0]:
        eleven = best[2]
        picked, spare = {x[0] for x in eleven}, {}
        for slot in set(wrong(eleven)):
            able = [c for c in scored if c[0] not in picked and c[1] != "GK" and c[3] >= DEFENDER_MIN_CHANCE
                    and _plays(c[0], c[1], slot, roles_of, last_role_of)]
            spare.update({c[0]: c for c in able[:2]})
        options = []
        for c in sorted(spare.values(), key=lambda c: (-c[3], c[0])):
            for i, x in enumerate(eleven):
                if x[4] == "GK":
                    continue
                new = eleven[:i] + [(*c, x[4])] + eleven[i + 1:]
                got = _place_in_position(new, slots, roles_of, last_role_of)
                if got and got[0] < best[0]:
                    options.append((-got[0], got[1] + sum(y[3] for y in new), -len(options), got))
        if not options:
            break
        best = max(options, key=lambda o: o[:3])[3]
    return best[2]


def _drop_moved(minutes, last_team, opponent):
    """Take out of a club's recent minutes anyone whose latest match was for the opponent: a
    player who has moved between the two clubs is in both sets of recent minutes, and can only
    start for the club he is at now (Muñoz, Crystal Palace to Nottingham Forest, was predicted
    for both sides on 2026-10-11)."""
    for p in [p for p in minutes if last_team.get(p) == opponent]:
        del minutes[p]


# MC-0064 (experiments/lineup_availability): who is out before a match's own injury list.
# Premier League sides leave out whoever FPL gives no chance and scale a doubtful player's
# chance of starting by FPL's; other sides, until the match's list is out, leave out whoever
# was on their previous match's list as Missing Fixture and didn't play in it
FPL_LEAGUE = 39
FPL_OUT = ('i', 's', 'u', 'n')   # FPL statuses: injured, suspended, unavailable, not in squad
FPL_BACK = re.compile(r'(?:Expected back|Suspended until) (\d{1,2}) (Jan|Feb|Mar|Apr|May|Jun|Jul|Aug|Sep|Oct|Nov|Dec)')
MONTHS = ('Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec')


def fpl_chance(state, kickoff, next_event=None, event=None):
    """Chance he is available, from FPL's status (status, chance next round, news) or None; as
    fantasy.fpl_availability, which the experiment used (models/ doesn't import fantasy_games)."""
    if not state:
        return 1.0
    status, chance, news = state
    back = None
    if m := FPL_BACK.search(news or ''):
        day, month, near = int(m.group(1)), MONTHS.index(m.group(2)) + 1, kickoff.date()
        try:
            back = min((date(y, month, day) for y in (near.year - 1, near.year, near.year + 1)),
                       key=lambda d: abs((d - near).days))
        except ValueError:
            back = None
    if back is not None and status != 'a':
        return 0.0 if kickoff.date() < back else 1.0
    if status in FPL_OUT:
        return 0.0
    if status == 'd' and (event is None or event == next_event):
        return (50 if chance is None else chance) / 100
    return 1.0


def known_absences(conn, fixtures, live):
    """{(fixture, team): (players out, {player: scale on his chance of starting})} for upcoming
    fixtures (fixture, kickoff, home, away, upcoming, ...), from FPL's latest capture (Premier
    League) and each other side's previous match's list (its next fixture only, while that
    fixture has no API list). live: availability.load's answer for the same fixtures."""
    upcoming = [f for f in fixtures if f[4]]
    if not upcoming:
        return {}
    pl = {r[0] for r in conn.execute("select fixture_id from fixtures where fixture_id = any(%s) and league_id = %s",
                                     [[f[0] for f in upcoming], FPL_LEAGUE])}
    got = {}
    if pl:
        cap = conn.execute("""select capture_id, season, event_id, fixtures from fpl_captures where captured_at <= now()
                              order by captured_at desc, capture_id desc limit 1""").fetchone()
        if cap:
            capture_id, season, next_event, fx = cap
            states = {}
            for api, status, chance, news in conn.execute(
                    """select m.api_id, s.status, s.chance_next_round, s.news from fpl_player_states s
                       join fpl_id_map_current m on m.kind = 'player' and m.season = %s and m.fpl_id = s.fpl_player_id
                       where s.capture_id = %s and m.api_id is not null and s.status <> 'a'
                       order by s.fpl_player_id""", [season, capture_id]):
                states.setdefault(api, (status, chance, news))
            tm = dict(conn.execute("""select fpl_id, api_id from fpl_id_map_current
                                      where kind = 'team' and season = %s and api_id is not null""", [season]).fetchall())
            events = {(tm[f['fpl_team_h']], tm[f['fpl_team_a']]): f['event_id'] for f in fx or []
                      if f.get('event_id') and f.get('fpl_team_h') in tm and f.get('fpl_team_a') in tm}
            for fid, kickoff, home, away, *_ in upcoming:
                if fid in pl:
                    out, scale = set(), {}
                    for p, state in states.items():
                        a = fpl_chance(state, kickoff, next_event, events.get((home, away)))
                        if a == 0:
                            out.add(p)
                        elif a < 1:
                            scale[p] = a
                    for team in (home, away):
                        got[(fid, team)] = (out, scale)
    first = {}
    for f in sorted(upcoming, key=lambda f: (f[1], f[0])):
        for team in f[2:4]:
            first.setdefault(team, f[0])
    waiting = {team: fid for team, fid in first.items() if fid not in pl and not any(
        e.get('source') == 'api_football' for s in live.get((fid, team), {}).values() for e in s.get('evidence', ()))}
    if waiting:
        for team, player in conn.execute(
                """with prev as (select distinct on (t) t as team, fixture_id from fixtures,
                                 unnest(array[home_team_id, away_team_id]) t
                                 where t = any(%s) and status_short = any(%s) and kickoff < now()
                                 order by t, kickoff desc)
                   select prev.team, i.player_id from prev
                   join injuries i on i.fixture_id = prev.fixture_id and i.team_id = prev.team
                   where i.type = 'Missing Fixture' and not exists (
                       select 1 from fixture_players fp where fp.fixture_id = prev.fixture_id
                       and fp.player_id = i.player_id and fp.minutes > 0)""",
                [list(waiting), list(config.FINISHED_STATUSES)]):
            got.setdefault((waiting[team], team), (set(), {}))[0].add(player)
    return got


@monitored("player_ratings", conn_index=0)
def compute_player_ratings(conn):
    appearances = player_xg(possession_adjusted(_appearances(conn)))
    retired = retired_players(conn, appearances)
    norms = _norms(appearances)
    skill_norms = _skill_norms(appearances)
    skill_offsets = skill_league_offsets(skill_units(appearances, skill_norms))
    team_rank = {(r[0], r[1]): r[8] for r in rank_history(conn)}
    ranks = list(team_rank.values())
    tr_mean = sum(ranks) / len(ranks)

    fixtures = conn.execute(
        """select fixture_id, kickoff, home_team_id, away_team_id, status_short in ('NS', 'TBD'), season
           from fixtures where league_id = any(%s)
             and (status_short in ('FT', 'AET', 'PEN') or (status_short in ('NS', 'TBD') and kickoff > now()))
           order by kickoff, fixture_id""", [config.MATCH_PLAYER_LEAGUES]).fetchall()
    # Cup and European matches of the clubs in those leagues that season, since the cup line-ups
    # begin: each such club gets a predicted XI from its league matches, for the site and the
    # line-up record. Nothing else here reads them: no player stats are stored for them, so they
    # don't move a rank, a team rating or the recent minutes
    league_teams = {(t, y) for _, _, home, away, _, y in fixtures for t in (home, away)}
    cups = [f for f in conn.execute(
        """select fixture_id, kickoff, home_team_id, away_team_id, status_short in ('NS', 'TBD'), season
           from fixtures where not (league_id = any(%s)) and kickoff >= %s
             and (status_short in ('FT', 'AET', 'PEN') or (status_short in ('NS', 'TBD') and kickoff > now()))
           order by kickoff, fixture_id""", [config.MATCH_PLAYER_LEAGUES, config.CUP_LINEUPS_FROM]).fetchall()
            if (f[2], f[5]) in league_teams or (f[3], f[5]) in league_teams]
    cup_ids = {f[0] for f in cups}
    cup_predicted = []         # (fixture, team, player, position group, raw score, role) for upcoming cup matches
    apps = defaultdict(list)
    fixture_league = {r[0]: r[9] for r in appearances}
    for r in appearances:
        apps[r[0]].append({"team": r[1], "player": r[2], "minutes": r[3], "started": r[4],
                           "position": r[5], "role": r[6], "stats": r[11:], "opp_xg": r[-1]})
    injured = defaultdict(set)
    for fid, team, player in cached_rows(conn, "injuries", f"""
            select {WEEK.format('f.kickoff')} as part, i.fixture_id, i.team_id, i.player_id
            from injuries i join fixtures f using (fixture_id)""",
            order_by="fixture_id, team_id, player_id"):
        injured[(fid, team)].add(player)
    banned = set(conn.execute("""select f.kickoff, i.player_id from injuries i join fixtures f using (fixture_id)
                                 where concat(i.reason, i.type) ilike any(%s)""", [["%card%", "%suspen%"]]).fetchall())

    born, calendar, cup_elevens = {}, {}, {}
    if REST_MODEL:
        born = {p: b for p, b in conn.execute(
            "select player_id, birth_date from players where birth_date is not null").fetchall() if b.year > 1970}
        started = defaultdict(set)
        for fid, team, player in cached_rows(conn, "cup_elevens", f"""
                select {WEEK.format('f.kickoff')} as part, l.fixture_id, l.team_id, l.player_id
                from fixture_lineups l join fixtures f using (fixture_id) where not (f.league_id = any(%s))""",
                [config.MATCH_PLAYER_LEAGUES], order_by="fixture_id, team_id, player_id"):
            started[(fid, team)].add(player)
        calendar, cup_elevens = _match_calendar(fixtures + cups, cup_ids,
                                                {k: frozenset(xi) for k, xi in started.items() if len(xi) == 11})
    live_availability = availability.load(conn, [f for f in fixtures + cups if f[4]])
    for key, evidence in live_availability.items():
        injured[key] = {p for p, state in evidence.items() if state['excluded']}
    known = known_absences(conn, fixtures + cups, live_availability)
    selection_inputs = {}
    windows = defaultdict(Window)
    team_recent = defaultdict(lambda: deque(maxlen=PREDICT_MATCHES))     # team -> [{player: minutes}]
    last_team = {}             # player -> the team he last had minutes for
    last_start = {}            # player -> the role of his latest start (SLOT_BEST_FIT), however long ago
    team_shapes = defaultdict(lambda: deque(maxlen=PREDICT_MATCHES))     # team -> [formation]
    team_log = defaultdict(lambda: deque(maxlen=START_HISTORY))      # team -> start_features history
    team_squads = defaultdict(lambda: deque(maxlen=START_HISTORY))   # team -> [everyone with a row that match]
    formations = dict(((f, t), shape) for f, t, shape in conn.execute(
        "select fixture_id, team_id, formation from fixture_formations where formation is not null"))

    def raw_score(player, now):
        w = windows.get(player)
        if w is None:
            return None, None, 0
        w.expire(now)
        pos = w.position()
        m = metrics(w.sums) if w.apps else None
        if not m or pos not in norms:
            return None, pos, 0
        score = 0.0
        for k, weight in WEIGHTS[pos].items():
            if m[k] is not None:
                mean, sd = norms[pos][k]
                score += weight * (m[k] - mean) / sd
        minutes = w.sums["minutes"]
        score = (score * minutes + MINUTES_PRIOR * SHRINK_MINUTES) / (minutes + SHRINK_MINUTES)
        return (score, w.sums["club_mins"] / minutes), pos, minutes     # (stat score, club rank)

    # One replay collects raw scores; ranks are scaled afterwards by the spread among regulars
    sample = defaultdict(list) # position -> raw scores of players with a full window of minutes
    regular = []                # MC-0083: their (score, club) and position, for matching the spreads
    appearance_scores = []     # (fixture, player, (stat score, club rank), position)
    team_rows = []             # (fixture, team, predicted XI [(player, pos, raw, role)], actual XI [(raw, pos, line)], upcoming)
    history = []               # (fixture, team, [(player, role)]): the full predicted XI for each finished match
    played_to = max((f[1] for f in fixtures if not f[4]), default=None)
    today = None               # MC-0150: every window as it stood after the last finished match
    for fid, kickoff, home, away, upcoming, season in sorted(fixtures + cups, key=lambda f: (f[1], f[0])):
        if upcoming and today is None:
            today = {p: w.copy() for p, w in windows.items()}
        for team in (home, away):
            if fid in cup_ids and (team, season) not in league_teams:
                continue     # the cup opponent from a league without player data
            # predicted XI from recent matches, excluding the injury list
            minutes = Counter()
            for g in team_recent[team]:
                minutes.update(g)
            _drop_moved(minutes, last_team, away if team == home else home)
            out = injured.get((fid, team), set())
            more, scale = known.get((fid, team), (set(), {}))
            out = out | more
            shape = likely_formation(list(team_shapes[team]))
            weight = minutes
            if LINEUP_RULE == "start-model":
                # each player who played for the team in its last START_HISTORY matches, and
                # hasn't played for another club since, weighted by his chance of starting
                hist = list(team_log[team])
                weight = Counter({p: start_probability(start_features(hist, p, kickoff)) * scale.get(p, 1)
                                  for p in {p for _, xi, _ in hist for p in xi} if last_team.get(p) == team})
            clear = weight             # the chance picked from: no ban counted (MC-0142), then REST_MODEL's (MC-0148)
            if COVER and weight is not minutes and weight:
                own = {p: start_probability(start_features(clear_history(hist, p, banned), p, kickoff)) for p in weight}
                if REST_MODEL and kickoff.date() >= REST_FROM:
                    for p in own:
                        windows[p].expire(kickoff)
                    roles = {p: pos for p in own if (pos := windows[p].position())}
                    if roles:
                        own.update(rest_chances(
                            hist, list(team_squads[team]), *_around(calendar, cup_elevens, team, kickoff), kickoff,
                            {p: own[p] for p in roles}, roles, born,
                            Counter(ROLE_CODE[role_group(s)] for s in formation_slots(shape) or ())))
                clear = Counter({p: chance * scale.get(p, 1) for p, chance in own.items()})
            candidates, scored, predicted = _pick_lineup(clear, out, raw_score, kickoff, shape,
                                                         lambda p: windows[p].roles, weight is not minutes,
                                                         last_start.get)
            if upcoming:
                start = weight is not minutes
                chosen = {x[0] for x in predicted}
                room = dict(LISTED)
                listed = []
                for x in scored:          # most likely first
                    kind = "GK" if x[1] == "GK" else "OUT"
                    if not start or x[0] in chosen or room[kind] > 0:
                        listed.append(x)
                        room[kind] -= 1
                selection_inputs[(fid,team)] = {
                    'rule': LINEUP_RULE,
                    'formation': shape,
                    **({} if start else {'recent_minutes': list(minutes.items())}),
                    'excluded_players': sorted(out),
                    'scored_candidates': [{'player':p,'position':pos,'raw_score':s,
                                           'minutes':minutes.get(p, 0),
                                           # his own chance, as before MC-0142 (P22 reads it); clear: with
                                           # no ban counted; chance: the one picked by and shown
                                           'start_probability':round(weight[p], 3) if start else None,
                                           **({'clear_probability':round(clear[p], 3),'chance':round(m, 3)} if start else {}),
                                           'roles':dict(+windows[p].roles),'label':windows[p].label(),
                                           'last_role':last_start.get(p),
                                           'predicted_starter':p in chosen}
                                          for p,pos,s,m in listed],
                    'low_chance_candidates': len(scored) - len(listed),
                    # what a re-pick (repick_lineups) needs to bring back a player cleared later
                    'excluded_candidates': [{'player':p,'position':pos,'raw_score':s,
                                             'minutes':minutes.get(p, 0),
                                             'start_probability':round(weight[p], 3),
                                             'clear_probability':round(clear[p], 3),
                                             'roles':dict(+windows[p].roles),'label':windows[p].label(),
                                             'last_role':last_start.get(p)}
                                            for p in sorted(out & set(weight)) if start and weight[p] >= 0.05
                                            for s, pos, _ in [raw_score(p, kickoff)] if s is not None],
                    'slots': [{'player':x[0],'role':x[4]} for x in predicted],
                    'unscored_candidates': [p for p,m in candidates if p not in {x[0] for x in scored}],
                }
            if fid in cup_ids:
                if upcoming:
                    cup_predicted.extend((fid, team, p, pos, s, slot or windows[p].label())
                                         for p, pos, s, _, slot in predicted)
                elif len(predicted) == 11:
                    history.append((fid, team, [(p, slot or windows[p].label()) for p, _, _, _, slot in predicted]))
                continue
            actual = []
            for a in apps.get(fid, []):
                if a["team"] != team:
                    continue
                s, pos, mins = raw_score(a["player"], kickoff)
                if s is not None:
                    appearance_scores.append((fid, a["player"], s, pos))
                    if mins >= SHRINK_MINUTES and fixture_league.get(fid) in REFERENCE:
                        sample[pos].append(s[0])
                        regular.append((s, pos))
                    if a["started"]:
                        actual.append((s, pos, line_of(a["role"], a["position"])))
            team_rows.append((fid, team, [(p, pos, s, slot or windows[p].label()) for p, pos, s, _, slot in predicted],
                              actual, upcoming))
            if not upcoming and len(predicted) == 11:
                history.append((fid, team, [(p, slot or windows[p].label()) for p, _, _, _, slot in predicted]))
        if fid in cup_ids:
            continue
        # after the match: update windows and team history
        for a in apps.get(fid, []):
            st = _row_stats(a)
            st["club_mins"] = team_rank.get((fid, a["team"]), tr_mean) * (a["minutes"] or 0)
            st[("lg", fixture_league.get(fid))] = a["minutes"] or 0
            windows[a["player"]].add(kickoff, st, a["role"], a["position"])
            if a["minutes"]:
                last_team[a["player"]] = a["team"]
            if a["started"] and a["role"]:
                last_start[a["player"]] = a["role"]
        for team in (home, away):
            played = {a["player"]: a["minutes"] for a in apps.get(fid, []) if a["team"] == team}
            if played:
                team_recent[team].append(played)
                team_squads[team].append(frozenset(played))
                team_log[team].append((kickoff, {a["player"]: (a["minutes"] or 0, bool(a["started"]))
                                                 for a in apps[fid] if a["team"] == team
                                                 and (a["minutes"] or a["started"])},
                                       frozenset(injured.get((fid, team), ()))))
            if (fid, team) in formations:
                team_shapes[team].append(formations[(fid, team)])

    if today is not None:      # predicting a match months away shortened its players' windows
        windows.clear()
        windows.update(today)

    cdf = {pos: sorted(v) for pos, v in sample.items()}
    pooled = sorted(x for v in sample.values() for x in v)

    def raw_rank(s, pos):
        """(stat score, club rank) -> stat percentile scaled by the club's level."""
        score, club = s
        ref = cdf.get(pos) or pooled
        return published_rank(final_rank(stretched_pct(score, ref), club, pos), pos)

    # MC-0083 (owner's decision): as the season ranks (MC-0082), each position's match-day ranks
    # are mapped onto the spread of every position's together, here over the regulars' appearances
    # in the reference leagues (the sample above), so predicted XIs and match predictions read
    # ranks on which every position has the same share in each band
    spreads = {}
    if MATCH_DAY_SPREADS:
        by = defaultdict(list)
        for s, pos in regular:
            by[pos].append(raw_rank(s, pos))
        every = sorted(r for v in by.values() for r in v)
        spreads = {pos: (sorted(v), every) for pos, v in by.items() if len(v) >= SPREAD_MIN_PLAYERS}

    def matched(r, pos):
        return spread_rank(r, *spreads[pos]) if pos in spreads else r

    def to_rank(s, pos):
        """(stat score, club rank) -> his match-day rank: raw_rank, its spread matched."""
        return matched(raw_rank(s, pos), pos)

    def components_of(s, pos):
        """(stat percentile, window club rank, club-scaled rating, club-neutral rating): the same
        formula with club strength fixed at 1000, spreads matched. Captured for evaluation only;
        never used here."""
        score, club = s
        pct = stretched_pct(score, cdf.get(pos) or pooled)
        return (pct, club, matched(published_rank(final_rank(pct, club, pos), pos), pos),
                matched(published_rank(final_rank(pct, 1000, pos), pos), pos))
    log.info("Player ratings: %d appearances, %d team-fixtures, regulars per position %s, %d retired",
             len(appearance_scores), len(team_rows), {p: len(v) for p, v in cdf.items()}, len(retired))

    # Team ratings (recent = mean of the team's previous actual XI ratings)
    team_out, lineups = [], []
    xi_hist = defaultdict(lambda: deque(maxlen=PREDICT_MATCHES))
    for fid, team, predicted, actual, upcoming in team_rows:
        pred = [(to_rank(s, pos), line_of(label)) for _, pos, s, label in predicted]
        act = [(to_rank(s, pos), line) for s, pos, line in actual]
        recent = _mean(xi_hist[team])
        act_xi = _mean(r for r, _ in act)
        team_out.append((fid, team, _mean(r for r, _ in pred), len(pred), recent, act_xi,
                         *_by_line(act), *_by_line(pred)))
        if act_xi is not None:
            xi_hist[team].append(act_xi)
        if upcoming:
            lineups.extend((fid, team, p, label, to_rank(s, pos)) for p, pos, s, label in predicted)
    lineups.extend((fid, team, p, label, to_rank(s, pos)) for fid, team, p, pos, s, label in cup_predicted)

    # Current rank per player (the players list): his season rank for the current season from
    # the season model, so it follows the same age curve and minutes weighting as his seasons;
    # role and minutes from his latest window (players with nothing in the window are left off)
    position_ranks, projections = {}, {}
    unmatched = {}                         # MC-0090: {player: this season's rank before matching}
    season_rows = _season_ranks(conn, norms, appearances, team_rank, retired, position_ranks, projections,
                                keeper_share_markdown=False, unmatched=unmatched,
                                spread_marks=current_spread_marks(conn) if SPREAD_SCALED else None)
    this_season = max(y for _, y, _, _, _ in season_rows)
    if EARLY_FORM:                         # MC-0139: breakouts moved by what their form so far says
        moves, groups = early_form(
            appearances, {f[0]: f[1] for f in fixtures if not f[4]}, team_rank,
            conn.execute("select player_id, birth_date from players where birth_date is not null").fetchall(),
            {p: r for p, y, r, _, _ in season_rows if y == this_season})
        season_rows = apply_early_form(moves, groups, this_season, season_rows, projections, position_ranks)
        log.info("Player ratings: %d players moved by early form, %d of them up", len(moves), sum(v > 0 for v in moves.values()))
    listed = {}                          # players on the list: {player: (raw score, role group, window minutes)}
    for player in list(windows):
        if player not in retired:
            s, pos, minutes = raw_score(player, played_to)
            if s is not None:
                listed[player] = (s, pos, minutes)
    # Keepers on ability (MC-0074): no backup rule (a reserve's rank is his ability), and a small
    # penalty for being dropped when fit: his share of starts among the league matches he started
    # or sat on the bench for, this season and last (season totals, any league). A keeper out
    # injured isn't on the bench, so those matches count neither way
    benches = defaultdict(lambda: [0, 0])
    for p, y, starts, bench in conn.execute(
            """select player_id, season, coalesce(starts, 0), coalesce(bench, 0) from player_seasons
               where position = 'Goalkeeper' and season >= %s""", [this_season - 1]):
        benches[(p, y)][0] += starts
        benches[(p, y)][1] += bench
    keepers = {p for p in windows if windows[p].label() == "GK"}
    fit = {p: first_choice_share(benches, p, (this_season, this_season - 1)) for p in keepers}
    season_rows = [(p, y, dropped_penalty(r, fit[p]) if y == this_season and p in fit else r, m, t)
                   for p, y, r, m, t in season_rows]
    for p in set(fit) & set(projections):
        projections[p] = {y: dropped_penalty(r, fit[p]) for y, r in projections[p].items()}
    log.info("Player ratings: %d keepers dropped when fit", sum(1 for f in fit.values() if f is not None and f < GK_FULL_SHARE))
    # Not starting now (MC-0075, the owner's decision): once his club has played BACKUP_GAMES league
    # matches this season, a keeper not on an injury list (his club's last RECENT_KEEPER_MATCHES or
    # an upcoming one, manual absences included) loses up to RECENT_POINTS for the share of those
    # matches he didn't play, nothing at GK_FULL_SHARE or more. Boot (sat out Chesterfield's last
    # five) was above Hemming (started them) on ability alone
    season_now = max((f[5] for f in fixtures if not f[4]), default=None)
    club_matches = defaultdict(list)     # team -> [(fixture, {player: minutes})] this season, in order
    for fid, _, home, away, upcoming, y in fixtures:
        if upcoming or y != season_now:
            continue
        mins = defaultdict(dict)
        for a in apps.get(fid, ()):
            mins[a["team"]][a["player"]] = a["minutes"] or 0
        for t in (home, away):
            club_matches[t].append((fid, mins.get(t, {})))
    coming = {f[0] for f in fixtures if f[4]}
    unavailable = {p for (fid, _), out in injured.items() if fid in coming for p in out}
    recent = {}
    if this_season == season_now:
        current_now = {p for p, y, *_ in season_rows if y == this_season}
        for p in keepers & current_now:
            last = club_matches.get(last_team.get(p), [])[-RECENT_KEEPER_MATCHES:]
            if p in retired or len(club_matches.get(last_team.get(p), [])) < BACKUP_GAMES or p in unavailable \
                    or any(p in injured.get((fid, last_team[p]), ()) for fid, _ in last):
                continue
            recent[p] = recent_share([m for _, m in last], p)
    season_rows = [(p, y, dropped_penalty(r, recent[p], RECENT_POINTS) if y == this_season and p in recent else r, m, t)
                   for p, y, r, m, t in season_rows]
    for p in set(recent) & set(projections):
        projections[p] = {y: dropped_penalty(r, recent[p], RECENT_POINTS) for y, r in projections[p].items()}
    log.info("Player ratings: %d keepers not starting lately", sum(1 for f in recent.values() if f < GK_FULL_SHARE))
    # Hand-set caps (MC-0078, the owner's decision): a player in rating_caps.json is rated at most his
    # cap until he plays CAP_RELEASE_MINUTES league minutes after it was set. Cook (Chesterfield, 10
    # league minutes in four seasons) read 56.9 on the model; the owner judges him nearer 42
    held = held_caps(load_rating_caps(), fixtures, apps)
    if held and this_season == season_now:
        season_rows = apply_caps(held, this_season, season_rows, projections, position_ranks)
        log.info("Player ratings: %d hand-set caps holding", len(held))
    now_rank = {p: r for p, y, r, _, _ in season_rows if y == this_season}
    def newest_first():
        for fid, kickoff, _, _, upcoming, _ in sorted(fixtures, key=lambda f: (f[1], f[0]), reverse=True):
            for a in () if upcoming else apps.get(fid, ()):
                if a["player"] in listed:
                    minutes = a["minutes"] or 0
                    yield kickoff, a["player"], {**_row_stats(a), "minutes": minutes, ("lg", fixture_league.get(fid)): minutes,
                                                 "club_mins": team_rank.get((fid, a["team"]), tr_mean) * minutes}
    skills = skill_scores({p: (windows[p].sums, pos) for p, (_, pos, _) in listed.items()}, skill_norms, skill_offsets,
                          memory=memory_sums(newest_first(), listed))
    current, components = [], {}
    for player, (s, pos, minutes) in listed.items():     # retired players are off the list
        current.append((player, now_rank.get(player, to_rank(s, pos)), windows[player].label(), int(minutes)))
        components[player] = components_of(s, pos)

    for evidence in selection_inputs.values():
        for candidate in evidence['scored_candidates'] + evidence['excluded_candidates']:
            candidate['player_rating'] = to_rank(candidate['raw_score'], candidate['position'])
            if evidence['rule'] == "start-model":     # stored to 4 places once the rating is taken
                candidate['raw_score'] = [round(v, 4) for v in candidate['raw_score']]
    # a cup match is captured only for the clubs given a predicted XI
    cup_teams = {f[0]: set() for f in cups if f[4]}
    for fid, team, *_ in cup_predicted:
        cup_teams[fid].add(team)
    lineup_snapshots.capture_predictions(conn, fixtures + cups, lineups, selection_inputs, live_availability,
                                         teams=cup_teams)
    _write(conn, appearance_scores, to_rank, team_out, lineups, current, season_rows, position_ranks, projections,
           components, history, skills, unmatched)


def repick_lineups(conn, fixture_ids, every=False):
    """Re-pick the predicted XI of upcoming fixtures whose injury lists (or manual absences) have
    changed since the last rebuild, from that rebuild's own candidates and chances in its latest
    lineup snapshot: no player history is read. Writes predicted_lineups, the predicted line
    ratings in fixture_team_ratings and a new snapshot, only for a team whose exclusions moved.
    every: re-pick every team, changed or not (the repick command, after a change to the rule).
    Returns the number of teams re-picked."""
    fixtures = conn.execute(
        """select fixture_id, kickoff, home_team_id, away_team_id, true, season from fixtures
           where fixture_id = any(%s) and status_short in ('NS', 'TBD') and kickoff > now()""",
        [list(fixture_ids)]).fetchall()
    if not fixtures:
        return 0
    live = availability.load(conn, fixtures)
    known = known_absences(conn, fixtures, live)
    # the small part first: what each team's latest snapshot excluded, from the rule that can re-pick
    sides = [(f[0], team) for f in fixtures for team in f[2:4]]
    # one snapshot per team, the latest, read through lineup_snapshot_fixture_idx
    stored = {(fid, team): (sid, set(excluded or ())) for fid, team, sid, rule, excluded in conn.execute(
        """select x.fid, x.team, s.snapshot_id, s.selection_inputs->>'rule', s.selection_inputs->'excluded_players'
           from unnest(%s::int[], %s::int[]) as x(fid, team)
           cross join lateral (select snapshot_id, selection_inputs from lineup_prediction_snapshots
                               where fixture_id = x.fid and team_id = x.team
                               order by captured_at desc limit 1) s""",
        [[f for f, _ in sides], [t for _, t in sides]])
        if rule == LINEUP_RULE == "start-model"}
    changed = {}
    for key, (sid, excluded) in stored.items():
        out = {p for p, state in live.get(key, {}).items() if state['excluded']} | known.get(key, (set(), {}))[0]
        if every or out != excluded:
            changed[key] = (sid, out)
    if not changed:
        return 0
    inputs = dict(conn.execute("select snapshot_id, selection_inputs from lineup_prediction_snapshots "
                               "where snapshot_id = any(%s)", [[sid for sid, _ in changed.values()]]).fetchall())
    by_id = {f[0]: f for f in fixtures}
    repicked = 0
    for (fid, team), (sid, out) in changed.items():
        old = inputs[sid]
        pool = {c['player']: c for c in old['scored_candidates'] + old.get('excluded_candidates', [])}
        weight = Counter({p: c.get('clear_probability', c['start_probability']) for p, c in pool.items()
                          if c.get('start_probability') is not None})
        _, scored, predicted = _pick_lineup(
            weight, out, lambda p, _: (tuple(pool[p]['raw_score']), pool[p]['position'], 0), None,
            old['formation'], lambda p: Counter(pool[p]['roles']), True, lambda p: pool[p].get('last_role'))
        xi = [(p, slot or pool[p]['label']) for p, _, _, _, slot in predicted]
        lineups = [(fid, team, p, label, pool[p]['player_rating']) for p, label in xi]
        new = dict(old, excluded_players=sorted(out),
                   scored_candidates=[dict(pool[p], chance=round(m, 3), predicted_starter=p in dict(xi)) for p, _, _, m in scored],
                   excluded_candidates=[{k: v for k, v in pool[p].items() if k != 'chance'} for p in sorted(out & set(pool))],
                   slots=[{'player': p, 'role': slot} for p, _, _, _, slot in predicted],
                   repicked_from=sid)
        conn.execute("delete from predicted_lineups where fixture_id = %s and team_id = %s", [fid, team])
        conn.cursor().executemany("insert into predicted_lineups (fixture_id, team_id, player_id, position, player_rank) "
                                  "values (%s, %s, %s, %s, %s)", lineups)
        lines = _by_line([(r, line_of(label)) for *_, label, r in lineups])
        conn.execute("""update fixture_team_ratings set predicted_xi_rating = %s, predicted_xi_size = %s,
                        predicted_gk = %s, predicted_def = %s, predicted_mid = %s, predicted_fwd = %s
                        where fixture_id = %s and team_id = %s""",
                     [_mean(r for *_, r in lineups), len(lineups), *lines, fid, team])
        lineup_snapshots.capture_predictions(conn, [by_id[fid]], lineups, {(fid, team): new}, live,
                                             teams={fid: {team}})
        repicked += 1
    conn.commit()
    log.info("Predicted XIs re-picked for %d teams after injury-list changes", repicked)
    return repicked


def _write(conn, appearance_scores, to_rank, team_out, lineups, current, season_rows, position_ranks, projections,
           components=None, history=None, skills=None, unmatched=None):
    with conn.cursor() as cur:
        # Rebuilt with truncate + copy rather than updating fixture_players, so the big table
        # isn't rewritten (and bloated with dead rows) on every run
        cur.execute("truncate fixture_player_ranks")
        buf = io.StringIO()
        for fid, player, s, pos in appearance_scores:
            buf.write(f"{fid}\t{player}\t{to_rank(s, pos)}\n")
        with cur.copy("copy fixture_player_ranks (fixture_id, player_id, player_rank) from stdin") as cp:
            cp.write(buf.getvalue())
        cur.execute("truncate fixture_team_ratings")
        buf = io.StringIO()
        for row in team_out:
            buf.write("\t".join(r"\N" if v is None else str(round(v, 2) if isinstance(v, float) else v)
                                for v in row) + "\n")
        with cur.copy("copy fixture_team_ratings (fixture_id, team_id, predicted_xi_rating, predicted_xi_size, "
                      "recent_xi_rating, actual_xi_rating, actual_gk, actual_def, actual_mid, actual_fwd, "
                      "predicted_gk, predicted_def, predicted_mid, predicted_fwd) from stdin") as cp:
            cp.write(buf.getvalue())
        cur.execute("truncate predicted_lineups")
        cur.executemany("insert into predicted_lineups (fixture_id, team_id, player_id, position, player_rank) "
                        "values (%s, %s, %s, %s, %s)", lineups)
        # skipped until db/migrations/20260928_reconstructed_lineups.sql is applied
        if history is not None and cur.execute("select to_regclass('public.reconstructed_lineups')").fetchone()[0]:
            cur.execute("truncate reconstructed_lineups")
            array = lambda xs: "{" + ",".join("NULL" if x is None else str(x) for x in xs) + "}"
            with cur.copy("copy reconstructed_lineups (fixture_id, team_id, players, roles) from stdin") as cp:
                cp.write("".join(f"{fid}\t{team}\t{array(p for p, _ in xi)}\t{array(r for _, r in xi)}\n"
                                 for fid, team, xi in history))
        # the skill scores go in players.skills once db/migrations/20261021_player_skills.sql is applied
        with_skills = skills is not None and cur.execute(
            """select 1 from information_schema.columns where table_schema = 'public' and table_name = 'players'
               and column_name = 'skills'""").fetchone() is not None
        cur.execute("update players set current_rank = null, rank_position = null, rank_minutes = null"
                    + (", skills = null" if with_skills else ""))
        cur.execute("create temp table tmp_cur (player_id int, r numeric(4,1), pos text, mins int, skills jsonb) on commit drop")
        buf = io.StringIO()
        for p, r, pos, mins in current:
            sk = (skills or {}).get(p)
            buf.write(f"{p}\t{r}\t{pos}\t{mins}\t{json.dumps(sk, separators=(',', ':')) if sk else chr(92) + 'N'}\n")
        with cur.copy("copy tmp_cur from stdin") as cp:
            cp.write(buf.getvalue())
        cur.execute("""update players pl set current_rank = t.r, rank_position = t.pos, rank_minutes = t.mins"""
                    + (", skills = t.skills" if with_skills else "") + """
                       from tmp_cur t where pl.player_id = t.player_id""")
        # MC-0090: his rank before the spreads are matched, which orders equal ranks on the lists;
        # skipped until db/migrations/20261221_player_rank_unmatched.sql is applied
        if unmatched is not None and cur.execute(
                """select 1 from information_schema.columns where table_schema = 'public' and table_name = 'players'
                   and column_name = 'rank_unmatched'""").fetchone() is not None:
            cur.execute("update players set rank_unmatched = null where rank_unmatched is not null")
            cur.execute("create temp table tmp_unm (player_id int, r numeric(4,1)) on commit drop")
            listed = {p for p, *_ in current}
            with cur.copy("copy tmp_unm from stdin") as cp:
                cp.write("".join(f"{p}\t{round(min(max(r, 0.0), 100.0), 1)}\n" for p, r in unmatched.items()
                                 if p in listed))
            cur.execute("update players pl set rank_unmatched = t.r from tmp_unm t where pl.player_id = t.player_id")
        cur.execute("truncate player_season_ranks")
        with cur.copy("copy player_season_ranks (player_id, season, season_rank, minutes, team_id) from stdin") as cp:
            cp.write("".join(f"{p}\t{y}\t{r}\t{m}\t{t if t else chr(92) + 'N'}\n" for p, y, r, m, t in season_rows))
        cur.execute("truncate player_position_ranks")
        with cur.copy("copy player_position_ranks (player_id, role_group, position_rank) from stdin") as cp:
            cp.write("".join(f"{p}\t{g}\t{r}\n" for p, gs in position_ranks.items() for g, r in gs.items()))
        cur.execute("truncate player_projected_ranks")
        with cur.copy("copy player_projected_ranks (player_id, season, projected_rank) from stdin") as cp:
            cp.write("".join(f"{p}\t{y}\t{r}\n" for p, ys in projections.items() for y, r in ys.items()))
    player_history.capture(conn, current, season_rows, components)
    conn.commit()
    log.info("Player ratings written: %d current player ranks, %d predicted-lineup rows, %d player-seasons, "
             "%d reconstructed line-ups", len(current), len(lineups), len(season_rows), len(history or ()))
