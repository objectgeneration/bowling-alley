> Copied from crm (`objectgeneration/crm`, `object_cases/`, commit cc1f004) without its `samples/`; paths below that name `samples/`, `docs/happymade/` or `app/` refer to crm.

# Object Cases — AI-written, human-read domain code, in Python

Object Cases is a way of writing the part of a system that people actually need to understand: the
domain objects, what is true of them, who may do what to them, and the examples that show all
of it at work. **An AI writes it; a human reads it.** Two Python files are at the same time the
spec, the examples, the tests and the implementation:

```
  models.py     the objects: fields, references, parts, invariants, lifecycle, preconditions, rules, actions
  examples.py   the scenarios: given / when / then, each a test
        │
        ├── pytest                     →  every example runs in a fresh World
        └── python -m object_cases serve      →  Object Cases Studio: run and change the program in a browser
```

There is no new language and no compiler. A program is plain Python written with a small
library (`object_cases/entity.py`) whose conventions the runner, the PR spec diff and the Studio read:
dataclasses for objects, decorators for rules and preconditions, a data declaration for the
lifecycle, and functions for examples. Everything Python offers (an IDE, a debugger, statements
in an action, imports) is available, and nothing has to be regenerated.

The shape is taken from how this repository is built ([docs/process.md](../docs/process.md)):
specs with Given/When/Then examples are authoritative, each example is also a test using the
example's literal values, and domain logic lives in classes. Object Cases turns the prose that used
to sit beside the code (the lifecycle table, the access tables, "editable until sent") into
declarations a tool reads, and makes the examples the tests.

The worked example: [samples/sales/models.py](samples/sales/models.py) (the Order aggregate of
`app/sales/models.py`), its examples [samples/sales/examples.py](samples/sales/examples.py)
(twelve scenarios from [docs/happymade/orders.md](../docs/happymade/orders.md)).

What the framework buys its owner, in numbers measured on this codebase: the user-value section of
[docs/event-sourcing-status.html](../docs/event-sourcing-status.html).

**The name.** Object Cases: objects, and the cases (the examples) that specify them. The package
is `object_cases`, the error `ObjectCasesError`, the metamodel `cls.__object_cases__`. The event
and history logs store class and field names, never the package name, so renaming the package
(October 2026, from its former name) touched no store.

## Design

1. **One unit, read as code.** An entity carries its description, fields, invariants, lifecycle,
   preconditions, rules and actions in one class; its examples sit beside it. Nothing restates
   it: a person reads the examples, and a pull request shows what changed in them.
2. **The prose is code.** What a spec says in a sentence is a declaration: a status lifecycle is
   a `Lifecycle` with steps and exits (and is *drawn* as a state diagram); "locked once sent"
   is a guard on `edit`; who may do what is a `@requires` on the acting **user**
   (`@requires(lambda o, user: user.producer == o.producer, "Only the order's producer can send it")`).
   There is no role concept: the User is an ordinary object, and a precondition reads who they
   are. Nothing that governs behaviour is left in a docstring.
3. **Descriptions are mandatory.** Every entity, derived value, rule with parameters and action
   states in a docstring what it is for; `python -m object_cases check` refuses one without. The
   intent is what the human reviews.
4. **Examples are executable.** They use the Given/When/Then of the specs in `docs/`, with
   literal values, and each is a test. A `when` is a user doing something
   (`anja.send(order)`), so the preconditions are tested by the same examples; what the user
   is told is a fact (`then(anja.output("…"))`), and so is that nothing else happened.
5. **References are relations.** A field of another entity's type holds that object
   (`order.producer`, `user.customer == order.customer`), is written as the object it names
   (`producer=Producer(50)`), and is drawn as an arrow. The store keeps its id as
   `producer_id`; that is an implementation detail the reader never meets.
6. **Everything checkable is checked.** An unknown field in an example, a wrong enum value, a
   reference written as a number, an ambiguous nesting, a lifecycle that never reaches a state:
   all errors with a message that says what would be accepted. Python and its tooling catch
   the rest.

## The program in one page

