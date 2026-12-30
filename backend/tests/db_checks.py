"""Assertions about what the *database* itself refuses (as opposed to the service layer)."""
from contextlib import contextmanager

import pytest
from sqlalchemy.exc import IntegrityError, OperationalError

MYSQL_CHECK_VIOLATED = 3819  # ER_CHECK_CONSTRAINT_VIOLATED


@contextmanager
def check_violation():
    """The block must make the database reject a row that breaks a CHECK constraint.

    SQLite and PostgreSQL report that as ``IntegrityError``; MySQL 8 enforces CHECK too but its driver (PyMySQL)
    raises ``OperationalError`` with error 3819. Both are a genuine constraint refusal, nothing else is accepted
    (a different OperationalError, e.g. a lost connection, still fails the test) and *not* raising fails the test.
    """
    try:
        yield
    except IntegrityError:
        return
    except OperationalError as e:
        if getattr(e.orig, "args", (None,))[0] != MYSQL_CHECK_VIOLATED:
            raise
        return
    pytest.fail("the database accepted a row that violates a CHECK constraint")
