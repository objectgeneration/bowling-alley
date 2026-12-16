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
        └── pytest                     →  every example runs in a fresh World
```

There is no new language and no compiler. A program is plain Python written with a small
library (`object_cases/entity.py`) whose conventions the runner and the metamodel read:
dataclasses for objects, decorators for rules and preconditions, a data declaration for the
lifecycle, and functions for examples. Everything Python offers (an IDE, a debugger, statements
in an action, imports) is available, and nothing has to be regenerated.

The shape is taken from how this repository is built ([docs/process.md](../docs/process.md)):
specs with Given/When/Then examples are authoritative, each example is also a test using the
example's literal values, and domain logic lives in classes. Object Cases turns the prose that used
to sit beside the code (the lifecycle table, the access tables, "editable until sent") into
declarations a tool reads, and makes the examples the tests.

The worked examples here are this repo's `domain/<package>/models.py` and `examples.py`; the
Order snippets below are crm's.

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

Docstrings are the descriptions the metamodel carries. A line `See: docs/…` in one
becomes a reference. An enum member's description is the comment after it.

### Lifecycle

A `Lifecycle` is a class attribute read as a value (`order.status`); nothing sets it. It is
walked from `start` through the steps whose condition holds, in order; then an exit is taken if
its condition holds from the state reached. `order.status_can_become(x)` asks whether one
transition reaches `x` from the current state (the cancel window: `status_can_become(cancelled)`);
`order.stage` is the state before any exit (what a cancelled order was cancelled at). Every
member of the enum must be `start`, a step's target or an exit, else the class is refused: a
state no object can produce is not a state.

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
`world.archive(user, obj)`; an action is called as `order.send(world, user, contents="…")`.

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

Every example registers itself; `pytest` collects them (`tests/test_object_cases_examples.py`).

## The runtime log

A World logs every input it receives (`world.log`): who did what to which object with which
values, and whether it was done or refused with which message. System-level stores and
changes (a given) are logged too, with no actor. The log is the persistence of inputs rather
than of object changes: `world.save(path)` writes it as JSON lines and
`World.load(path, models)` rebuilds the world by replaying it, each input doing what it did
(an input logged as refused must refuse again, else `ReplayError`); `World.replay(entries,
models, start=world)` replays from a world that already holds the given and skips it.

## Commands

```bash
python -m object_cases check domain/scoring/models.py    # undocumented things, failing examples
python -m object_cases json domain/scoring/models.py     # the metamodel, as JSON
python -m pytest tests/test_object_cases_examples.py     # the examples, as tests
```

A program may also be a `models/` package of files, one per aggregate (`domain/sales/models/`:
`order.py`, `documents.py`), whose `__init__.py` holds the program's description and imports
each file in definition order (`from .order import *`). It is one program to every command: its
entities are those of all its files. A file imports what
it calls from a file before it at the top, and from a file after it at the end, once its own
classes are defined; annotations need no import (they resolve by name).

The examples module is `examples.py` beside a `models.py` or `models/` (else `<stem>_examples.py`), or
`--examples`. It imports the models relatively (`from .models import *`), which works
under pytest. A program that lies in a package (`domain/production/models/`)
is loaded under its own name (`domain.production.models`) by `check` and `json`, so what other packages refer to by name (a Customer's invoices, a roll's producer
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
JSON; `python -m object_cases json` prints it.

## What Object Cases does not do (on purpose)

- **No new syntax.** Rules are Python; the library adds conventions, not a language. What
  Python already checks (names, types with pyright) Object Cases does not check again.
- **No roles.** Who may act is a precondition on the User object's own fields, so there is no
  second vocabulary to keep in step with the first. A permission matrix, if a host needs one,
  is a view to derive, not a thing to declare.
- **No generated code.** The Python is the implementation; nothing is written from it.
- **No storage of its own.** The World is an in-memory store for the examples.
  A host application gives the same classes to its own storage: the ids are there as
  `<name>_id` fields and the parts as declarations.

## Layout

```
object_cases/
  README.md          this file: the conventions
  entity.py          Entity, parent, ref, part, field and the decorators derive, invariant, requires, action, extend, guard
  metamodel.py       what the decorators declare, as objects: EntityModel (cls.__object_cases__), Action, Requirement, Invariant, Guard, Lifecycle, …; MODEL; to_dict
  source.py          a program's Python as text: docstrings, lambda and body source, enum comments, type names
  runtime.py         World: the in-memory store that wires references and parts, applies the guards, logs and replays inputs
  log.py             the runtime log: entries, JSON lines
  examples.py        example, given, when, then; the registry; the runner (steps, outputs, snapshots, diffs)
  errors.py          ObjectCasesError, Refused
  cli.py             python -m object_cases check | json; loads a program
domain/              the app's domain on Object Cases: alley/, scoring/, visits/, each models.py + examples.py
tests/test_object_cases_examples.py every example of every program, as tests
```
