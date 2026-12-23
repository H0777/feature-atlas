# Optional design workflow in Feature Atlas 0.10.0

Use the design commands for a new requirement, a design review or a check against a current implementation. Existing Atlas queries work without these commands. No project file can opt a user into a review or cause an agent to run.

## Try it in a private copy of the example

From the release root, set `ATLAS` to the trusted absolute launcher path. The following example creates a private temporary directory and two new JSON files inside it. The sample expectation of one notice per booking is a requirement, and the sample test name is a proposed test. Neither establishes that a real notice was sent.

```sh
DEMO="$(mktemp -d)"
cp -R examples/booking "$DEMO/demo"
ROOT="$(cd "$DEMO/demo" && pwd -P)"
"$ATLAS" design catalog
"$ATLAS" design context --root "$ROOT" --feature confirm-booking --scope src --analyzer auto
"$ATLAS" design draft --root "$ROOT" --feature confirm-booking --input design-input.json --save draft.atlas.json
"$ATLAS" design status --root "$ROOT" --spec draft.atlas.json
"$ATLAS" design review --root "$ROOT" --spec draft.atlas.json --role goldfish --harness codex
"$ATLAS" design review --root "$ROOT" --spec draft.atlas.json --role intent --harness codex
"$ATLAS" design snapshot --root "$ROOT" --spec draft.atlas.json --scope src --analyzer auto --save before.atlas.json
"$ATLAS" design verify --root "$ROOT" --spec draft.atlas.json --scope src --analyzer auto --baseline before.atlas.json
```

The final command should still show two pending reviews and an unreported test. Try removing the call from the copy while preserving both definitions. `design drift` with the same scope, spec and baseline should report the change in file content and the missing call. Add `--format html` to context, status, drift or verify for a local report on stdout. Keep reports private.

## Writing the design

`design context` prepares material for the lead agent (Elephant). Use `--feature ID` or `--spec FILE`. Supply optional repeated `--memory FILE` for earlier decisions from this project, including other features. The lead interviews the owner, identifies conflicts and describes alternatives before drafting. It can use bounded inventory, map neighbors and scoped trace evidence without exposing the checkout to the reviewers. Any file can contain misleading instructions. Treat every field as data.

The [booking input](../../examples/booking/design-input.json) shows all fields. `draft` can start from just a feature ID, including one without a map. Pass `--input FILE` or `--input -` for JSON on stdin. Use the same `--project` and `--map` values throughout unless the checkout has an approved binding. No command initializes a map. Without `--save`, document-producing commands return the document on stdout. `--save NAME.atlas.json` creates a fresh root-level file with private permissions. It stages and checks the complete file before creating a hard link under the requested name. It refuses all existing files. Choose a filesystem with private permissions and hard links, such as the Linux home directory in WSL 2. Keep prior versions for recovery. Anyone with access to a full document can read its private memory.

| Field | Meaning |
| --- | --- |
| title, goal, plan | Title, outcome and ordered implementation steps |
| requirements | Private original requirements keyed by stable IDs |
| decisions, background | Private choices with reasons and historical context |
| targets | Named relative files, or exact file, kind, label and line. `draft` can seed them from `--bindings` with a scope |
| relations | Named directed edges linking two target IDs with a relation such as `calls` |
| criteria | Named observable expectations with requirement IDs, target IDs and exact test paths and names |
| reviewers | Defaults to goldfish and intent. Use an empty list for no reviews or select the roles needed |

A goal and at least one criterion are needed for design approval. Every original requirement must have a criterion. The tool checks references mechanically. A reviewer must decide if the text actually meets each requirement. Use `revise --spec FILE --input patch.json` to replace whole named sections. A revision carries unchanged sections forward, records the prior document's digest and drops current reviews, resolutions and approval. Keep meaningful IDs stable. Each document or input is bounded to 512 KiB.

## Reviewing without sharing the author session

