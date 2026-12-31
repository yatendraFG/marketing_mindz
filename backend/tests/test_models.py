from datetime import UTC, datetime, timedelta, timezone

import pytest
from alembic import command
from sqlalchemy import delete, inspect, select, text
from sqlalchemy.exc import IntegrityError, OperationalError, StatementError
from sqlalchemy.orm import Session
from sqlalchemy.orm.exc import StaleDataError

from app.models import (
    Base,
    BrandGuidelines,
    BusinessProfile,
    Company,
    CompanyStatus,
    Membership,
    Objective,
    Role,
    User,
)
from app.tenancy import CompanySession
from tests.conftest import migrate


def add_user(db, email="admin@example.com", **values):
    user = User(email=email, full_name="Test User", password_hash="x", **values)
    db.add(user)
    db.flush()
    return user


def add_company(db, name="Test Company"):
    company = Company(name=name)
    db.add(company)
    db.flush()
    return company


def test_migrations_create_every_table_exactly_as_in_the_models(test_engine):
    with test_engine.connect() as connection:
        tables = set(inspect(connection).get_table_names())
        assert tables == set(Base.metadata.tables) | {"alembic_version"}
        # Fails if the migrations and models.py have drifted apart.
        migrate(connection, command.check)


def test_new_records_get_safe_defaults(db):
    company, user = add_company(db), add_user(db)
    db.expire_all()

    assert company.status is CompanyStatus.ACTIVE
    assert user.is_super_admin is False


def test_the_same_email_cannot_register_twice_even_in_capitals(db):
    add_user(db, "someone@example.com")
    with pytest.raises(IntegrityError):
        add_user(db, "SomeOne@Example.com")


def test_a_user_cannot_join_a_second_company(db):
    user = add_user(db)
    first, second = add_company(db, "First"), add_company(db, "Second")
    db.add(Membership(company_id=first.id, user_id=user.id, role=Role.VIEWER))
    db.flush()

    db.add(Membership(company_id=second.id, user_id=user.id, role=Role.VIEWER))
    with pytest.raises(IntegrityError):
        db.flush()


def test_the_database_itself_rejects_an_unknown_role(db):
    user, company = add_user(db), add_company(db)
    with pytest.raises((IntegrityError, OperationalError), match="ck_memberships_role"):
        db.execute(
            text(
                "INSERT INTO memberships (company_id, user_id, role, created_at)"
                " VALUES (:company, :user, 'owner', NOW())"
            ),
            {"company": company.id, "user": user.id},
        )


def test_a_company_with_members_cannot_be_deleted_by_accident(db):
    user, company = add_user(db), add_company(db)
    db.add(Membership(company_id=company.id, user_id=user.id, role=Role.VIEWER))
    db.flush()

    db.delete(company)
    with pytest.raises(IntegrityError):
        db.flush()


def test_times_are_stored_in_utc(db):
    india = timezone(timedelta(hours=5, minutes=30))
    user = add_user(db, created_at=datetime(2026, 1, 1, 5, 30, tzinfo=india))
    db.expire_all()

    assert user.created_at == datetime(2026, 1, 1, tzinfo=UTC)
    stored = db.execute(text("SELECT created_at FROM users")).scalar_one()
    assert stored == datetime(2026, 1, 1)


def test_times_without_a_time_zone_are_refused(db):
    with pytest.raises(StatementError, match="without a time zone"):
        add_user(db, created_at=datetime(2026, 1, 1))


@pytest.mark.parametrize("model", [BusinessProfile, BrandGuidelines])
def test_a_company_has_only_one_profile_and_one_set_of_guidelines(db, model):
    company = add_company(db)
    db.add(model(company_id=company.id))
    db.flush()
    db.add(model(company_id=company.id))
    with pytest.raises(IntegrityError):
        db.flush()


def test_brand_guidelines_keep_words_in_any_language(db):
    words = ["ताज़ा", "café", "🌱 fresh"]
    guidelines = BrandGuidelines(company_id=add_company(db).id, preferred_words=words)
    db.add(guidelines)
    db.flush()
    db.expire_all()

    assert guidelines.preferred_words == words
    assert guidelines.banned_words == []


def test_two_people_cannot_overwrite_each_other(test_engine):
    """Uses two real connections, so it saves data and removes it again."""
    with Session(test_engine) as setup:
        company = add_company(setup)
        setup.add(Objective(company_id=company.id, description="Sell more"))
        setup.commit()
        try:
            with CompanySession(test_engine) as anna, CompanySession(test_engine) as ben:
                for session in (anna, ben):
                    session.enter_company(company.id)
                annas, bens = (s.scalars(select(Objective)).one() for s in (anna, ben))
                annas.description = "Anna's goal"
                anna.commit()
                bens.description = "Ben's goal"
                with pytest.raises(StaleDataError):
                    ben.commit()

            setup.rollback()  # start again, to see what the others saved
            saved = setup.scalars(select(Objective)).one()
            assert (saved.description, saved.version) == ("Anna's goal", 2)
        finally:
            setup.rollback()
            setup.execute(delete(Objective))
            setup.execute(delete(Company))
            setup.commit()


def test_companies_from_stage_1_survive_the_update(test_engine):
    """Goes back to the Stage 1 tables, adds a company, and updates again."""
    with test_engine.connect() as connection:
        migrate(connection, command.downgrade, "0001")
        connection.execute(
            text(
                "INSERT INTO companies (name, status, created_at)"
                " VALUES ('Old Company', 'active', NOW())"
            )
        )
        connection.commit()
        try:
            migrate(connection, command.upgrade, "head")
            row = connection.execute(text("SELECT name, time_zone FROM companies"))
            assert row.one() == ("Old Company", "Asia/Kolkata")
        finally:
            connection.execute(text("DELETE FROM companies"))
            connection.commit()
            migrate(connection, command.upgrade, "head")