```python
placed, sent, received, invoiced, settled, cancelled = OrderStatus
pending, delivered = DeliveryStatus


class Order(Entity):
    """An order for linen garments. Placed by a Customer, or by a Company user or Producer on
    a Customer's behalf. It may start empty, so it has zero or more lines."""
    customer: Ref[Customer] = parent()
    issue_date: date | None = None
    producer: Ref[Producer] | None = ref(doc="The Producer assigned to make the order; every Order must have one.")
    is_archived: bool = field(False, doc="The stored fact behind a cancelled order; nothing is ever deleted.")
    lines: Part[OrderLine] = part(by="order")
    deliveries: Part[Delivery] = part(by="order")
    invoices: Part[Invoice] = part(by="order")

    @invariant("An Order must have a producer", unless=lambda o: o.is_archived)
    def has_producer(self) -> bool:
        return self.producer is not None

    status = Lifecycle(OrderStatus, start=placed, doc="Computed from the objects the flow creates…", steps=[
        Step(placed, sent, "the Producer marks it Done & Sent", lambda o: len(o.deliveries) > 0),
        Step(sent, received, "HappyMade receives the package", lambda o: any(d.status is delivered for d in o.deliveries)),
        Step(received, invoiced, "HappyMade invoices for what was delivered", lambda o: len(o.invoices) > 0),
        Step(invoiced, settled, "the customer pays the invoice", lambda o: any(i.settled for i in o.invoices)),
    ], exits=[
        Exit(cancelled, "a Company user cancels the order", lambda o: o.is_archived, from_=[placed, sent, received]),
    ])

    create = guard((lambda o, user: o.is_party(user), "Only a party of the order may place it"))
    edit = guard((lambda o, user: o.is_editable, "An order is locked once it is sent"),
                 (lambda o, user: o.is_party(user), "Only a party of the order may change it"))
    archive = guard((lambda o, user: o.status_can_become(cancelled), "An order cannot be cancelled once it is invoiced"),
                    (lambda o, user: o.is_happymade(user), "Only HappyMade cancels an order"))

    def is_party(self, user: User) -> bool:
        """Who may see and change the order: HappyMade, the order's customer and its producer."""
        return self.is_happymade(user) or user.customer == self.customer or user.producer == self.producer

    @derive
    def order_subtotal(self) -> int:
        """The product selling total ex VAT: unit_price × quantity over all lines."""
        return sum((line.unit_price or 0) * line.quantity for line in self.lines)

    @derive
    def is_editable(self) -> bool:
        """Editable only while placed; once a Delivery makes it sent it is locked for everyone."""
        return self.status is placed

    @action
    @requires(lambda o, user: user.producer == o.producer, "Only the order's producer can send it")
    @requires(lambda o, user: o.is_valid, "An empty order cannot be sent")
    def send(self, world: World, user: User, contents: str | None = None, driver_name: str | None = None) -> None:
        """The Producer ships the finished items and marks the order Done & Sent, which creates the Delivery."""
        world.add(Delivery(order=self, contents=contents, driver_name=driver_name))
```

and in `examples.py`:

```python
@example
def producer_marks_the_order_done_and_sends_it(w):
    """The Delivery makes the order sent: it is locked for everyone from here on, but can still
    be cancelled."""
    given(
        Customer(42, name="Design AS")[
            order := Order(10, producer=Producer(50))[
                OrderLine(1, product=Product(1), quantity=1, unit_price=15000)]],
        Producer(50, name="Anja Sy AS")[
            anja := User(201, name="Anja", role="producer")])
    when(anja.send(order, contents="1 Linskjorte", driver_name="Ola"))
    then(
        Order(10, status="sent", is_editable=False, is_cancellable=True)[
            Delivery(1, contents="1 Linskjorte", driver_name="Ola", status="pending")])
    when(anja.edit(OrderLine(1, quantity=2)))
    then(anja.output("An order is locked once it is sent"))
    then(OrderLine(1, quantity=1))
```

## Entities

An entity is a class subclassing `Entity`. It becomes a dataclass; its first argument is the
id, the rest are keywords: `Customer(42, name="Design AS")`. Two entities are equal when they
are of one type and one id. Every field has a default, so a literal names only what matters.

