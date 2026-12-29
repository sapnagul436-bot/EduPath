"""Seed safety. Kept apart from test_seed_demo.py, whose module-scoped fixture owns its database for the whole file."""
import pytest

from app.extensions import db
from app.seed_demo import seed_demo


def test_refuses_to_load_into_a_database_that_already_has_real_data(app):
    from app.models import University as U
    db.session.add(U(name="Real University", short_name="REAL", country="Pakistan", city="X"))
    db.session.commit()
    with pytest.raises(RuntimeError, match="not empty"):
        seed_demo()
    assert U.query.count() == 1


def test_seed_demo_never_touches_existing_rows(app):
    """A refused run changes nothing, not even the roles and categories already there."""
    from app.models import University, User
    before = (University.query.count(), User.query.count())
    db.session.add(University(name="Real University", short_name="REAL", country="Pakistan", city="X"))
    db.session.commit()
    with pytest.raises(RuntimeError):
        seed_demo()
    assert (University.query.count(), User.query.count()) == (before[0] + 1, before[1])
