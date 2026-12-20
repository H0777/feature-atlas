"""Score a matched intervention offline. Never send prompts or call models."""

from collections import defaultdict


def ratio(n, d):
    return n / d if d else None


def measure(rows, arm):
    size = len(rows)
    right = sum(r[arm] == r["truth"] for r in rows)
    unknown = sum(r["truth"] == "U" for r in rows)
    unsupported = sum(r["truth"] == "U" and r[arm] != "U" for r in rows)
    abstentions = sum(r[arm] == "U" and r["truth"] != "U" for r in rows)
    decisive = sum(r[arm] != "U" for r in rows)
    mistakes = size - right - abstentions
    return dict(
        correct=right,
        accuracy=ratio(right, size),
        decisive=decisive,
        decisive_errors=mistakes,
        decisive_error_rate=ratio(mistakes, decisive),
        unnecessary_abstentions=abstentions,
        contradictions=mistakes - unsupported,
        unknown_truths=unknown,
        unsupported=unsupported,
        unsupported_when_unknown=ratio(unsupported, unknown),
        errors_per_item=ratio(mistakes, size),
    )


def compare(rows):
    plain, atlas = (measure(rows, k) for k in ("plain", "atlas"))
    before, after = plain["decisive_error_rate"], atlas["decisive_error_rate"]
    reduction = 1 - after / before if before and after is not None else None
    return dict(
        pairs=len(rows),
        plain=plain,
        atlas=atlas,
        corrected=sum(r["plain"] != r["truth"] == r["atlas"] for r in rows),
        regressed=sum(r["plain"] == r["truth"] != r["atlas"] for r in rows),
        accuracy_gain_pp=100 * (atlas["accuracy"] - plain["accuracy"]),
        relative_decisive_error_reduction=reduction,
    )


def score(data):
    if not (
        isinstance(data, dict)
        and set(data) == {"version", "rows"}
        and type(data["version"]) is int
        and data["version"] == 1
        and isinstance(data["rows"], list)
        and 1 <= len(data["rows"]) <= 20000
    ):
        raise ValueError("expected a v1 paired benchmark with 1..20000 rows")
    models = defaultdict(list)
    cases = defaultdict(list)
    seen = set()
    truth = {}
    for r in data["rows"]:
        if not (
            isinstance(r, dict)
            and set(r) == {"model", "case", "id", "truth", "plain", "atlas"}
            and all(
                isinstance(s, str) and s and s.strip() == s and s.isprintable() and len(s) <= 120
                for s in r.values()
            )
            and all(r[k] in ("Y", "N", "U") for k in ("truth", "plain", "atlas"))
        ):
            raise ValueError("invalid answer fields or labels")
        item = (r["case"], r["id"])
        key = (r["model"], item)
        if key in seen or truth.setdefault(item, r["truth"]) != r["truth"]:
            raise ValueError("duplicate pair or inconsistent truth")
        seen.add(key)
        models[r["model"]].append(r)
        cases[r["case"]].append(r)
    return dict(
        version=1,
        overall=compare(data["rows"]),
        unique_items=len(truth),
        complete_panel=len(truth) * len(models) == len(seen),
        models={k: compare(v) for k, v in models.items()},
        cases={k: compare(v) for k, v in cases.items()},
        truth_verified=False,
        models_invoked=False,
    )