| Declaration | Meaning |
|---|---|
| `name: str \| None = None` | a plain field; `date`, `int`, `bool`, `float`, an `Enum` as its type |
| `reference: str \| None = field(doc="…")` | a plain field with a description |
| `customer: Ref[Customer] = parent()` | the containing reference: the object this one belongs to (composition on the diagram) |
| `producer: Ref[Producer] \| None = ref(doc="…")` | a reference to another entity |
| `lines: Part[OrderLine] = part(by="order")` | the children whose reference `by` points back here, wired by the World, never stored |
| `@invariant("msg", unless=pred)` on a method | must return true whenever the object is stored or changed, else `Refused("msg")` |
| `status = Lifecycle(Enum, start=…, steps=[Step(src, target, doc, when)], exits=[Exit(state, doc, when, from_=[…])])` | a computed state (below) |
| `edit = guard((pred, "msg"), …)` (also `create`, `archive`) | the preconditions of that operation, checked in order; `pred(obj, user)` |
| `@derive` on a method | a value computed from the object's own state and parts, read as a property |
| a method | a rule; one with parameters (`is_party(user)`, `unread_for(reader, last_read)`) is called with them |
| `@action` + `@requires(pred, "msg")` on `def name(self, world, user, *params)` | an operation an actor does; the requires are checked top to bottom, then the body runs |

A reference holds the related object under its name (`order.producer`) and the store keeps the
id under `<name>_id` (`order.producer_id`); the World sets the object after every change, or a
stub carrying the id when the object is not in the world, so `user.producer == order.producer`
always reads as a comparison of objects. A value is coerced to its field's type: an enum member
from its name (`role="producer"`), a `date` from ISO text.

Docstrings are the descriptions the Studio and the PR spec diff show. A line `See: docs/…` in one
becomes a reference. An enum member's description is the comment after it.

### Lifecycle

A `Lifecycle` is a class attribute read as a value (`order.status`); nothing sets it. It is
walked from `start` through the steps whose condition holds, in order; then an exit is taken if
its condition holds from the state reached. `order.status_can_become(x)` asks whether one
transition reaches `x` from the current state (the cancel window: `status_can_become(cancelled)`);
`order.stage` is the state before any exit (what a cancelled order was cancelled at). Every
member of the enum must be `start`, a step's target or an exit, else the class is refused: a
state no object can produce is not a state. The Studio
shows the current state and the states it can become.

### Who may do what

Operations are done by a **user**, the entity of the `user` parameter of the actions (`user:
User`). A precondition is a predicate over the object and that user, with the message a
refusal carries:

```python
create = guard((lambda line, user: line.order.is_party(user), "Only a party of the order may add a line"))
```

```python
@action
@requires(lambda d, user: d.order.is_happymade(user), "Only HappyMade receives a delivery")
@requires(lambda d, user: d.status is pending, "The delivery has already been received")
def mark_received(self, world: World, user: User) -> None:
```

The World applies them: `world.create(user, obj)`, `world.edit(user, obj, **changes)`,
`world.archive(user, obj)`; an action is called as `order.send(world, user, contents="…")`. The
Studio shows a *who may* grid of
every User in the world against every operation, found by trying each on a copy.

## Examples

An example is a function decorated with `@example`: its name is the title
(`def only_the_orders_producer_sends_it(w)` reads "Only the orders producer sends it"), its
docstring the prose. `@example(of=Order)` names the object it
belongs to, when that is not the one its first operation acts on. The function receives the
World it runs in and says three things:

| | |
|---|---|
| `given(obj, …)` | stores the objects. An object written under another, `Customer(42)[Order(10), User(101)]`, gets the reference its type implies: its parent reference when that is of the outer type, else the one reference of that type. No such reference, two of them, or a contradicting explicit one is an error. `anja := User(201, …)` names an object: after `given`, the name *is* the live object, so `anja.send(order)` and `order.unread_for(anja, 1)` read as they are written. |
| `when(anja.send(order, contents="…"))` | an actor does an operation: one of the object's actions, or `create(Order(11, …))`, `edit(Order(10, reference="x"))`, `archive(Order(10))`. `when(Order(11, customer=Customer(42)))` stores or changes an object with nobody acting. |
| `then(obj, …)` | facts about the objects as they are now: fields, references, derived values and the lifecycle state, nested like a given. Only the objects that changed need stating. |
| `then(anja.output("An order is locked once it is sent"))` | what the actor was told: the input before it was refused with exactly that message, to that actor, and **nothing changed** (the run checks the world is as it was before the input). A refused input that no `then(actor.output(…))` states fails the example. |
| `then(order.unread_for(erik, None) == 1)` | an expression that must hold, for rules with arguments; a failing `==` reports the actual value (`order.unread_for(erik, None) is 0, not 1`). |

