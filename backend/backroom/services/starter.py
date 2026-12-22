"""A small, ordinary service desk to start from, so people can ask for help minutes after setup.

Everything here is plain data the admin can rename, change or turn off later.
"""

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from backroom.models import CatalogueItem, Category, Group, GroupMember, User

CATEGORIES = [
    "Accounts and access",
    "Email and calendar",
    "Hardware",
    "Network and Wi-Fi",
    "Printing",
    "Software",
]

CATALOGUE = [
    {
        "name": "New starter setup",
        "summary": "Laptop, accounts and access for someone joining",
        "icon": "briefcase",
        "category": "Accounts and access",
        "priority": "p3",
        "form": [
            {"key": "starter", "label": "Who is starting", "type": "text", "required": True},
            {"key": "start_date", "label": "Start date", "type": "date", "required": True},
            {"key": "needs", "label": "What they need", "type": "textarea", "required": True},
        ],
    },
    {
        "name": "Software or licence",
        "summary": "A new app, or a seat on one the company already pays for",
        "icon": "key",
        "category": "Software",
        "priority": "p4",
        "form": [
            {"key": "app", "label": "Which app", "type": "text", "required": True},
            {"key": "why", "label": "What you'll use it for", "type": "textarea", "required": True},
        ],
    },
    {
        "name": "Shared folder access",
        "summary": "Get into a team's files",
        "icon": "shield",
        "category": "Accounts and access",
        "priority": "p4",
        "form": [
            {"key": "folder", "label": "Folder", "type": "text", "required": True},
            {
                "key": "access",
                "label": "Access",
                "type": "select",
                "options": ["Read only", "Read and edit"],
                "required": True,
            },
        ],
    },
    {
        "name": "Replacement accessory",
        "summary": "Charger, mouse, headset or dock",
        "icon": "headset",
        "category": "Hardware",
        "priority": "p4",
        "form": [{"key": "what", "label": "What you need", "type": "text", "required": True}],
    },
]


def install_starter(db: Session, admin: User) -> None:
    """Adds one group, six categories and four request forms. Does nothing if any of them exist already."""
    for model in (Group, Category, CatalogueItem):
        if db.scalar(select(func.count()).select_from(model)):
            return
    desk = Group(name="Service Desk", description="First line for every request and incident.")
    db.add(desk)
    db.flush()
    db.add(GroupMember(group_id=desk.id, user_id=admin.id))
    cats = {n: Category(name=n, default_group_id=desk.id) for n in CATEGORIES}
    db.add_all(cats.values())
    db.flush()
    for i, it in enumerate(CATALOGUE, start=1):
        db.add(
            CatalogueItem(
                name=it["name"],
                summary=it["summary"],
                icon=it["icon"],
                category_id=cats[it["category"]].id,
                group_id=desk.id,
                priority=it["priority"],
                form=[{"options": [], "help": None, **f} for f in it["form"]],
                sort=i * 10,
            )
        )
    db.flush()
