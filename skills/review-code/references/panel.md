# The review workflow: contract and findings

`workflows/code-review.js` has one routing input, `level`. xhigh and max run
the panel; low, medium, and high run one reviewer at the registered agent's
model and effort (a structured-result form of the direct dispatch, used by
the benchmark). Both shapes return the same object.

## Args

Required: `level`, `base`, `baseCommit` (`git merge-base <base> HEAD`),
`headCommit` (`git rev-parse HEAD`). The caller pins the range; every prompt
names both commits and diffs `<mb> <head>`.

Optional:

- `repo` — absolute path of the checkout under review when it is not the
  session's cwd (a worktree). Shell-quoted into every command.
- `lens` — one scalpel mandate for a single-reviewer level.
- `lenses` — an array replacing the panel's derived scalpel set (sweep + one
  reviewer per lens).
- `maxLenses` — cap on derived scalpels, at most 5.
- `finderAgent` — agent type for every reviewer (defaults to the rung's own
  registered reviewer — `doperpowers:reviewer-low`, `doperpowers:reviewer-medium`,
  or `doperpowers:reviewer-high` — on single-reviewer levels and
  `doperpowers:reviewer-medium` on panel levels; the rung's model and effort
  override its pin).
- `deriverModel`/`deriverEffort`, `finderModel`/`finderEffort`,
  `verifierModel`/`verifierEffort` — per-lane overrides of the ladder.

## The ladder

| Level | Shape | Deriver | Finders | Verifier |
|---|---|---|---|---|
| low | single | – | sol / high | – |
| medium | single | – | astra / medium | – |
| high | single | – | astra / high | – |
| xhigh | panel | sol / high | sol / high | sol / high |
| max | panel | sol / xhigh | astra / high | astra / high |

The panel on Sol finders and a Sol verifier tends to raise design choices the
change documents as intended, and to confirm them (observed on GPT-5.6 Sol,
not yet re-measured on GPT-6.1; two such false positives on the seeded
benchmark set, max raised none): weigh a panel finding against the change's
stated intent — especially structural design findings on Sol rungs, which have
not yet been re-benchmarked against the seeded set (distinguish a genuinely
simpler design with clear pre-merge payoff from a binding choice or style
preference).

## The panel

A lens deriver reads the diff and writes zero to five scalpel mandates (a
mandate must earn its slot). A lens-free sweep plus one reviewer per mandate
run concurrently, each returning structured findings. One binding verifier
re-inspects every candidate, marks duplicates, assigns `severity` and
`preExisting`, and rules `CONFIRMED`, `PLAUSIBLE`, or `REFUTED`; its verdict
set is checked mechanically (one verdict per candidate, a duplicate graph
that resolves) with one repair round. A fresh gap-sweep pass then inspects
the diff and enclosing functions against the verified list for missed defects
(up to 6 candidates); if it surfaces anything, the verifier rules on those
new candidates too (zero extra verification when empty). Seven to nine agents,
five to ten minutes.

## Isolation

Without `repo`, every stage runs in a fresh worktree at HEAD: reviewers read
committed content, and nothing they run can touch the session's working tree.
With `repo` set that isolation does not apply, so point it at an untouched
checkout. The registered reviewers cannot start a second review inside the
first, since their tool lists lack `Agent` and `Skill`; the deriver and
verifier are plain agents and are only told not to, in their prompts.

## Result

```
{ verdict, findings, coverage, lenses, explanation, target, level, pool? }
```

- `verdict` — `correct` (no blocking `Critical` or `Important` diff finding,
  nothing lost), `incorrect` (at least one blocking `Critical` or `Important`
  diff finding), or `interrupted` (no verdict about this diff can be
  asserted: the sweep, a verifier, or the single reviewer was lost, or a
  lane died where a clean verdict would otherwise have been claimed). Purely
  `preExisting` and `Nit` findings do not make the verdict `incorrect`.
- `findings` — ranked `{id, severity, preExisting, title, file, lines,
  comment, sources, verdict?}` (`severity` is `Critical | Important | Nit`,
  `preExisting` is boolean; blocking diff findings come first, then
  pre-existing `Critical`/`Important`, then `Nit`). On panel levels only
  `CONFIRMED` and `PLAUSIBLE` items survive (each carrying `verdict`),
  deduplicated, with `sources` naming every lane that raised it.
- `coverage` — one row per lane: `{finder, lens, status: ok|dead, candidates}`.
- On `interrupted`, verified findings still ride along as partial evidence,
  and any unjudged candidate pool is attached raw as `pool`.

When the run returns, re-resolve the merge-base and HEAD: if either moved, the
verdict describes a diff that no longer exists — read it as `interrupted`.

## Working with findings

A reviewer finds something on every pass, so a clean verdict is not where
the work stops: weigh each upheld finding against the change's intent (and
check the trigger condition noted on `PLAUSIBLE` items), fix what the change
owes through a fix wave, log untouched `preExisting` defects to tech debt
rather than fixing them in the PR, re-review after a substantial wave, and
stop when a round leaves nothing worth fixing.
