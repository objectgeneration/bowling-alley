---
name: object-cases-example
description: Write or edit an Object Cases example — a Given/When/Then scenario as code on the project's real domain classes, which is also a test and the source of its drawing. Use when asked to add an example, document a behaviour, turn a bug report or an exported log into a test, or when a change alters behaviour (every behaviour change starts as a red example).
user_invocable: true
---

# Write an Object Cases example

An example is code in the project's examples directory (`src/examples/*.examples.ts`,
`domain/<pkg>/examples.py`), written with the project's own Object Cases steps. Read the project's
description of its steps first (gloser: `spec/bdd.md § Examples as code`; crm:
`tenet/README.md § Examples`). The principles are `tenets.md` in the Object Cases repository.

## Before writing

1. **Check the words of the request against the words the domain uses.** A term with more than
   one meaning in the app ("repeat", "level", "mastered") is a question, not a guess. One
   question costs a minute; the wrong example costs the round.
2. **Find the rule's home.** Which spec section states the rule, and which existing examples state
   its cases. Edit the nearest example (an extra `when`/`then` step) before adding a new one; a
   new example is for a new case, not a restatement (tenet 12).
3. **Decide what is stored and what is derived.** Only stored state can be given. If the
   scenario is "the trial has expired", give the trial start and move to the day after; do not
   give a flag.

## Writing it

- **Title** is a sentence someone can scan: what holds, not what the test does
  (`A word mastered on day 4 is not reviewed before day 11`, `Only the order's producer sends it`).
- **Given** only what is persisted, using the domain classes by name. Use the project's notation
  for history if it has one. Leave defaults unstated so the example names only what matters.
- **When** is what an actor does or time passing, through the mechanism the app uses. Do not
  reach around the queue, the guards or the lifecycle; if the app refuses the action, the example
  states the refusal as a fact (`then(anja.output("…"))`).
- **Then** states facts off the real objects: field names the class has, `not(value)` for what
  must not hold. State only what changed. Lists compare in any order unless the example is about
  order.
- **Stepped form**: one given, then alternating when / then, each then followed by at most one
  `note` of one sentence saying why the case matters. A merged example that would draw as ten
  frames is two examples.
- **No derived values in a given, no assertion code in a then, no prose copy anywhere.**

## Run it red

Run the example alone. It must fail on the fact that is new, and the failure must name the object
and the actual value. If it passes, the example states nothing new — either the behaviour already
holds (then the request was a misunderstanding; say so) or the then is wrong. If the framework
refuses it (unknown field, derived value given, word not in the queue), the message names what
would be accepted: fix the example, not the framework, unless the framework lacks something the
domain has — then extend the framework in the same change.

## Draw it and show it

Draw the examples the change touches (here: `python -m object_cases frames domain/*/examples.py
--base origin/main`, or `--only 'title|title'`; gloser: `EXAMPLES='title|title' npm run frames`; crm:
`python -m tenet markdown --full`). Publish the page as a private artifact and give the
reader the link with one sentence per example on what changes. The drawing is the proposal: yellow
is what the example states, red what the app does today. Wait for a go before implementing unless
told to proceed.

## From a log or a bug report

An exported log is an example in waiting: gloser `LOG=<file>.json npm run log-example`, crm the
log written as example lines (`tenet/log.py`), pasted into `examples.py`. The generated steps
replay what happened; pin the thens to what *should* have held, run red, and proceed as above.

## Then implement

Make the example green in the domain layer, run the whole suite, re-draw the same examples (now
green) for the PR's **Behaviour changes** section. Remove any unit test that now restates a fact the
example states; keep the ones that pin what the implementation adds.