Every example registers itself; `pytest` collects them (`tests/test_object_cases_examples.py`) and the Studio replays them step by step.

## The runtime log

A World logs every input it receives (`world.log`): who did what to which object with which
values, and whether it was done or refused with which message. System-level stores and
changes (a given) are logged too, with no actor. The log is the persistence of inputs rather
than of object changes: `world.save(path)` writes it as JSON lines and
`World.load(path, models)` rebuilds the world by replaying it, each input doing what it did
(an input logged as refused must refuse again, else `ReplayError`); `World.replay(entries,
models, start=world)` replays from a world that already holds the given and skips it.

A log is also an example in waiting. `python -m object_cases serve models.py --log run.jsonl` loads
it as the Studio's transcript (`given(...)` and `when(...)` lines, the output of each refused
input stated), marked ⎘, so what happened at runtime can be stepped through, pinned, changed
from current to desired behaviour and saved as an example: a bug report that is a test. The
*Download log* button writes the live session's inputs the same way.

A running CRM system loads the same way. Its event store holds object changes, not inputs,
so the history is first read back into inputs (`domain/history.py`, below) and written as a
log:

```bash
.venv/bin/python -m app.admin export > crm.events.json                 # the system's history
.venv/bin/python -m domain.history crm.events.json --out history.jsonl   # replayed, inferred, logged
.venv/bin/python -m object_cases serve domain/sales/models/ --log history.jsonl
```

A session on
one package's `models.py` holds the whole domain's objects (the log names every entity by its
package), so stepping through a sales order shows the rolls it drew and the users who acted.

## Studio: run and change the program in a browser

```bash
.venv/bin/python -m object_cases serve object_cases/samples/sales/models.py        # then open http://127.0.0.1:8765/
```

Object Cases Studio is the working surface for a program: a person runs it and writes its examples by
clicking, and what they do is saved into `examples.py`, which stays the one source of the
scenarios, the spec's examples and the tests.

![Object Cases Studio: the source on the left; on the right the world, the object diagram after the
invoice step with the changed Order amber and the created Invoice green, and Order 10's
lifecycle at "invoiced"](../docs/images/object-cases-studio.png) It is one self-contained page (`object_cases/studio.html`, plain
JavaScript and inline SVG, no CDN, the rule `docs/diagrams.md` sets) over a small JSON API
(`object_cases/studio.py`) and an interpreter session (`object_cases/interpreter.py`), standard library only.

