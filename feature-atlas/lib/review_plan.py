"""Bounded review planning. Prior responses never silently authorize a revision."""

from collections import defaultdict

import design_review
import design_hosts
from design_spec import need
from review import digest


def normalize(value):
    return " ".join(value.casefold().split())


def reconcile(state):
    grouped = defaultdict(list)
    sources = defaultdict(list)
    for item in state["findings"]:
        key = item["path"], normalize(item["quote"])
        grouped[key + (normalize(item["issue"]), normalize(item["action"]))].append(item)
        sources[key].append(item)
    merged = []
    for group in grouped.values():
        # status() ordered the findings by severity. Keep every ID and risk.
        merged.append(
            dict(
                representative=group[0]["id"],
                members=[r["id"] for r in group],
                severity=group[0]["severity"],
                path=group[0]["path"],
            )
        )
    conflicts = []
    for (path, _), rows in sources.items():
        if len({r["reviewer"] for r in rows}) < 2:
            continue
        reasons = []
        if len({r["severity"] for r in rows}) > 1:
            reasons.append("severity_disagreement")
        if len({normalize(r["action"]) for r in rows}) > 1:
            reasons.append("different_remedies")
        if reasons:
            conflicts.append(dict(path=path, ids=[r["id"] for r in rows], reasons=reasons))
    return dict(groups=merged, potential_conflicts=conflicts, automatic_resolution=False)


def requirements(content):
    return {
        r: {
            k
            for k, v in content["criteria"].items()
            if r in v["requirements"] and v["targets"] and v["tests"]
        }
        for r in content["requirements"]
    }


def plan(ctx):
    args, doc = ctx.args, ctx.doc
    state = design_review.status(doc)
    prior = ctx.document(args.previous) if args.previous else None
    if prior:
        need(
            prior["feature"] == doc["feature"] and doc["history"] == prior["history"] + [digest(prior)],
            "previous must be the direct predecessor",
        )
    need(not args.changed_only or prior, "changed-only requires --previous")
    need(0 <= args.max_sessions <= 64 and 0 <= args.max_bytes <= 4 << 20, "invalid review budget")
    jobs = []
    deferred = []
    unchanged = []
    used = 0
    for role in state["pending"]:
        packet = design_review.request(doc, role)
        changed = list(packet["document"])
        focused = False
        if prior and role in prior["reports"] and not prior["reports"][role]["response"]["findings"]:
            old = design_review.request(prior, role)["document"]
            changed = [k for k, v in packet["document"].items() if old.get(k) != v]
            if args.changed_only:
                if not changed:
                    unchanged.append(role)
                    continue
                focused = True
                packet["document"] = {k: packet["document"][k] for k in changed}
                packet["task"] += (
                    " Review only the changed sections shown here. Other sections have been withheld."
                )
                # A partial report cannot satisfy record() for the complete revision.
                partial = digest([packet["review_id"], "focused", changed])
                packet["review_id"] = packet["response_shape"]["review_id"] = partial
        hand = design_hosts.handoff(packet, args.harness)
        size = len(design_hosts.encode(hand["dispatch"]).encode())
        if len(jobs) >= args.max_sessions or used + size > args.max_bytes:
            deferred.append(role)
            continue
        used += size
        jobs.append(dict(role=role, changed_sections=changed, advisory_only=focused, bytes=size, task=hand))
    current = requirements(doc["content"])
    before = requirements(prior["content"]) if prior else {}
    lost = [k for k, v in before.items() if v and not current.get(k)]
    return dict(
        jobs=jobs,
        unchanged_views=unchanged,
        deferred=deferred,
        bytes=used,
        sessions=len(jobs),
        lost_evidence_links=sorted(lost),
        requirements_without_test_targets=sorted(k for k, v in current.items() if not v),
        reconciliation=reconcile(state),
        pending=state["pending"],
        automatic_dispatch=False,
        approval_granted=False,
        acceptance_proven=False,
    )
