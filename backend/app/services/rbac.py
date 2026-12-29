"""Role / permission catalogue. Seeded idempotently; permissions stay editable in the DB."""
from ..extensions import db
from ..models import Permission, Role

PERMISSIONS = {
    "university.manage": "Create/edit universities",
    "academic.manage": "Manage campuses, faculties, departments, programmes",
    "user.manage": "Manage and suspend users",
    "organization.manage": "Manage external organizations",
    "category.manage": "Manage opportunity categories",
    "opportunity.create": "Create opportunities",
    "opportunity.review": "Review and verify opportunities",
    "opportunity.approve": "Approve or reject opportunities",
    "opportunity.publish": "Publish and archive opportunities",
    "analytics.view": "View analytics",
    "audit.view": "View audit logs",
    "settings.manage": "Manage system settings",
    "notification.broadcast": "Send announcements",
}

ROLE_PERMISSIONS = {
    "super_admin": list(PERMISSIONS),
    "university_admin": ["academic.manage", "user.manage", "opportunity.create", "opportunity.review",
                         "opportunity.approve", "opportunity.publish", "analytics.view",
                         "notification.broadcast", "category.manage"],
    "reviewer": ["opportunity.review", "opportunity.approve", "opportunity.create"],
    "student": [],
    "organization": ["opportunity.create"],
}
ROLE_DESCRIPTIONS = {
    "super_admin": "Platform super administrator", "university_admin": "University administrator",
    "reviewer": "Opportunity reviewer / content manager", "student": "Student",
    "organization": "External organization",
}


def seed_roles_and_permissions():
    """Idempotent: adds missing rows, never removes or overwrites admin-edited mappings."""
    perms = {p.code: p for p in Permission.query.all()}
    for code, desc in PERMISSIONS.items():
        if code not in perms:
            perms[code] = Permission(code=code, description=desc)
            db.session.add(perms[code])
    roles = {r.name: r for r in Role.query.all()}
    for name, codes in ROLE_PERMISSIONS.items():
        if name not in roles:
            roles[name] = Role(name=name, description=ROLE_DESCRIPTIONS[name], permissions=[perms[c] for c in codes])
            db.session.add(roles[name])
    db.session.commit()
