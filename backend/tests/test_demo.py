from sqlalchemy import func, select

from backroom.demo.load import main
from backroom.models import Agent, Ticket, User
from backroom.models.itil import Change, Problem


def test_demo_loads_once_into_an_empty_database(db, capsys):
    assert main(["--days", "14"]) == 0
    assert db.scalar(select(func.count()).select_from(User)) == 13
    assert db.scalar(select(func.count()).select_from(Ticket)) > 40
    assert db.scalar(select(func.count()).select_from(Problem)) == 2
    assert db.scalar(select(func.count()).select_from(Change)) == 6
    assert db.scalar(select(func.count()).select_from(Agent)) > 10
    # the demo admin is fictional and signs in with the documented password
    assert db.scalar(select(User.name).where(User.email == "andrea@tycjdev.example")) == "Andrea Lim"
    # a second run changes nothing
    assert main([]) == 1
    assert "already has people" in capsys.readouterr().out
