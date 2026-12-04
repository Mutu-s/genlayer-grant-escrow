# Milestone Grant Escrow — a GenLayer Intelligent Contract

Trust-minimised grants for open-source work. A funder escrows GEN for a
project split into milestones, each with written acceptance criteria. The
grantee delivers a milestone by pointing at a merged GitHub pull request.
GenLayer validators verify the PR and judge it against the criteria. The
contract pays, refunds and enforces deadlines on its own.

It is the on-chain version of what grant programmes (including GenLayer's own
Builders milestones) do by hand today: *"show me the merged work, does it meet
what we agreed, release the tranche."*

Built for GenVM v0.4 (`py-genlayer:kzybg95…`): Studio v0.123+, Testnet
Bradbury Phase 3 and Clarke.

## Flow

```
funder   ── create_grant(grantee, github login, repo, milestones[], reviewers, require_ci)  + value = total
grantee  ── submit_milestone(grant_id, https://github.com/<repo>/pull/<n>)
              │
              ├─ stage 1  FACTS      gl.eq_principle.strict_eq
              │    every validator reads the PR, its files and CI check-runs from the
              │    GitHub API and reduces them to canonical fields: merged, merged_by,
              │    author, base repo, created_at, CI status, sorted diff excerpt
              │
              ├─ hard rules (deterministic, no LLM, no attempt consumed)
              │    right repo · merged · authored by the grantee · merged by an approved
              │    reviewer (or not self-merged) · opened after the grant · CI green
              │    (if required) · PR not used before · before the deadline
              │
              ├─ stage 2  JUDGEMENT  gl.vm.run_nondet on the agreed inputs only
              │    LLM marks each criterion met/unmet and scores 0–100; validators
              │    re-run and must reach the same derived verdict, score within ±20
              │
              └─ settlement (deterministic)
                   accepted      → milestone amount credited to the grantee, next milestone opens
                   needs_changes → feedback + unmet criteria stored, attempt counted
                   rejected      → attempt counted; 3 attempts → milestone failed
                                   a failed milestone is terminal: no further submissions, only reclaim
funder   ── reclaim(grant_id)      after a failure or a missed deadline: refunds every open milestone
anyone   ── withdraw()             pull-payment via gl.chain.Account(..).emit_transfer
```

## Consensus design

Two different questions, two different equivalence rules:

| Stage | Question | Rule | Why |
|---|---|---|---|
| Facts | What does GitHub say about this PR? | `strict_eq` on canonical fields | A merged PR is immutable: every honest node must see the same thing. Volatile fields (comment counts, `updated_at`, mergeability) are never included; CI is reduced to `none/pending/success/failing`; files are sorted and excerpts capped deterministically. |
| Judgement | Does the work meet the criteria? | `run_nondet`, comparative | Validators re-run the review **on the agreed facts** (not on their own fetch), so disagreement can only come from the judgement itself. They compare the *derived verdict* plus a score tolerance, never the wording. |

The verdict is a contract rule applied to the agreed review, not something the
model chooses:

```
accepted       all criteria met and score ≥ 70
needs_changes  at least half of the criteria met
rejected       otherwise
```

Validators reject leader output that does not cover every criterion, and any
leader error in stage 2 (only model failures are possible there), forcing a
rotation instead of locking in a broken review.

### Abuse cases handled

| Attempt | Outcome |
|---|---|
| Submit someone else's PR | `author` must equal the grantee's GitHub login |
| Merge your own unreviewed PR | Needs a reviewer list containing the merger; with no list, self-merges are refused |
| Re-use old work | PR `created_at` must be after the grant was created |
| Same PR for two milestones / grants | `used_prs` index |
| Red CI | `require_ci` demands `success` from GitHub check-runs |
| Prompt injection in the PR description or diff | Inputs are delimited as untrusted; the model only fills a fixed JSON shape and the payout rule is code |
| Grantee disappears | Funder reclaims after the deadline; accepted milestones stay paid |
| Funder disappears | Payouts need no funder action |

Escrow accounting is explicit: `escrowed` always equals the sum of open
milestone amounts; `released + reclaimed + open = total` for each grant.

## API

| Method | Kind | Notes |
|---|---|---|
| `create_grant(grantee, grantee_github, repo, title, milestones_json, reviewers_csv, require_ci)` | write, payable | `milestones_json = [{"criteria": [..], "amount": "<wei>", "days": n}]`, value must equal the total; 1–8 milestones, 1–6 criteria each |
| `submit_milestone(grant_id, pr_url)` | write | grantee only; returns `accepted` / `needs_changes` / `rejected` |
| `reclaim(grant_id)` | write | funder only; after a failed milestone or a missed deadline |
| `withdraw()` | write | sends the caller's credited balance |
| `get_grant(grant_id)` · `get_claimable(address)` · `get_stats()` | view | |

## Live run (GenLayer Studio, 27 Nov 2026)

Escrow `0x959CaD9040a48760ba74ee8E401cdc6c7DAb847f`, full record in
[`deployments/studionet.json`](deployments/studionet.json).

1. **Grant created** (`0x02dd1ee3…2063e`): 8 GEN for `Mutu-s/genlayer-sla-oracle`
   in two milestones (5 GEN: batch SLA reports + tests; 3 GEN: fee escrow).
2. **Work delivered** two minutes later as a real PR:
   [Mutu-s/genlayer-sla-oracle#1](https://github.com/Mutu-s/genlayer-sla-oracle/pull/1),
   merged.
3. **Milestone submitted** (`0x4bcc6635…8aa91`): validators agreed on the GitHub
   facts and on the review, both criteria met, score 95 → `accepted`,
   5 GEN credited, milestone 2 opened.
4. **Withdrawn** (`0x2951440e…e653a`, finalized): the escrow's balance fell by
   exactly 5 GEN and the grantee received it. 3 GEN remain escrowed for
   milestone 2.

## Tests

19 direct-mode tests (`genlayer-test`): creation rules and exact funding;
payout and withdrawal; sequential milestones to completion; every hard rule
(unmerged, wrong author, self-merge, unapproved merger, PR before grant, CI
failing / pending, wrong base repo, wrong URL, re-used PR); verdict rules
(all met, partial, low score, none met, malformed review); attempts → failure
→ refund; deadlines and partial reclaim; and the stage-2 validator: agreeing
on a close score, rejecting a different verdict, a score outside tolerance, a
forged leader output and a leader error.

```bash
python -m venv .venv && .venv/bin/pip install genlayer-test pytest cloudpickle
.venv/bin/python -m pytest tests -q        # 19 passed
```

`tests/conftest.py` patches two gaps in genlayer-test 0.30.2's direct mode for
v0.4 runners: its LLM mock returns a dict where the SDK expects JSON text, and
it has no handler for value transfers (`EmitExternalMessage`). The stage-1
`strict_eq` validator runs in a GenVM sandbox that direct mode cannot execute;
it is covered by the live run above.

## Limits

- One PR per milestone; work spread across several PRs should be merged into
  one, or split into milestones.
- The review sees the PR description and capped diff excerpts (9k chars), not
  the whole repository.
- Uses the public GitHub API without a token (60 requests/hour per node).

## License

MIT
