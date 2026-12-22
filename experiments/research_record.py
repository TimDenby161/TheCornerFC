"""Records a research test's result in the model change register, only if the test was really run.

    python experiments/research_record.py MC-0093 experiments/<name>/run.py

Used by the weekly model research (experiments/RESEARCH.md). Nobody types a figure in: the result
event is copied from the `summary` that the evaluator itself wrote into its results.json, and is
refused unless all of these hold:

1. The change's registration and the evaluator were committed and pushed to origin/staging, and
   the evaluator is unchanged since (no uncommitted edit).
2. results.json was written by that exact evaluator: its code_sha256 is the evaluator's bytes.
   It carries the fingerprint of the data it read (input_sha256), and it was generated after the
   evaluator's commit.
3. The summary is complete and consistent: a 95% interval that holds the estimate, n above zero,
   and `passes` true only when the interval shows a proven gain.
4. The change has no result from this source yet.

A failed test is also given its Rejected decision. A passed one is given nothing more: it ranks
under "Ready for you" for the owner to decide. Register events are only ever appended.
"""
import hashlib
import json
import math
import subprocess
import sys
from datetime import date, datetime, timezone
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
REGISTER = REPO / "experiments" / "changes"
HIGHER_IS_BETTER = ("accuracy", "roi")
METRICS = ("log_loss", "brier", "rps", "accuracy", "calibration_error", "goal_markets_log_loss", "mse", "mae", "roi", "other")
EVALUATIONS = ("development", "backtest", "prospective")
SUMMARY = ("metric", "evaluation", "unseen", "label", "delta", "n", "baseline", "after", "interval", "passes")


class Refused(Exception):
    """The result was not recorded; the register is as it was."""


def _git(*args, repo=REPO):
    done = subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True)
    return done.returncode, done.stdout.strip()


def _number(v):
    return isinstance(v, (int, float)) and not isinstance(v, bool) and math.isfinite(v)


def _better(metric, delta):
    return delta > 0 if metric in HIGHER_IS_BETTER else delta < 0


def check_summary(s):
    """What is wrong with an evaluator's summary, as sentences. Empty when it can be recorded."""
    if not isinstance(s, dict):
        return ["results.json has no summary object"]
    out = [f"summary.{k} is missing" for k in SUMMARY if k not in s]
    if out:
        return out
    if s["metric"] not in METRICS:
        out.append(f"summary.metric is one of {', '.join(METRICS)}")
    if s["evaluation"] not in EVALUATIONS:
        out.append(f"summary.evaluation is one of {', '.join(EVALUATIONS)}")
    if s["unseen"] not in ("yes", "partly", "no"):
        out.append("summary.unseen is yes, partly or no")
    if not isinstance(s["n"], int) or isinstance(s["n"], bool) or s["n"] <= 0:
        out.append("summary.n is a whole number above zero")
    for k in ("delta", "baseline", "after"):
        if not _number(s[k]):
            out.append(f"summary.{k} is a number")
    iv = s["interval"]
    if not (isinstance(iv, list) and len(iv) == 2 and all(_number(x) for x in iv) and iv[0] <= iv[1]):
        out.append("summary.interval is [low, high]")
    elif _number(s["delta"]) and not iv[0] <= s["delta"] <= iv[1]:
        out.append("summary.delta lies inside its interval")
    if _number(s["baseline"]) and _number(s["after"]) and _number(s["delta"]) and abs((s["after"] - s["baseline"]) - s["delta"]) > 1e-9 * max(1.0, abs(s["baseline"])):
        out.append("summary.delta is after minus baseline")
    if not isinstance(s["passes"], bool):
        out.append("summary.passes is true or false")
    elif s["passes"] and not out:
        # a pass needs a proven gain: the whole interval on the better side of zero
        lo, hi = iv
        if not (_better(s["metric"], hi) and _better(s["metric"], lo)) or s["evaluation"] == "development":
            out.append("summary.passes is true only with the whole interval on the better side of zero, on matches it was not built on")
    if not isinstance(s.get("label"), str) or not s["label"].strip():
        out.append("summary.label says what was measured, on which rows")
    return out


