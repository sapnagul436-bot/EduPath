"""Flask CLI: `flask --app run seed-core` (roles, permissions, categories) and `create-superadmin`."""
import os

import click

from .extensions import db
from .models import OpportunityCategory, Role, User
from .services.rbac import seed_roles_and_permissions

CATEGORIES = [
    ("internship", "Internships"), ("job", "Jobs"), ("scholarship", "Scholarships"),
    ("financial-aid", "Financial Aid"), ("exchange", "International Exchange Programmes"),
    ("online-course", "Online Courses"), ("certification", "Certifications"), ("seminar", "Seminars"),
    ("conference", "Conferences"), ("workshop", "Workshops"), ("competition", "Competitions"),
    ("hackathon", "Hackathons"), ("research", "Research Opportunities"),
    ("research-internship", "Research Internships"), ("fellowship", "Fellowships"),
    ("training", "Training Programmes"), ("hec-initiative", "HEC Initiatives"),
    ("government-programme", "Government Programmes"),
    ("entrepreneurship", "Entrepreneurship Programmes"), ("innovation", "Innovation Programmes"),
]


def seed_categories():
    existing = {c.slug for c in OpportunityCategory.query.all()}
    for slug, name in CATEGORIES:
        if slug not in existing:
            db.session.add(OpportunityCategory(slug=slug, name=name))
    db.session.commit()


def register_cli(app):
    @app.cli.command("seed-core")
    def seed_core():
        """Idempotently create roles, permissions and opportunity categories."""
        seed_roles_and_permissions()
        seed_categories()
        click.echo("Core data ready.")

    @app.cli.command("expire-opportunities")
    def expire_opportunities():
        """Mark published opportunities past their deadline as expired (schedule daily)."""
        from .services.opportunities import expire_overdue
        ids = expire_overdue()
        db.session.commit()
        click.echo(f"Expired {len(ids)} opportunities.")

    @app.cli.command("create-superadmin")
    @click.option("--email", required=True)
    @click.option("--name", default="Super Admin")
    def create_superadmin(email, name):
        """Password comes from env EDUPATH_ADMIN_PASSWORD or an interactive prompt (never argv)."""
        seed_roles_and_permissions()
        if User.query.filter(db.func.lower(User.email) == email.lower()).first():
            raise click.ClickException("User already exists.")
        pw = os.environ.get("EDUPATH_ADMIN_PASSWORD") or click.prompt("Password", hide_input=True, confirmation_prompt=True)
        if len(pw) < 8:
            raise click.ClickException("Password must be at least 8 characters.")
        u = User(email=email.lower(), full_name=name, role_id=Role.query.filter_by(name="super_admin").one().id)
        u.set_password(pw)
        db.session.add(u)
        db.session.commit()
        click.echo(f"Super admin {email} created.")
