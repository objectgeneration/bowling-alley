class ObjectCasesError(Exception):
    """A problem Object Cases found in a program or an example, with the source position when it has
    one so a reader can go there.

    Every check Object Cases makes (a missing description, an unknown field in an example, an
    ambiguous nesting, an unreachable lifecycle state) raises this; the message is the whole
    conversation with the reviewer, so it names what was found and what would be accepted."""

    def __init__(self, message: str, line: int | None = None, filename: str | None = None):
        self.message = message
        self.line = line
        self.filename = filename
        where = f"{filename or '<object_cases>'}:{line}: " if line is not None else ""
        super().__init__(f"{where}{message}")


class Refused(ValueError):
    """An invariant or a precondition said no. The message is the one written in the program,
    so an example can assert it word for word. ``since``: the date the rule entered the code
    (``"2026-08-16"``), when the rule says; a replay of older history absorbs what it refuses."""

    def __init__(self, message: str = "", since: str | None = None) -> None:
        super().__init__(message)
        self.since = since
