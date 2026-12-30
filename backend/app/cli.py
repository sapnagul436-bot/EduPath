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

    @app.cli.command("send-deadline-reminders")
    @click.option("--date", "on", default=None, help="Evaluate as of YYYY-MM-DD (default: today in APP_TIMEZONE).")
    def send_deadline_reminders(on):
        """Create deadline reminders (schedule daily). Safe to run repeatedly: duplicates are impossible."""
        from datetime import date as _date
        from .services.notifications import send_deadline_reminders as job
        stats = job(_date.fromisoformat(on) if on else None)
        db.session.commit()
        click.echo(f"Reminders for {stats['date']}: {stats['created']} new {stats['by_key']}")

    @app.cli.command("send-notification-emails")
    def send_notification_emails():
        """E-mail recent unsent notifications to users who opted in (no-op while MAIL_ENABLED is off)."""
        from .services.notifications import dispatch_pending_emails
        stats = dispatch_pending_emails()
        click.echo(f"Email {'enabled' if stats['enabled'] else 'disabled'}: sent {stats['sent']}, failed {stats['failed']}")

    @app.cli.command("export-openapi")
    @click.option("--out", default="-", help="File to write (default: stdout).")
    def export_openapi(out):
        """Write the OpenAPI document generated from the registered routes."""
        from .openapi import dumps
        text = dumps(app)
        if out == "-":
            click.echo(text, nl=False)
        else:
            with open(out, "w", encoding="utf-8") as fh:
                fh.write(text)
            click.echo(f"Wrote {out}")

    @app.cli.command("seed-demo")
    @click.option("--force", is_flag=True, help="Allow in a production configuration (not recommended).")
    def seed_demo_cmd(force):
        """Load sample universities, users and opportunities for demonstration (never for production)."""
        if os.environ.get("FLASK_ENV", "development") == "production" and not force:
            raise click.ClickException("Refusing to load demo data into a production configuration. Use --force if you are sure.")
        from .seed_demo import seed_demo
        try:
            stats = seed_demo()
        except RuntimeError as exc:
            if "already exists" in str(exc):   # re-running is harmless: report it and succeed
                click.echo(str(exc))
                return
            raise click.ClickException(str(exc))
        click.echo("Demo data loaded: " + ", ".join(f"{k}={v}" for k, v in stats.items() if k != "password"))
        click.echo(f"All demo accounts use the password {stats['password']} (e.g. ayesha.khan@example.com, "
                   "admin.uetm@example.com, reviewer.global@example.com, superadmin@example.com).")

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