def provenance(change_id, run_file, results, *, git=_git):
    """What is wrong with where the result came from, as sentences. Empty when it is sound."""
    out = []
    rel = str(run_file.relative_to(REPO))
    mc = f"experiments/changes/{change_id}.json"
    git("fetch", "-q", "origin", "staging")
    for path in (rel, mc):
        code, _ = git("ls-files", "--error-unmatch", path)
        if code != 0:
            out.append(f"{path} is not committed")
            continue
        code, _ = git("diff", "--quiet", "HEAD", "--", path) if path == rel else (0, "")
        if code != 0:
            out.append(f"{path} has been edited since it was committed")
        code, first = git("log", "--diff-filter=A", "--format=%H", "-1", "--", path)
        if not first or git("merge-base", "--is-ancestor", first, "origin/staging")[0] != 0:
            out.append(f"{path} was not pushed to staging before the result")
    code, last = git("log", "-1", "--format=%H %cI", "--", rel)
    sha = hashlib.sha256(run_file.read_bytes()).hexdigest()
    if results.get("code_sha256") != sha:
        out.append("results.json was not written by this evaluator (code_sha256 differs)")
    inputs = results.get("input_sha256")
    if not (isinstance(inputs, str) and len(inputs) == 64 and all(c in "0123456789abcdef" for c in inputs)):
        out.append("results.json does not fingerprint the data it read (input_sha256)")
    try:
        made = datetime.fromisoformat(results["generated_at"])
        committed = datetime.fromisoformat(last.split()[1]) if last else None
        if committed is None or made <= committed:
            out.append("results.json was generated before the evaluator was committed")
    except (KeyError, ValueError, IndexError, TypeError):
        out.append("results.json says when it was generated (generated_at)")
    return out


def events_for(change, summary, source, today):
    """The events to append: the result, and for a failed test its Rejected decision."""
    if any(e.get("type") == "result" and e.get("source") == source for e in change["events"]):
        raise Refused(f"{change['id']} already has a result from {source}")
    rel = summary["delta"] / abs(summary["baseline"]) if summary["baseline"] else None
    how = f"{abs(rel):.2%} {'better' if _better(summary['metric'], summary['delta']) else 'worse'}" if rel is not None else f"delta {summary['delta']:+.6g}"
    lo, hi = summary["interval"]
    proven = _better(summary["metric"], lo) == _better(summary["metric"], hi)
    meaningful = (f"{'Passes' if summary['passes'] else 'Fails'} its registered pass rule: {how} on {summary['n']:,} rows, "
                  f"95% interval {lo:+.6g} to {hi:+.6g} ({'clear of zero' if proven else 'across zero'}).")
    result = {"date": today, "type": "result", "evaluation": summary["evaluation"], "unseen": summary["unseen"],
              "label": summary["label"], "metric": summary["metric"], "delta": summary["delta"], "n": summary["n"],
              "baseline": summary["baseline"], "after": summary["after"], "interval": [lo, hi], "interval_level": 0.95,
              "meaningful": meaningful, "source": source, "period": summary.get("period"), "vs_market": None}
    out = [result]
    if not summary["passes"]:
        out.append({"date": today, "type": "decision", "status": "Rejected",
                    "reason": f"Weekly model research: failed its registered pass rule ({how}, interval {'across zero' if not proven else 'clear of zero'})."})
    return out


def record(change_id, run_file, *, git=_git, today=None):
    run_file = Path(run_file).resolve()
    results_path = run_file.parent / "results.json"
    path = REGISTER / f"{change_id}.json"
    if not path.exists():
        raise Refused(f"{change_id} is not in the register")
    if not results_path.exists():
        raise Refused(f"{results_path.relative_to(REPO)} does not exist: run the evaluator first")
    results = json.loads(results_path.read_text(encoding="utf-8"))
    wrong = check_summary(results.get("summary")) + provenance(change_id, run_file, results, git=git)
    if wrong:
        raise Refused("Not recorded:\n  " + "\n  ".join(wrong))
    change = json.loads(path.read_text(encoding="utf-8"))
    new = events_for(change, results["summary"], str(results_path.relative_to(REPO)), today or date.today().isoformat())
    change["events"] += new
    path.write_text(json.dumps(change, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    return new


if __name__ == "__main__":
    if len(sys.argv) != 3:
        print(__doc__.split("\n\n")[1])
        sys.exit(2)
    try:
        added = record(sys.argv[1], sys.argv[2])
    except Refused as exc:
        print(exc)
        sys.exit(1)
    print(f"{sys.argv[1]}: recorded {', '.join(e['type'] for e in added)} ({added[0]['meaningful']})")