| Pane | What it shows | What you do |
|---|---|---|
| **Source** | `models.py` (each file of a `models/` package) or `examples.py`; an error with its file and line | edit and *Save* |
| **Examples** | every example with a green/red dot (they run when the program loads) | *Run all*; *Replay* one step by step; *Continue from* one to carry on where it ends |
| **World** | the objects that exist, as a containment tree, each with its lifecycle state | *New object…* (by nobody, or by one of the users in the world); click one to select it; *Reset* / *Reset to given* |
| **Objects** | the **object diagram after the selected step**: one box per object with its set fields, lifecycle state and the derived values the step changed; composition arrows from a parent to its children, dashed arrows for other references; objects the step created are green, changed ones amber, changed values bold | click a transcript line (or a line of a replayed example) to see the world as it was after that step; *Pin changes of this step* pins the created and changed objects with their changed values as then-objects |
| **Selected object** | its lifecycle as a state diagram (current state filled, next states dashed), a *who may* grid of every User in the world × operation, its fields, derived values and rule results | click an enabled operation to run it as that user (a form asks for the action's parameters or the fields to edit); *pin* a value to make it a fact |
| **Transcript** | every step taken, numbered and marked given / when / then, with refusals, check results and how many objects it changed; steps loaded from a runtime log carry ⎘ | type a step in the command box, as an example would say it (`User(201).send(Order(10), contents="…")`; a fact as `then Order(10, status="sent")`, `then User(201).output("…")` or `then order.is_valid == True`); give a title and *Save as example*; *Download log* for the inputs as JSON lines |

A step is a Python expression evaluated in the examples module, so what happens on the page is
what an example does. The *who may* grid is computed by trying each operation, as each user, on
a copy of the world: a disabled button carries the refusal as its tooltip, which is the
preconditions and the lifecycle shown as behaviour.

**Saving an example.** The transcript is grouped the way an example is written: the objects
built before anything happens are the `given`, each operation is a `when`, a refused one is
followed by `then(actor.output("…"))` (pinned, or written for you), and pinned facts are the
`then`. The function is written **nested**: each object goes under the object its reference
points to when that one is in the same group, and the facts pinned about one object merge
into one then-object. *Save as example* appends it to `examples.py` under a function named
from the title, reloads and runs it. Saving needs at least one pinned fact.

**A live World in the Python interpreter.** The Studio builds its own world from a program; to see
a `World` you are changing by hand in a plain `python` REPL, `watch(world)` opens the Studio's
object diagram on that world and redraws it as it changes:

```python
>>> from object_cases import watch
>>> watcher = watch(world)          # opens a browser tab with the object diagram (prints the URL when none opens)
>>> world.create(admin, Order(...)) # the diagram redraws within a second; the new Order is green
>>> watcher.stop()
```

The page polls every 500 ms; the server (`object_cases/watch.py`, a background thread) answers
with a fresh snapshot of the world, so the World needs no change and every way of mutating it is
seen: objects created since the last change are green, changed objects and values amber. The
diagram is the Studio's (`object_cases/diagram.js`, inlined into both pages).

**Working with the AI.** The server watches both files: when one changes on disk (Claude Code
editing a rule, a guard message, an example), the session reloads, replays the transcript and
the page re-renders within two seconds. So the loop is: the person clicks and sees; the AI
changes the Python; the person sees the effect on the same world at once. An error keeps the
last good program running and shows the error at its line.

## Commands

```bash
.venv/bin/python -m object_cases check object_cases/samples/sales/models.py       # undocumented things, failing examples
.venv/bin/python -m object_cases json object_cases/samples/sales/models.py        # the metamodel, as JSON
.venv/bin/python -m object_cases serve object_cases/samples/sales/models.py       # Object Cases Studio (above)
.venv/bin/pytest tests/test_object_cases_examples.py                        # the examples, as tests
.venv/bin/pytest tests/test_object_cases.py tests/test_object_cases_studio.py      # the library and the Studio
scripts/spec-diff.sh origin/master                                  # what a branch changes in the spec
.venv/bin/pytest tests/test_history_equivalence.py                   # the stored history replayed on the domain
```

A program may also be a `models/` package of files, one per aggregate (`domain/sales/models/`:
`order.py`, `documents.py`), whose `__init__.py` holds the program's description and imports
each file in definition order (`from .order import *`). It is one program to every command: its
entities are those of all its files, and the Studio edits each file in turn. A file imports what
it calls from a file before it at the top, and from a file after it at the end, once its own
classes are defined; annotations need no import (they resolve by name).

The examples module is `examples.py` beside a `models.py` or `models/` (else `<stem>_examples.py`), or
`--examples`. It imports the models relatively (`from .models import *`), which works both
under pytest and in the Studio. A program that lies in a package (`domain/production/models/`)
is loaded under its own name (`domain.production.models`) by `check`, `json` and the
Studio, so what other packages refer to by name (a Customer's invoices, a roll's producer
invoice) is the program loaded; a file on its own gets a private package of its own.

### Errors a reviewer will see

| Error | Why it is an error |
|---|---|
| `Order has no description (a docstring)` (`object_cases check`) | the intent is what the human reviews |
| `Order has no field, derive or lifecycle 'due_date'` | examples may not introduce fields: the bdd skill's consistency rule, enforced |
| `a Customer is expected for Order.customer, written as Customer(<id>) (or None)` | a reference is an object, never a number |
| `User.role must be one of admin, user, customer, producer, not 'nope'` | a value of the wrong enum |
| `Order.status: OrderStatus.confirmed is never reached (no step or exit leads to it)` | every state the enum names is a state the flow can produce |
| `Product has no reference to Customer, so it cannot be nested under one` / `Transfer refers to Producer as source and target: write the reference` | nesting implies exactly one reference |
| `Order(10) is nested under Customer(42) but says customer = Customer(43)` | a nesting and an explicit reference must agree |
| `Order has no action 'fly'`, `Producer is not the actor (User is)` | examples name real operations and real actors |
| `User(201) was told 'Nothing to send', not 'An empty order cannot be sent'` / `nothing was output to User(201)` | what an actor is told is asserted word for word, to the one who tried |
| `refused: An empty order cannot be sent, stated by no then(User(201).output(…))` | a refusal is a fact the example must state |

## History: replaying the event store

The domain of this app is being rewritten on Object Cases, package by package, under
[`domain/`](../domain/) (`parties`, `auth`, `sales`, `materials`, `production` and
`notifications`; the registry is `domain/__init__.py`), and CI posts what each pull request changes in its programs (`scripts/spec-diff.sh`). Every write and read now goes through it in the
production World (`app/domain_store.py`), built from the stored facts at startup; the old
`app/*/models.py` are table shapes only. Beside each unit of work's facts the World records its
actions (docs/plans/event-sourcing.md), and a replay proves they explain them:

- **History** ([history.py](history.py)): a stored fact (one event per changed object: create,
  update or delete) applied as a given, with no rule run (`default_input`, `apply`). The
  domain's table mapping and key translation (`company` → `company_id`) are in
  [`domain/history.py`](../domain/history.py) (`DomainRules`).
- **Compare** ([compare.py](compare.py)): every object of the store against the World, field by
  field, references by id, plus the computed values the domain names (`status`,
  `is_editable`, `billable_subtotal`, …).
- **The determinism check** (`replay_actions`, `tests/test_determinism.py`): the actions,
  replayed in order on a fresh World with the facts no action caused as givens, must reproduce
  every fact, on the four flows of the specs and on the newest production export
  (`python -m domain.history <export> --check`, `scripts/replay-production.sh`). The history
  also loads into a Studio session as its transcript (`history_log`, `python -m domain.history`):
  each action a `when`, every other fact a `given`, so a production log is an example in waiting.

## Across packages

A domain of several packages keeps each aggregate's objects together, and three conventions
let the packages refer to one another without import cycles:

- **A name resolves by package.** A part or reference written as a name (`invoices:
  Part[Invoice]`, `model: Ref[Model] | None`) finds the entity in the owner's own top-level
  package first, then any loaded; so the parties package can name the documents the sales
  package defines, and a sample program's `Invoice` never shadows the domain's.
- **An action lives with what it creates.** `@action(on=Producer)` above a module-level
  function makes it an action of a class defined elsewhere, and `@extend(Producer)` does
  the same for a rule or a `@derive`. The production package owns `invoice_order`, which
  creates a ProducerInvoice under a Producer, and the spec diff names it as *Producer (defined
  here)* of production; the parties program holds the Producer's own rules only.
- **An argument is the object in the world.** An action given a stub (`order=Order(10)`)
  gets the live Order, lists of them likewise, so a body reads fields and compares objects
  without resolving them first.

## The metamodel

What a program declares is held as objects ([metamodel.py](metamodel.py)), one `EntityModel`
per entity class under `cls.__object_cases__`, built when the class is defined:

| `EntityModel` | holds |
|---|---|
| `fields`, `refs`, `parts` | `FieldDecl`, `RefDecl`, `PartDecl` (a ref's or part's `target_model` is the other `EntityModel`) |
| `derives`, `invariants` | `Derive` (a `property`), `Invariant` |
| `guards`, `actions` | `Guard`, `Action`, each with its `requires`: a list of `Requirement` (predicate, message, `since`) |
| `lifecycle` | `Lifecycle` with its `Step`s and `Exit`s |
| `stored`, `derived`, `extended` | what the dataclass stores; what an example may state; what other modules added |

A decorator returns the object it declares, and the object stays attached to its Python:
`Order.send` *is* the `Action` (called through an order it is the method; `.fn` is its body
without the preconditions), and `order.has_producer()` still reads the invariant. `MODEL` holds
every entity loaded, by name and per top-level package. `to_dict()` serialises the model to
JSON; that is what the Studio and the PR spec diff read (`describe.py` names it for the Studio), and
`python -m object_cases json` prints it.

## What Object Cases does not do (on purpose)

- **No new syntax.** Rules are Python; the library adds conventions, not a language. What
  Python already checks (names, types with pyright) Object Cases does not check again.
- **No roles.** Who may act is a precondition on the User object's own fields, so there is no
  second vocabulary to keep in step with the first. A permission matrix, if a host needs one,
  is a view to derive, not a thing to declare.
- **No generated code.** The Python is the implementation; nothing is written from it.
- **No storage of its own.** The World is an in-memory store for the examples and the Studio.
  A host application gives the same classes to its own storage: the ids are there as
  `<name>_id` fields and the parts as declarations.

## Mapping onto this codebase

[samples/sales/models.py](samples/sales/models.py) ports the heart of `app/sales/models.py`:
the `Order` aggregate with its lines, deliveries, messages and invoices, the computed `status`
as a lifecycle, the edit and cancel windows and who may do what as preconditions on the `User`
(mirroring `app/auth/models.py`), the billable subtotal and margin, and the actions `send`,
`mark_received`, `invoice` and `settle`, with twelve examples from
[docs/happymade/orders.md](../docs/happymade/orders.md). `tests/test_object_cases_vs_app.py` holds
the two side by side: on every state the order flow can produce, every rule reads the same.
The classes mirror the hand-written ones (`part()` ≈ `aggregate_parts`, `Refused` ≈ the
`ValueError` of `check_invariants`, guards and `@requires` ≈ `require_permission` plus the
ownership checks in the route resolvers), so adopting Object Cases for a module means writing it on
the library and pointing the routes and the store at the classes. What stays as it is:
`bell_events` (procedural, and fine as a rule method), storage, routes, Fiken sync.

## Layout

```
object_cases/
  README.md          this file: the conventions
  entity.py          Entity, parent, ref, part, field and the decorators derive, invariant, requires, action, extend, guard
  metamodel.py       what the decorators declare, as objects: EntityModel (cls.__object_cases__), Action, Requirement, Invariant, Guard, Lifecycle, …; MODEL; to_dict
  source.py          a program's Python as text: docstrings, lambda and body source, enum comments, type names
  runtime.py         World: the in-memory store that wires references and parts, applies the guards, logs and replays inputs
  log.py             the runtime log: entries, JSON lines, a log as example lines
  examples.py        example, given, when, then; the registry; the runner (steps, outputs, snapshots, diffs)
  describe.py        the metamodel's JSON, named for the Studio
  interpreter.py     the Studio session: steps, replay, dry runs, save as example
  studio.py          the Studio server (stdlib http.server + JSON API)
  studio.html        the Studio page (self-contained, plain JS + SVG)
  diagram.js         the object diagram, inlined into studio.html and watch.html when served
  watch.py           watch(world): the object diagram of a live World, served from a background thread
  watch.html         its page: polls the snapshot, redraws when it changed
  cli.py             python -m object_cases check | json | serve
  history.py         the old store's events as transactions, inferred inputs, replay, example lines
  compare.py         the old store against a World, object by object, after every step
  samples/sales/
    models.py        the Order aggregate, ported (the library's own fixture)
    examples.py      its twelve examples
domain/              the app's domain on Object Cases: base.py (Audited), money.py, parties/, auth/, sales/ (the order flow and its Fiken documents), production/ (Model, ProducerInvoice and the Producer's actions that create them), materials/ (RawMaterial); each models.py (a models/ package of one file per aggregate for parties, sales and production) + examples.py; history.py
scripts/spec_diff.py         a PR's spec changes, read from the programs of the base and the PR
tests/test_object_cases.py          the library, the runner, describe, the drift guard
tests/test_object_cases_examples.py every example of every program, as tests
tests/test_object_cases_studio.py   the Studio session and its API
tests/test_object_cases_watch.py    watch(world): the watcher, its server, the page redrawing
tests/test_object_cases_metamodel.py  the metamodel: cls.__object_cases__, the rule objects, the JSON
tests/test_determinism.py    the recorded actions reproduce their facts
tests/test_spec_diff.py      the PR spec diff
```