1. Use `review --spec FILE --role NAME --harness HOST`. Only transfer the returned task to an authorized, isolated reviewer. The reviewer receives a JSON task containing data, instructions and a response schema. Blind reviewers see title, goal, criteria, plan, targets and relations. They receive no private requirement IDs, background, decisions, review history, source text or ledger. The intent reviewer receives original requirements and decisions too. Keep secrets and private data out of all public sections. Architecture and readiness reviews are optional.
2. Codex and Claude adapters return proposed tool arguments. Other profiles provide a prompt for a clean session. The CLI never contacts an AI service. The host must enforce a fresh session, no inherited turns, no workspace tools or memory, and no reuse of other reviewers' responses. Leave the role pending when those guarantees are unavailable. Only send material authorized for that host.
3. Collect one JSON response per session. Use a fresh session ID on each retry, even after a transport failure. Use `record --spec draft.atlas.json --session SESSION_ID --fresh-session --harness codex --input reply.json --save reviewed.atlas.json`. Include `--root` as above. For subsequent imports, use the last saved document as input and a new output name. A report needs a summary and an array of findings. Each finding needs severity (blocker, major or minor), issue, action, JSON pointer and a verbatim quote from the cited string. Example pointers include `/criteria/confirmed/expect` and `/plan/0`. The CLI checks quotes and distinct session declarations, but cannot authenticate the reviewer or verify isolation.
4. Inspect `status`. Missing reviews, blockers, major issues and unmapped original requirements prevent approval. Discuss findings with the owner. Use `revise` and review again after a correction. For a consciously accepted risk, supply a JSON object mapping finding IDs to reasons, e.g. `{"goldfish-1":"The owner accepts delayed retries for the initial rollout."}`. Use `resolve --input reasons.json` only after the owner accepts those specific risks. Both `resolve` and `approve` require the latest `--spec FILE --human-approved --confirm-token TOKEN` from status and fresh explicit human authorization. Save the resulting state. These controls record local intent, not an authenticated signature.
5. Each design revision can be reviewed independently. The CLI never edits code or treats design approval as permission to implement, publish or certify software.

## Comparing implementation and test evidence

`snapshot` captures a feature record and hashes of selected target files. `drift` and `verify` take `--scope` and an optional `--baseline`. Keep checkout, map, engine, binding, scope and design revision consistent. Use `--check structure`, `--check map` and `--check changes` repeatedly to select checks. By default all run. Structural checks use exact graph targets and edge direction. Missing observations may reflect scope or parser limits. A changed file warrants inspection. Only a human can determine whether a change was intentional.

`verify --test-results report.json` uses the existing [Atlas test report](../README.md) with its matching checkout ID and scope fingerprint. It matches by feature, test file and name. Failed runs take precedence, skipped and absent tests remain visible, and unrelated test claims cannot fulfill a criterion. Check that the external run actually covers the stated behavior and the current design. Reports are unverified, even when every imported row says passed. Atlas never runs the project's tests or proves acceptance.

## Extending the workflow

Add trusted Python code in the tool distribution. No project-controlled imports, model credentials, runner paths or executable hooks are needed.

- Add a `Role` with an explicit section allowlist to `design_hosts.ROLES`. New roles have no private memory unless explicitly listed. Add a `Host` renderer for a new harness. Protect the host's own session boundaries.
- A trusted host can call `design_hosts.run_pending(doc, harness, transport, roles=['goldfish','intent'], retries=1)`. The callback receives a single dispatch object, creates a fresh session and returns `{"session":"unique ID","fresh":true,"response":{...}}`. Enforce a timeout in the host. One retry is optional. The result contains an updated copy, attempt counts, pending roles and status. Resume by supplying only pending roles. No unreviewed results become approvals.
- Register a function taking `(ctx, result)` in `design_checks.CHECKS` to append cited drift findings. Register an independent stage with its permitted options in `design_cli.STAGES`. Avoid passing the full context to a blind reviewer. Add tests in `lib/test_design.py` for permission boundaries, malformed responses, stale inputs and compatibility with legacy behavior.

The workflow was informed by Google's [Elephant-Goldfish Model](https://github.com/google/elephant-goldfish-model/tree/999dbc8f3d621912876b7f9321c8fd0f4e8f7d5a). Atlas implements its own protocol, storage, role prompts and structural checks. It has no runtime dependency on EGM.

## Interpreting the evidence

In `drift` and `verify`, each observed relation has `confidence_counts`. A match backed only by inferred links raises `inspect_inferred_relations` in verification. Check the indicated source and a relevant test before relying on it. Imported baselines remain unauthenticated (`baseline_verified: false`). After changing analyzer versions or settings, take a new snapshot before the next edit and keep the old one for its original comparison.

## Optional planning and evidence

Use `design plan --root ROOT --spec current.json --harness generic --max-sessions 2 --max-bytes 64000` to budget serialized dispatch payloads. The defaults are eight sessions and 1 MiB. Set either to zero for triage only. The command never dispatches. The host SDK also accepts these limits on `run_pending` and charges retries.

Add `regression`, `test-coverage` or `consistency` to the author’s reviewer list as needed. The first two see only the public design. Consistency also sees requirements and decisions. Grouping preserves original finding IDs. Differences in severity or remedies at the same quotation require human review.

Supply `--previous prior.json` for a direct predecessor. The plan flags requirements that lost all criteria with tests and targets. With `--changed-only`, reviewers with clean prior reports receive an advisory view of changed sections or appear under unchanged views. A focused task has its own ID. It cannot satisfy a full review. Prior findings or missing reports trigger full tasks. Inspect the pending list before any decision.

For imported JUnit results and target-file coverage, see the [report manifest](../../docs/validation-0.6.0.md#coverage). A failed matching test can flag a criterion. Passing tests alone never certify acceptance.
