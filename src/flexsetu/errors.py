"""Domain errors contain safe messages, never SQL or connection details."""


class Conflict(ValueError):
    """The request conflicts with a version, capacity or prior request."""


class NotFound(ValueError):
    """A requested domain record does not exist."""


class InvalidReservation(ValueError):
    """A stock hold is incompatible with the order or inventory."""


class MigrationError(RuntimeError):
    """The migration ledger and packaged migrations do not agree."""
