# Roadmaps

For long-horizon work whose route is still open: raising a performance or
quality ceiling, reworking an architecture, any effort whose next step depends
on what the last one found. The document is a living spec
([living-spec.md](living-spec.md)) with a `## Roadmap` where a settled spec has
its design. `Purpose` states the root objective and `Acceptance` the
representative evidence that it was reached; both hold still, though a late
sample used for a fix is replaced. The roadmap is rewritten as the work
teaches. Plan it from the root objective, not from the acceptance samples.

## Starting

Write it early, before the objective and the reasons behind the plan live only
in a conversation. Keep it and its ledgers on a branch every participant reads:
a record left on an experiment's branch is lost when the work moves on, and a
failed attempt's branch never merges.
doperpowers:brainstorming comes first only when the objective itself is unclear
or a product, taste or substantive design decision needs your human partner's
approval.

Tell your human partner the root objective as you understand it and what will
show it was reached; those are theirs to correct, and the roadmap is yours to
revise. When the work is already
authorized, start without waiting. The architectural review applies once the
spec binds architecture; a roadmap alone does not need it. Architecture that is
already binding keeps a `## Design` section, or a link to the spec that holds
it.

## The roadmap, and the ledgers behind it

The roadmap holds what choosing the next work needs and nothing else, so that
it can be read whole every time. Everything it rests on goes in ledgers it
links (`docs/doperpowers/ledgers/`): attempts and their results, what was ruled
out, the longer account behind a decision (a binding decision keeps its short
reason beside it), measurements, ideas not yet worth a place. Split them however a later agent would look something up, by kind or by
subject. A row that says what was asked, what came out, how strong the evidence
is and where the result went saves the next agent from trying it again. When an
attempt closes, its line leaves the roadmap for a ledger. A ledger nothing
links is as good as lost.

The roadmap's form follows the work. Patterns to choose from, combine or
replace:

- *Critical path:* the few things that block the objective, who has each, and
  whose answer releases anything on hold. Fits when much depends on a few
  pieces.
- *Opportunity map:* directions toward the objective with what each might buy,
  started or not. Fits raising a ceiling, where stopping early is the usual
  failure.
- *Open questions:* what must be learned, in the order the answers unlock each
  other. Fits research and architecture whose shape is unknown.
- *Ladder:* intermediate states of the real system, each usable and nearer the
  objective. Fits a long migration or a capability that grows.
- *Domains:* a standing area per owner, with its current attempt. Fits a team.

Two things belong in the roadmap itself whatever its form, because losing them
turns the work:

- **What an attempt's result would change:** the decision that hangs on it, the
  cheapest check that could rule it out, and the check on the real system that
  would confirm it. Without these, attempts drift toward whatever is easiest to
  measure.
- **What ends a temporary limit** (no hardware yet, private branch only), with
  who set it and why. A limit written without its end is carried from summary to
  summary until it reads as the objective.

## Working from it

Reread it before choosing or assigning work, after a compaction (the summary
names its path), and before telling your human partner where the work stands or
what is next. Before opening a new direction, look it up in the ledgers: a
rejected one looks untried from the roadmap. Rewrite it when an attempt closes, a hold or limit changes, or
the direction does.

Build a well-scoped item directly, with the isolated workspace and branch review
of execspec's step 4. Give an item whose design is settled its own spec, or its
own children (doperpowers:decomposing), when it warrants one, linked from the
roadmap. When an attempt finishes, take the next one that bears on the
objective: the work is done when the root objective is met, not when the current
assignments run out.

When there is more standing parallel work than one agent can own, organize a
team ([orchestrating-teams.md](orchestrating-teams.md)). A composite spec whose
Tracking Map already answers what comes next is the roadmap for its own work; an
open effort beside it links to it.
