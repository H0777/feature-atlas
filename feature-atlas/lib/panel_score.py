"""Paired multi-arm answer benchmark with trial-aware, project-clustered uncertainty."""

import random
import math
import statistics
from collections import defaultdict
from answer_benchmark import ratio, measure


def need(cond):
    if not cond:
        raise ValueError("invalid v2 benchmark, incomplete arms, inconsistent label or duplicate observation")


def label(v):
    return isinstance(v, str) and v.isprintable() and v == v.strip() and 1 <= len(v) <= 120


def summarize(rows, arms, baseline):
    values = {a: measure(rows, a) for a in arms}
    ref = values[baseline]
    for a, v in values.items():
        v["gain_pp"] = 100 * (v["accuracy"] - ref["accuracy"])
        v["corrected"] = sum(r[baseline] != r["truth"] == r[a] for r in rows)
        v["regressed"] = sum(r[baseline] == r["truth"] != r[a] for r in rows)
        prior = ref["decisive_error_rate"]
        error = v["decisive_error_rate"]
        v["relative_decisive_error_reduction"] = 1 - error / prior if prior and error is not None else None
        v["accuracy_on_known"] = ratio(
            v["correct"] - v["unknown_truths"] + v["unsupported"], len(rows) - v["unknown_truths"]
        )
    return dict(items=len(rows), arms=values)


def intervals(by_case, arms):
    # A case is the resampling unit, retaining all models, questions and trials within it.
    if not 2 <= len(by_case) <= 512:
        return None
    result = {}
    for arm in arms:
        values = [by_case[k]["arms"][arm]["gain_pp"] for k in sorted(by_case)]
        rng = random.Random(802)
        samples = sorted(sum(rng.choices(values, k=len(values))) / len(values) for _ in range(2000))
        result[arm] = dict(
            mean_project_gain_pp=statistics.mean(values), percentile_95=[samples[50], samples[1949]]
        )
    return dict(unit="case", seed=802, draws=2000, metric="unweighted_mean_case_gain_pp", arms=result)


def score(data):
    need(
        isinstance(data, dict)
        and set(data) in ({"version", "rows", "baseline"}, {"version", "rows", "baseline", "sessions"})
        and type(data.get("version")) is int
        and data["version"] == 2
        and label(data.get("baseline"))
        and isinstance(data.get("rows"), list)
        and 1 <= len(data["rows"]) <= 20000
    )
    baseline = data["baseline"]
    keys = set()
    truths = {}
    arms = []
    rows = []
    groups = {name: defaultdict(list) for name in ("model", "case", "category", "lang", "trial")}
    expected_sessions = set()
    for item in data["rows"]:
        need(
            isinstance(item, dict)
            and set(item) == {"model", "trial", "case", "category", "lang", "id", "truth", "answers"}
            and all(label(v) for k, v in item.items() if k != "answers")
            and item["truth"] in ("Y", "N", "U")
        )
        answer = item["answers"]
        need(
            isinstance(answer, dict)
            and 2 <= len(answer) <= 8
            and all(label(k) and k != "truth" and v in ("Y", "N", "U") for k, v in answer.items())
        )
        if not arms:
            arms = sorted(answer)
            need(baseline in arms)
        need(sorted(answer) == arms)
        item_id = item["case"], item["id"]
        row_key = item["model"], item["trial"], item_id
        truth = item["truth"], item["category"], item["lang"]
        need(row_key not in keys and truths.setdefault(item_id, truth) == truth)
        keys.add(row_key)
        row = dict(truth=item["truth"], **answer)
        rows.append(row)
        for k, g in groups.items():
            g[item[k]].append(row)
            need(len(g) <= 1000)
        for arm in arms:
            expected_sessions.add((item["model"], item["trial"], item["case"], arm))
    costs = {}
    if "sessions" in data:
        sessions = data["sessions"]
        need(isinstance(sessions, list) and len(sessions) == len(expected_sessions))
        by_arm = defaultdict(list)
        for row in sessions:
            need(
                isinstance(row, dict)
                and set(row) == {"model", "trial", "case", "arm", "seconds", "input_tokens", "output_tokens"}
            )
            k = tuple(row[name] for name in ("model", "trial", "case", "arm"))
            need(all(label(v) for v in k) and k in expected_sessions)
            expected_sessions.remove(k)
            need(
                type(row["seconds"]) in (int, float)
                and 0 <= row["seconds"] <= 86400
                and math.isfinite(row["seconds"])
            )
            need(
                all(
                    row[n] is None or type(row[n]) is int and 0 <= row[n] <= 10**9
                    for n in ("input_tokens", "output_tokens")
                )
            )
            by_arm[k[-1]].append(row)
        for arm, items in by_arm.items():
            costs[arm] = dict(
                sessions=len(items), median_seconds=statistics.median(r["seconds"] for r in items)
            )
            for name in ("input_tokens", "output_tokens"):
                observed = [r[name] for r in items if r[name] is not None]
                costs[arm][name] = dict(
                    reported_sessions=len(observed), total=sum(observed) if observed else None
                )
    breakdown = {
        k: {v: summarize(items, arms, baseline) for v, items in group.items()} for k, group in groups.items()
    }
    return dict(
        version=2,
        unique_items=len(truths),
        complete_panel=len(rows) == len(truths) * len(groups["model"]) * len(groups["trial"]),
        overall=summarize(rows, arms, baseline),
        baseline=baseline,
        breakdown=breakdown,
        accuracy_uncertainty=intervals(breakdown["case"], arms),
        costs=costs,
        models_invoked=False,
        truth_verified=False,
    )
