---
name: object-cases-behaviour-change
description: Run a behaviour change through the Object Cases loop — red example first, drawn and shown for a go, implemented, then drawn again as the pull request's Behaviour changes section. Use for any request that changes what the app does, and when writing a PR description for a branch that touches examples.
user_invocable: true
---

# A behaviour change, shown twice

The reader controls behaviour at two points and looks at a drawing at both (tenet 10). This skill
is the loop; `object-cases-example` is how one example is written.

## 1. Spec first

Read the spec sections the change touches. Update the spec prose to state the new rule once, in
the section that owns it (tenet 12). If a word in the request is ambiguous in this app, ask now.

## 2. Red examples

Write or edit the examples (`object-cases-example`). Run them: red on the new fact, with a failure that
names the object and the actual value. Nothing else is implemented yet.

## 3. Draw and propose

Draw exactly the examples the change touches, stepped through their whens (here:
`python -m object_cases frames domain/*/examples.py --base origin/main`, which picks the examples
whose source differs from the base branch, or `--only 'title|title'`, into `frames/`; gloser: `npm
run frames`, or `EXAMPLES='…'`). Publish the HTML as a private artifact. Reply with the link and one sentence
per example on what changes. Do not paste prose or source for the reader; they read the
drawing.

**Wait for a go**, unless the user already said to proceed without stopping.

## 4. Implement

Domain layer first, until the examples are green; then the full suite, typecheck, lint. Delete
unit tests that now restate a fact an example states. Touch only what the change needs.

## 5. Draw again, for the PR

Run the drawing command again from the passing examples with no filter, so it picks exactly the
examples the branch added or edited and names any removed (here: the same command with `--artifact <url>`; gloser: `ARTIFACT=<url>
npm run frames`, so the text links the page). Republish to the same artifact URL.

## 6. The pull request

Every PR description has a **Behaviour changes** section:

- the generated text file (here and gloser: `frames/behaviour-changes.md`) pasted as it is, at the top of
  the body — an alert naming the examples added, edited and removed with the artifact link, then
  per example the given and each when with a `diff` block of only what it changed — with one
  sentence under each title on why, and for each removed example the example that still states
  each of its facts;
- or, when the branch touches no example, the line `Behaviour changes: none` — it is a refactor,
  a UI change or content, and the reader can skip it.

The commit that adds or edits an example carries the same text in its message, under a
`Behaviour changes:` line (here and gloser: `frames/behaviour-changes.txt`), after the summary and before
the trailers.

A PR that changes behaviour without changing an example is missing one: go back to step 2.

## What cannot be seen in the drawing

Layout, spacing, what a screen looks like: the examples do not reach it. Leave a verification
issue for a run on a real device or browser (gloser `spec/verify/`, crm `docs/test/verify-*.md`)
and say in the report that it is unverified.
