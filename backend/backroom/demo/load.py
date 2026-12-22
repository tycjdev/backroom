"""Loads the demo company. Most of it goes in through the API, in-process, so it obeys every rule a person would;
the 90 days of history go straight to the database, with their dates set, so the reports have something to show."""

from __future__ import annotations

import argparse
import logging
import random
from datetime import date, datetime, timedelta
from typing import Any
from zoneinfo import ZoneInfo

from fastapi.testclient import TestClient
from sqlalchemy import func, select, text, update
from sqlalchemy.orm import Session

from backroom.db import session_factory
from backroom.models import Category, GroupMember, Notification, Ticket, TicketEvent, User
from backroom.services import desk

PASSWORD = "Backroom-demo-1"
TZ = ZoneInfo("Asia/Manila")
log = logging.getLogger("backroom.demo")


class Api:
    """One signed-in person talking to the API."""

    def __init__(self, app, email: str | None = None):
        self.c = TestClient(app, base_url="https://demo.local")
        if email:
            self.login(email)

    def login(self, email: str) -> None:
        self.ok(self.c.post("/api/v1/auth/login", json={"email": email, "password": PASSWORD}))
        self.c.headers["x-csrf-token"] = self.c.cookies.get("backroom_csrf") or ""

    @staticmethod
    def ok(r) -> Any:
        if r.status_code >= 400:
            raise RuntimeError(f"{r.request.method} {r.request.url.path} → {r.status_code}: {r.text}")
        return r.json() if r.content else None

    def get(self, path: str, **params) -> Any:
        return self.ok(self.c.get(f"/api/v1{path}", params=params))

    def post(self, path: str, body: Any = None) -> Any:
        return self.ok(self.c.post(f"/api/v1{path}", json=body if body is not None else {}))

    def patch(self, path: str, body: Any) -> Any:
        return self.ok(self.c.patch(f"/api/v1{path}", json=body))

    def put(self, path: str, body: Any) -> Any:
        return self.ok(self.c.put(f"/api/v1{path}", json=body))


class Demo:
    def __init__(self, app, today: date):
        self.app = app
        self.today = today
        self.midnight = datetime(today.year, today.month, today.day, tzinfo=TZ)
        self.rng = random.Random(7)
        self.sessions: dict[str, Api] = {}
        self.admin = Api(app)

    def as_(self, email: str) -> Api:
        if email not in self.sessions:
            self.sessions[email] = Api(self.app, email)
        return self.sessions[email]

    def at(self, days: int, hour: int, minute: int = 0) -> str:
        return (self.midnight + timedelta(days=days, hours=hour, minutes=minute)).isoformat()

    # ------------------------------------------------------------ organisation
    def org(self) -> None:
        a = self.admin
        a.post(
            "/setup",
            {
                "org_name": "TYCJdev",
                "name": "Andrea Lim",
                "email": "andrea@tycjdev.example",
                "password": PASSWORD,
            },
        )
        a.c.headers["x-csrf-token"] = a.c.cookies.get("backroom_csrf") or ""
        a.patch("/settings", {"timezone": "Asia/Manila", "currency": "PHP"})
        self.depts = {}
        for n, cc in [
            ("Finance", "FIN-100"),
            ("Operations", "OPS-200"),
            ("Sales", "SAL-300"),
            ("People and Culture", "HR-400"),
            ("IT", "IT-500"),
        ]:
            self.depts[n] = a.post("/departments", {"name": n, "cost_centre": cc})["id"]
        people = [
            ("Marisol Dizon", "agent", "IT", "Service Desk Lead"),
            ("Joaquin Bautista", "agent", "IT", "Network Engineer"),
            ("Lea Santos", "agent", "IT", "Systems Administrator"),
            ("Rafael Cruz", "approver", "Operations", "Operations Director"),
            ("Bea Villanueva", "employee", "Finance", "Accountant"),
            ("Paolo Mendoza", "employee", "Sales", "Account Manager"),
            ("Carmina Ramos", "auditor", "Finance", "Internal Audit"),
            ("Nico Aquino", "employee", "People and Culture", "HR Specialist"),
            ("Jasmine Torres", "employee", "Sales", "Sales Coordinator"),
            ("Miguel Fernandez", "employee", "Operations", "Plant Supervisor"),
            ("Andrei Castillo", "employee", "Finance", "Finance Manager"),
            ("Trisha Gomez", "employee", "People and Culture", "Recruiter"),
        ]
        for name, role, d, title in people:
            email = name.split()[0].lower() + "@tycjdev.example"
            a.post(
                "/users",
                {
                    "name": name,
                    "email": email,
                    "roles": [role],
                    "department_id": self.depts[d],
                    "title": title,
                    "password": PASSWORD,
                },
            )
        self.users = {u["name"]: u for u in a.get("/users", limit=100)["items"]}
        uid = lambda n: self.users[n]["id"]  # noqa: E731
        groups = [
            ("Service Desk", "First line for every request and incident.", ["Marisol Dizon", "Lea Santos"]),
            ("Network", "Switches, firewalls, Wi-Fi and the WAN to the plant.", ["Joaquin Bautista"]),
            ("Servers and Cloud", "Virtual hosts, backups and the ERP servers.", ["Lea Santos"]),
        ]
        for n, d, members in groups:
            a.post("/groups", {"name": n, "description": d, "member_ids": [uid(m) for m in members]})
        self.groups = {g["name"]: g["id"] for g in a.get("/groups")}

    # ------------------------------------------------------------ assets
    def assets(self) -> None:
        a, rng, today = self.admin, self.rng, self.today
        locs = {
            n: a.post("/locations", {"name": n, "kind": k})["id"]
            for n, k in [
                ("Makati HQ", "office"),
                ("Laguna Plant", "plant"),
                ("Cebu Sales Office", "office"),
                ("Laguna Plant DC", "datacentre"),
                ("IT Storeroom", "warehouse"),
            ]
        }
        vend = {
            n: a.post("/vendors", {"name": n})["id"]
            for n in ["PC Express Corporate", "Dell Philippines", "Microsoft (via Crayon)", "Globe Business"]
        }
        models = {}
        for manu, name, t, months, cost in [
            ("Lenovo", "ThinkPad T14 Gen 5", "laptop", 36, 68500),
            ("Apple", "MacBook Air 13 M3", "laptop", 48, 74990),
            ("Dell", "OptiPlex 7020", "desktop", 48, 42000),
            ("Dell", "PowerEdge R760", "server", 60, 980000),
            ("Cisco", "Catalyst 9300-48P", "network", 72, 410000),
            ("HP", "LaserJet Pro 4003dn", "printer", 60, 28000),
            ("Samsung", "Galaxy A55", "phone", 30, 22990),
        ]:
            models[name] = a.post(
                "/models",
                {"manufacturer": manu, "name": name, "ci_type": t, "refresh_months": months, "unit_cost": str(cost)},
            )
        n = 0

        def dev(model, loc, bought, holder=None, extra=None):
            nonlocal n
            n += 1
            m = models[model]
            prefix = {
                "laptop": "LT",
                "desktop": "DT",
                "server": "SRV",
                "network": "NET",
                "printer": "PRN",
                "phone": "PH",
            }[m["ci_type"]]
            body = {
                "ci_type": m["ci_type"],
                "model_id": m["id"],
                "tag": f"TYC-{prefix}-{n:04d}",
                "serial": f"{rng.choice('PFJKZ')}{rng.randint(10**6, 10**7)}",
                "location_id": locs[loc],
                "vendor_id": vend["Dell Philippines" if m["ci_type"] == "server" else "PC Express Corporate"],
                "status": "in_stock" if loc == "IT Storeroom" else "in_use",
                "purchase_date": bought.isoformat(),
                "purchase_cost": str(m["unit_cost"]),
                "warranty_end": (bought + timedelta(days=365 * 3)).isoformat(),
                **(extra or {}),
            }
            ci = a.post("/items", body)
            if holder:
                a.post(f"/items/{ci['id']}/checkout", {"user_id": self.users[holder]["id"]})
            return ci

        people = [u for u in self.users if u != "Andrea Lim"]
        for i, who in enumerate(people):
            dev(
                "ThinkPad T14 Gen 5" if i % 3 else "MacBook Air 13 M3",
                "Cebu Sales Office" if who in ("Paolo Mendoza", "Jasmine Torres") else "Makati HQ",
                today - timedelta(days=200 + i * 97),
                holder=who,
            )
        for i in range(4):
            dev("ThinkPad T14 Gen 5", "IT Storeroom", today - timedelta(days=30 + i * 15))
        for i in range(5):
            dev("OptiPlex 7020", "Laguna Plant", today - timedelta(days=900 + i * 60))
        srv = [
            dev(
                "PowerEdge R760",
                "Laguna Plant DC",
                today - timedelta(days=1000 + i * 200),
                extra={"name": nm, "hostname": f"{nm.lower()}.tycjdev.local"},
            )
            for i, nm in enumerate(["SRV-ERP-01", "SRV-APP-02", "SRV-FILE-01"])
        ]
        sw = dev(
            "Catalyst 9300-48P", "Laguna Plant DC", today - timedelta(days=1700), extra={"name": "Core switch Laguna"}
        )
        dev("LaserJet Pro 4003dn", "Makati HQ", today - timedelta(days=1150))
        dev("Galaxy A55", "IT Storeroom", today - timedelta(days=60))
        svc = {}
        for nm, t, crit, owner in [
            ("Payroll", "business_service", "critical", "Nico Aquino"),
            ("SAP Business One", "application", "critical", "Bea Villanueva"),
            ("Order to cash", "business_service", "high", "Paolo Mendoza"),
            ("Email and calendar", "business_service", "high", "Marisol Dizon"),
            ("ERP database", "database", "critical", "Lea Santos"),
            ("Plant Wi-Fi", "business_service", "medium", "Joaquin Bautista"),
        ]:
            svc[nm] = a.post(
                "/items", {"ci_type": t, "name": nm, "criticality": crit, "owner_id": self.users[owner]["id"]}
            )

        def rel(x, y, k):
            a.post(f"/items/{x['id']}/relationships", {"target_id": y["id"], "kind": k})

        rel(svc["Payroll"], svc["SAP Business One"], "depends_on")
        rel(svc["Order to cash"], svc["SAP Business One"], "depends_on")
        rel(svc["SAP Business One"], srv[1], "runs_on")
        rel(svc["SAP Business One"], svc["ERP database"], "depends_on")
        rel(svc["ERP database"], srv[0], "runs_on")
        rel(srv[0], sw, "connects_to")
        rel(srv[1], sw, "connects_to")
        rel(svc["Plant Wi-Fi"], sw, "depends_on")

        prods = {
            nm: a.post("/products", {"publisher": pub, "name": nm, "match_pattern": pat})
            for pub, nm, pat in [
                ("Microsoft", "Microsoft 365 Business Premium", "microsoft 365"),
                ("Adobe", "Acrobat Pro", "adobe acrobat"),
                ("Zoom", "Zoom Workplace Pro", "zoom"),
                ("SAP", "SAP Business One User", None),
                ("ESET", "PROTECT Entry", "eset"),
            ]
        }

        def lic(prod, name, typ, billing, seats, cost, start, renew, holders=(), dept=None, auto=False):
            body = {
                "product_id": prods[prod]["id"],
                "name": name,
                "licence_type": typ,
                "billing": billing,
                "seats_total": seats,
                "cost": str(cost),
                "start_date": start.isoformat(),
                "renewal_date": renew.isoformat(),
                "auto_renew": auto,
                "department_id": self.depts.get(dept) if dept else None,
                "vendor_id": vend["Microsoft (via Crayon)"] if "Microsoft" in prod else None,
                "owner_id": self.users["Marisol Dizon"]["id"],
            }
            licence = a.post("/licences", body)
            for h in holders:
                a.post(f"/licences/{licence['id']}/seats", {"user_id": self.users[h]["id"]})

        d = lambda days: today + timedelta(days=days)  # noqa: E731
        lic(
            "Microsoft 365 Business Premium",
            "Microsoft 365 Business Premium, yearly",
            "per_user",
            "annual",
            15,
            247500,
            d(-324),
            d(41),
            [*people, "Andrea Lim"],
            auto=True,
        )
        lic(
            "Acrobat Pro",
            "Acrobat Pro, monthly",
            "per_user",
            "monthly",
            5,
            4400,
            d(-265),
            d(24),
            ["Bea Villanueva", "Carmina Ramos"],
            dept="Finance",
        )
        lic(
            "Zoom Workplace Pro",
            "Zoom Pro, five hosts",
            "per_user",
            "annual",
            5,
            41500,
            d(-200),
            d(165),
            ["Paolo Mendoza", "Jasmine Torres", "Rafael Cruz"],
            dept="Sales",
        )
        lic(
            "SAP Business One User",
            "SAP B1 professional users",
            "per_user",
            "annual",
            10,
            520000,
            d(-346),
            d(19),
            ["Bea Villanueva", "Paolo Mendoza", "Rafael Cruz"],
            dept="Operations",
        )
        lic("PROTECT Entry", "ESET PROTECT Entry, 2-year", "site", "one_time", None, 96000, d(-569), d(161))
        a.post("/alerts/scan")
        self.items = {i["name"]: i for i in a.get("/items", limit=200, include_retired=True)["items"]}

    # ------------------------------------------------------------ desk setup
    def desk_setup(self) -> None:
        a = self.admin
        g = self.groups
        self.cats = {}
        for n, grp in [
            ("Hardware", "Service Desk"),
            ("Accounts and access", "Service Desk"),
            ("Email and calendar", "Service Desk"),
            ("Network and Wi-Fi", "Network"),
            ("ERP", "Servers and Cloud"),
            ("Printing", "Service Desk"),
        ]:
            self.cats[n] = a.post("/categories", {"name": n, "default_group_id": g[grp]})["id"]
        c = self.cats
        for it in [
            dict(
                name="New starter setup",
                summary="Laptop, accounts and access for someone joining",
                icon="briefcase",
                group_id=g["Service Desk"],
                category_id=c["Accounts and access"],
                priority="p3",
                sort=10,
                form=[
                    {
                        "key": "starter",
                        "label": "Who is starting",
                        "type": "person",
                        "required": True,
                        "help": "Add them in People first if they don't show up.",
                    },
                    {"key": "start_date", "label": "Start date", "type": "date", "required": True},
                    {
                        "key": "laptop",
                        "label": "Laptop",
                        "type": "select",
                        "options": ["ThinkPad T14", "MacBook Air"],
                        "required": True,
                    },
                    {"key": "erp", "label": "Needs ERP access", "type": "checkbox"},
                ],
            ),
            dict(
                name="Software or licence",
                summary="Microsoft, Adobe, Zoom and other paid apps",
                icon="key",
                group_id=g["Service Desk"],
                category_id=c["Accounts and access"],
                priority="p4",
                sort=20,
                form=[
                    {
                        "key": "app",
                        "label": "Which app",
                        "type": "select",
                        "options": ["Microsoft 365 E3", "Adobe Acrobat Pro", "Zoom Pro", "Something else"],
                        "required": True,
                    },
                    {"key": "why", "label": "What you'll use it for", "type": "textarea", "required": True},
                ],
            ),
            dict(
                name="Shared folder access",
                summary="Get into a team's files on the file server",
                icon="shield",
                group_id=g["Servers and Cloud"],
                category_id=c["Accounts and access"],
                priority="p4",
                sort=30,
                form=[
                    {
                        "key": "folder",
                        "label": "Folder",
                        "type": "text",
                        "required": True,
                        "help": "For example \\\\files\\Finance\\Payables",
                    },
                    {
                        "key": "access",
                        "label": "Access",
                        "type": "select",
                        "options": ["Read only", "Read and edit"],
                        "required": True,
                    },
                    {"key": "approver", "label": "Who approves it", "type": "person", "required": True},
                ],
            ),
            dict(
                name="Replacement accessory",
                summary="Charger, mouse, headset or dock",
                icon="headset",
                group_id=g["Service Desk"],
                category_id=c["Hardware"],
                priority="p4",
                sort=40,
                form=[
                    {
                        "key": "what",
                        "label": "What you need",
                        "type": "select",
                        "options": ["Charger", "Mouse", "Keyboard", "Headset", "USB-C dock"],
                        "required": True,
                    }
                ],
            ),
        ]:
            a.post("/catalogue", it)
        self.catalogue = {x["name"]: x["id"] for x in a.get("/catalogue")}
        lea = self.as_("lea@tycjdev.example")
        self.articles = {}
        for i, (title, cat, body) in enumerate(ARTICLES):
            art = lea.post(
                "/kb",
                {"title": title, "body": body, "status": "published", "category_id": c[cat], "internal": cat == "ERP"},
            )
            self.articles[title] = art["id"]
            for _ in range(9 - i):
                a.post(f"/kb/{art['id']}/feedback", {"helpful": True})
        lea.post(
            "/kb",
            {
                "title": "Wi-Fi at the Laguna plant",
                "body": "Draft. Waiting on the new access points.",
                "status": "draft",
                "category_id": c["Network and Wi-Fi"],
            },
        )
        # two routing rules, so new tickets show them working
        a.post(
            "/rules",
            {
                "name": "Wi-Fi and VPN go to Network",
                "conditions": [
                    {"field": "text", "op": "contains", "value": "wifi, wi-fi, access point, vpn, internet"}
                ],
                "actions": [
                    {"type": "set_group", "value": g["Network"]},
                    {"type": "set_category", "value": c["Network and Wi-Fi"]},
                ],
            },
        )
        a.post(
            "/rules",
            {
                "name": "Month-end ERP trouble is urgent",
                "match": "all",
                "conditions": [
                    {"field": "text", "op": "contains", "value": "erp, sap, ageing, month-end"},
                    {"field": "requester_department_id", "op": "is", "value": self.depts["Finance"]},
                ],
                "actions": [
                    {"type": "set_group", "value": g["Servers and Cloud"]},
                    {"type": "set_priority", "value": "p2"},
                    {
                        "type": "add_note",
                        "value": "Finance closes the books on the 29th. Check the ERP database load first.",
                    },
                ],
            },
        )

    # ------------------------------------------------------------ 90 days of history
    def history(self, db: Session, days: int = 90) -> int:
        rng = random.Random(42)
        users = {u.name: u for u in db.scalars(select(User))}
        cats = {c.name: c for c in db.scalars(select(Category))}
        members: dict[int, list[int]] = {}
        for gm in db.scalars(select(GroupMember)):
            members.setdefault(gm.group_id, []).append(gm.user_id)
        requesters = [
            u for u in users.values() if u.roles == ["employee"] or "approver" in u.roles or "auditor" in u.roles
        ]
        weights = [
            ("Hardware", 22),
            ("Accounts and access", 26),
            ("Email and calendar", 18),
            ("Network and Wi-Fi", 14),
            ("ERP", 8),
            ("Printing", 12),
        ]
        pri_w = [("p4", 48), ("p3", 33), ("p2", 15), ("p1", 4)]
        hours_for = {"p1": (1.5, 0.6), "p2": (5, 0.7), "p3": (14, 0.8), "p4": (30, 0.9)}  # median hours, spread
        count = 0
        start = self.midnight - timedelta(days=days)
        now = datetime.now(TZ)
        for day in range(days):
            d0 = start + timedelta(days=day)
            weekend = d0.weekday() >= 5
            month_end = d0.day >= 26
            n = rng.randint(0, 2) if weekend else rng.randint(6, 11) + (3 if month_end else 0)
            for _ in range(n):
                cat = _pick(rng, weights)
                pri = _pick(rng, pri_w)
                title, body = rng.choice(TITLES[cat])
                req = rng.choice(requesters)
                created = d0 + timedelta(hours=rng.uniform(7.5, 18.5) if not weekend else rng.uniform(9, 16))
                c = cats[cat]
                grp = c.default_group_id
                who = rng.choice(members.get(grp) or [users["Marisol Dizon"].id])
                med, spread = hours_for[pri]
                life = max(0.2, rng.lognormvariate(0, spread) * med)
                if rng.random() < 0.08:
                    life *= 3  # the ones that got away
                resolved = created + timedelta(hours=life)
                answered = created + timedelta(minutes=max(4, rng.lognormvariate(3.2, 0.7)))
                if created > now - timedelta(hours=3):
                    continue  # today's live tickets cover the last few hours
                if resolved > now - timedelta(minutes=30):
                    resolved = created + (now - timedelta(minutes=30) - created) * rng.uniform(0.3, 0.9)
                    answered = min(answered, created + (resolved - created) / 3)
                t = Ticket(
                    ticket_type="request" if cat == "Accounts and access" and rng.random() < 0.6 else "incident",
                    title=title,
                    description=body,
                    impact={"p1": 1, "p2": 2, "p3": 2, "p4": 3}[pri],
                    urgency={"p1": 1, "p2": 1, "p3": 2, "p4": 3}[pri],
                    priority=pri,
                    channel=_pick(rng, [("portal", 55), ("email", 35), ("agent", 10)]),
                    requester_id=req.id,
                    created_by_id=req.id,
                    group_id=grp,
                    assignee_id=who,
                    category_id=c.id,
                    status="closed" if (self.midnight - resolved).days > 5 else "resolved",
                    created_at=created,
                    updated_at=resolved,
                    first_response_at=answered,
                    resolved_at=resolved,
                    resolution_code=rng.choice(["fixed", "fixed", "fixed", "fulfilled", "workaround", "no_fault"]),
                    resolution_note="Sorted.",
                )
                if t.status == "closed":
                    t.closed_at = resolved + timedelta(days=5)
                db.add(t)
                db.flush()
                desk.apply_sla(db, t)
                t.response_breached = bool(t.response_due_at and answered > t.response_due_at)
                t.resolve_breached = bool(t.resolve_due_at and resolved > t.resolve_due_at)
                t.updated_at = t.closed_at or resolved  # keep "last updated" honest; the flush above touched it
                agent = db.get(User, who)
                ev = [
                    TicketEvent(
                        ticket_id=t.id,
                        kind="system",
                        author_id=req.id,
                        public=True,
                        data={"created": True, "via": t.channel},
                        created_at=created,
                    ),
                    TicketEvent(
                        ticket_id=t.id,
                        kind="assignment",
                        author_id=who,
                        public=False,
                        data={"assignee_id": who, "assignee": agent.name if agent else None, "group_id": grp},
                        created_at=answered - timedelta(minutes=1),
                    ),
                    TicketEvent(
                        ticket_id=t.id,
                        kind="reply",
                        author_id=who,
                        public=True,
                        body=rng.choice(REPLIES),
                        data={},
                        created_at=answered,
                    ),
                    TicketEvent(
                        ticket_id=t.id,
                        kind="status",
                        author_id=who,
                        public=True,
                        body="Sorted.",
                        data={"from": "open", "to": "resolved", "resolution_code": t.resolution_code},
                        created_at=resolved,
                    ),
                ]
                db.add_all(ev)
                count += 1
        db.flush()
        # pin "last updated" to when each was resolved or closed; flushes above stamp it with now()
        db.execute(
            update(Ticket)
            .where(Ticket.created_at < now, Ticket.status.in_(("resolved", "closed")))
            .values(updated_at=func.coalesce(Ticket.closed_at, Ticket.resolved_at))
        )
        db.commit()
        return count

    # ------------------------------------------------------------ live tickets
    def tickets(self) -> dict[str, int]:
        users, g, c = self.users, self.groups, self.cats
        email = lambda n: users[n]["email"]  # noqa: E731
        T: dict[str, dict] = {}

        def raise_(who, key, **body):
            T[key] = self.as_(email(who)).post("/tickets", body)

        raise_(
            "Bea Villanueva",
            "outlook",
            title="Outlook keeps asking for my password",
            description="Since this morning Outlook pops up a sign-in box every few minutes. I type my password and it comes back.",
            impact=3,
            urgency=2,
        )
        raise_(
            "Miguel Fernandez",
            "wifi",
            title="No Wi-Fi in the Laguna warehouse",
            description="Handheld scanners in bays 4 to 9 keep dropping off. Pickers are writing orders on paper.",
            impact=1,
            urgency=1,
        )
        raise_(
            "Paolo Mendoza",
            "vpn",
            title="VPN won't connect from Cebu",
            description="FortiClient says the credential or SSLVPN configuration is wrong.",
            impact=3,
            urgency=2,
        )
        raise_(
            "Jasmine Torres",
            "printer",
            title="Makati 3F printer jams on every job",
            description="Paper jams in tray 2 every time. Tried tray 1, same thing.",
            impact=2,
            urgency=2,
        )
        raise_(
            "Andrei Castillo",
            "erp",
            title="ERP month-end report times out",
            description="The AP ageing report spins for 10 minutes then shows a timeout. We need it for the close on the 29th.",
            impact=2,
            urgency=1,
        )
        raise_("Nico Aquino", "teams", title="Teams camera shows a black screen", description="", impact=3, urgency=3)
        raise_(
            "Trisha Gomez",
            "mailbox",
            title="Shared recruitment mailbox missing in Outlook",
            description="The careers@ mailbox disappeared from my folder list yesterday.",
            impact=3,
            urgency=2,
        )
        raise_(
            "Bea Villanueva",
            "monitor",
            title="Second monitor flickers",
            description="It flickers every few seconds, worse in the afternoon.",
            impact=3,
            urgency=3,
        )
        cat = self.catalogue
        T["starter"] = self.as_(email("Trisha Gomez")).post(
            f"/catalogue/{cat['New starter setup']}/request",
            {
                "answers": {
                    "starter": users["Jasmine Torres"]["id"],
                    "start_date": (self.today + timedelta(days=13)).isoformat(),
                    "laptop": "ThinkPad T14",
                    "erp": False,
                },
                "details": "Joining the Sales team in Cebu.",
            },
        )
        T["acrobat"] = self.as_(email("Andrei Castillo")).post(
            f"/catalogue/{cat['Software or licence']}/request",
            {
                "answers": {
                    "app": "Adobe Acrobat Pro",
                    "why": "Signing supplier contracts and merging PDFs for the audit file.",
                }
            },
        )
        T["charger"] = self.as_(email("Paolo Mendoza")).post(
            f"/catalogue/{cat['Replacement accessory']}/request", {"answers": {"what": "Charger"}}
        )
        ids = {k: v["number"] for k, v in T.items()}
        marisol, joaquin, lea = (self.as_(f"{n}@tycjdev.example") for n in ("marisol", "joaquin", "lea"))
        uid = lambda n: users[n]["id"]  # noqa: E731

        def P(s, k, **b):
            s.patch(f"/tickets/{ids[k]}", b)

        def R(s, k, body, public=True, status=None):
            s.post(
                f"/tickets/{ids[k]}/events", {"body": body, "public": public, **({"status": status} if status else {})}
            )

        P(
            joaquin,
            "wifi",
            group_id=g["Network"],
            assignee_id=uid("Joaquin Bautista"),
            category_id=c["Network and Wi-Fi"],
        )
        R(joaquin, "wifi", "Access point AP-LG-07 is offline. I'm heading to the plant with a spare now.")
        R(
            joaquin,
            "wifi",
            "Controller shows AP-LG-07 lost PoE at 07:42. Switch port Gi1/0/31 is err-disabled.",
            public=False,
        )
        P(
            marisol,
            "outlook",
            group_id=g["Service Desk"],
            assignee_id=uid("Marisol Dizon"),
            category_id=c["Email and calendar"],
        )
        marisol.post(
            f"/tickets/{ids['outlook']}/articles", {"article_id": self.articles["Outlook keeps asking for a password"]}
        )
        R(
            marisol,
            "outlook",
            "Hi Bea, can you try the steps in the article I linked? It's usually a stale saved password. Tell me if it comes back.",
            status="waiting_on_requester",
        )
        P(
            marisol,
            "vpn",
            group_id=g["Service Desk"],
            assignee_id=uid("Marisol Dizon"),
            category_id=c["Network and Wi-Fi"],
        )
        R(
            marisol,
            "vpn",
            "Your password expired on Friday. I've sent a reset link to your phone. Once it's changed, the VPN should connect.",
        )
        R(self.as_(email("Paolo Mendoza")), "vpn", "Changed it and I'm in. Thanks!")
        P(
            marisol,
            "vpn",
            status="resolved",
            resolution_code="fixed",
            resolution_note="Password had expired. Reset by self-service and the VPN connected.",
        )
        P(lea, "erp", group_id=g["Servers and Cloud"], assignee_id=uid("Lea Santos"), category_id=c["ERP"])
        R(lea, "erp", "Looking at it now. The report query is scanning the whole ledger.", public=False)
        R(
            lea,
            "erp",
            "Hi Andrei, I've found why it's slow and I'm adding an index tonight after 7 PM. You'll have it well before the close.",
        )
        P(marisol, "printer", group_id=g["Service Desk"], category_id=c["Printing"])
        P(lea, "starter", assignee_id=uid("Lea Santos"))
        R(lea, "starter", "ThinkPad TYC-LT-0012 reserved from the storeroom. Accounts go in on the 30th.")
        P(marisol, "acrobat", assignee_id=uid("Marisol Dizon"), status="waiting_on_vendor")
        R(marisol, "acrobat", "We're out of Acrobat seats. I've asked Crayon for a quote on five more.", public=False)
        P(marisol, "charger", assignee_id=uid("Marisol Dizon"))
        R(marisol, "charger", "Left a new 65W charger at Cebu reception for you.")
        P(
            marisol,
            "charger",
            status="resolved",
            resolution_code="fulfilled",
            resolution_note="65W USB-C charger from stock.",
        )
        self.ticket_ids = ids
        return ids

    # ------------------------------------------------------------ problems and changes
    def itil(self) -> None:
        a = self.admin
        users, g, items = self.users, self.groups, self.items
        lea, marisol, joaquin, rafael = (
            self.as_(f"{n}@tycjdev.example") for n in ("lea", "marisol", "joaquin", "rafael")
        )
        ids = self.ticket_ids
        prb = lea.post(f"/tickets/{ids['erp']}/problem")
        extra = a.post(
            "/tickets",
            {
                "title": "AR ageing report hangs",
                "description": "Same as last month. Spins then times out.",
                "impact": 2,
                "urgency": 2,
                "requester_id": users["Bea Villanueva"]["id"],
                "ci_id": items["SAP Business One"]["id"],
            },
        )
        lea.post(f"/problems/{prb['number']}/incidents", {"ticket_numbers": [extra["number"]]})
        lea.patch(
            f"/problems/{prb['number']}",
            {
                "ci_id": items["ERP database"]["id"],
                "group_id": g["Servers and Cloud"],
                "root_cause": "The ageing reports scan the whole `JDT1` journal table. It grew past 9 million rows this year and has no index on the due date.",
                "workaround": "Run ageing reports **before 7 AM or after 6 PM**, when the ERP is quiet. Filter by one branch at a time.",
                "status": "known_error",
            },
        )
        lea.post(
            f"/problems/{prb['number']}/notes",
            {
                "body": "Tested the index on a copy of the database: the AP ageing report drops from 11 minutes to 40 seconds."
            },
        )
        lea.post(f"/problems/{prb['number']}/publish-workaround")
        for art in self.admin.get("/kb", status="draft")["items"]:
            if art["title"].startswith("ERP month-end"):
                full = self.admin.get(f"/kb/{art['id']}")
                keep = {k: full[k] for k in ("title", "body", "internal")}
                self.admin.put(f"/kb/{art['id']}", {**keep, "status": "published"})
        p2 = marisol.post(
            "/problems",
            {
                "title": "Outlook keeps prompting for passwords after the M365 update",
                "description": "Three people this week. Clearing saved credentials fixes it for a day or two.",
                "priority": "p3",
                "assignee_id": users["Marisol Dizon"]["id"],
                "ticket_numbers": [ids["outlook"]],
            },
        )
        appr = [users["Rafael Cruz"]["id"], users["Andrea Lim"]["id"]]
        ci = lambda *names: [items[n]["id"] for n in names]  # noqa: E731
        at = self.at

        def submit(s, ch, approvers=appr):
            s.post(f"/changes/{ch['number']}/submit", {"approver_ids": approvers})

        def decide(s, ch, d="approved", comment=None):
            s.post(f"/changes/{ch['number']}/decide", {"decision": d, "comment": comment})

        fix = lea.post(
            "/changes",
            dict(
                title="Add a due-date index to the ERP journal table",
                problem_number=prb["number"],
                change_type="normal",
                risk="medium",
                reason=f"Permanent fix for {prb['ref']}. Month-end ageing reports time out.",
                plan="1. Take a fresh backup of the ERP database.\n2. Create the index concurrently so users aren't locked out.\n3. Update statistics.",
                test_plan="Run the AP and AR ageing reports for all branches. Each should finish in under two minutes.",
                backout="Drop the new index. Nothing else changes.",
                planned_start=at(1, 19),
                planned_end=at(1, 21),
                assignee_id=users["Lea Santos"]["id"],
                group_id=g["Servers and Cloud"],
                ci_ids=ci("ERP database"),
            ),
        )
        submit(lea, fix)
        decide(rafael, fix, comment="Fine after 7 PM. Tell Finance first.")
        a.post(f"/changes/{fix['number']}/notes", {"body": "Finance knows. Andrei will test the reports at 9 PM."})
        ap = joaquin.post(
            "/changes",
            dict(
                title="Replace access point AP-LG-07 in the Laguna warehouse",
                change_type="emergency",
                risk="low",
                reason="Scanners in bays 4 to 9 have no Wi-Fi. Pickers are working on paper.",
                plan="1. Swap AP-LG-07 for the spare.\n2. Re-enable switch port Gi1/0/31.\n3. Adopt the new AP in the controller.",
                test_plan="Scanners in bays 4 to 9 stay connected for 15 minutes.",
                backout="Put the old AP back and open a case with the vendor.",
                planned_start=at(0, 8),
                planned_end=at(0, 10),
                assignee_id=users["Joaquin Bautista"]["id"],
                group_id=g["Network"],
                ci_ids=ci("Core switch Laguna", "Plant Wi-Fi"),
            ),
        )
        submit(joaquin, ap)
        decide(rafael, ap)
        joaquin.post(f"/changes/{ap['number']}/start")
        patch = lea.post(
            "/changes",
            dict(
                title="Monthly Windows Server patching",
                change_type="standard",
                risk="low",
                plan="Apply this month's cumulative updates to the three Laguna servers, one at a time.",
                test_plan="Each server comes back and its services start.",
                planned_start=at(3, 22),
                planned_end=at(4, 1),
                assignee_id=users["Lea Santos"]["id"],
                group_id=g["Servers and Cloud"],
                ci_ids=ci("SRV-ERP-01", "SRV-APP-02", "SRV-FILE-01"),
            ),
        )
        submit(lea, patch, [])
        a.post(
            "/freezes",
            {
                "name": "Month-end close",
                "starts_at": at(6, 0),
                "ends_at": at(13, 0),
                "note": "Finance closes the books. Only emergency changes.",
            },
        )
        sw = joaquin.post(
            "/changes",
            dict(
                title="Upgrade core switch firmware to 17.12",
                change_type="normal",
                risk="high",
                reason="The vendor fixed a memory leak that restarts the switch every few months.",
                plan="1. Save the running config.\n2. Install 17.12 in install mode.\n3. Reload in the window.",
                test_plan="All uplinks come back, plant Wi-Fi and the ERP servers answer.",
                backout="Boot the previous image, which stays on flash.",
                planned_start=at(8, 22),
                planned_end=at(8, 23, 30),
                assignee_id=users["Joaquin Bautista"]["id"],
                group_id=g["Network"],
                ci_ids=ci("Core switch Laguna"),
            ),
        )
        submit(joaquin, sw)
        decide(a, sw)
        printer = next(i["id"] for i in items.values() if i["ci_type"] == "printer")
        done = marisol.post(
            "/changes",
            dict(
                title="Move the Makati printer to the new print server",
                change_type="normal",
                risk="low",
                plan="Re-point the MKT-3F queue to PRINT02 and push the new mapping by group policy.",
                test_plan="Print a test page from Windows and a Mac.",
                backout="Re-point the queue to PRINT01.",
                planned_start=at(-5, 18),
                planned_end=at(-5, 19),
                assignee_id=users["Marisol Dizon"]["id"],
                group_id=g["Service Desk"],
                ci_ids=[printer],
            ),
        )
        submit(marisol, done)
        decide(rafael, done)
        decide(a, done)
        marisol.post(f"/changes/{done['number']}/start")
        marisol.post(
            f"/changes/{done['number']}/finish",
            {"outcome": "completed", "note": "Moved in 20 minutes. Two Macs needed the printer added again."},
        )
        marisol.post(
            "/changes",
            dict(
                title="Turn on number matching for Microsoft Authenticator",
                change_type="normal",
                risk="medium",
                reason=f"Related to {p2['ref']}.",
                plan="Enable number matching in Entra ID for everyone.",
                planned_start=at(2, 12),
                planned_end=at(2, 13),
                assignee_id=users["Marisol Dizon"]["id"],
                ci_ids=ci("Email and calendar"),
            ),
        )

    # ------------------------------------------------------------ agents
    def agents(self) -> int:
        a, rng = self.admin, random.Random(11)
        tok = a.post("/agent-tokens", {"name": "Makati and Laguna rollout", "expires_in_days": 30})
        a.post("/agent-tokens", {"name": "Cebu office", "expires_in_days": 7, "max_uses": 10})
        anon = TestClient(self.app, base_url="https://demo.local")
        n = 0
        for it in a.get("/items", limit=200, kind="hardware")["items"]:
            if it["ci_type"] not in ("laptop", "desktop", "server") or it["status"] != "in_use":
                continue
            n += 1
            owner = (it.get("owner") or {}).get("name")
            mac, server = "MacBook" in (it["name"] or ""), it["ci_type"] == "server"
            if mac:
                os_ = {"family": "darwin", "name": "macOS", "version": "15.2", "build": "24C101"}
                hw = {
                    "manufacturer": "Apple",
                    "model": "MacBook Air (Mac15,12)",
                    "chassis": "laptop",
                    "cpu": "Apple M3",
                    "cores": 8,
                    "memory_mb": 16384,
                    "disks": [{"mount": "/", "size_gb": 494.4, "free_gb": round(rng.uniform(60, 300), 1)}],
                }
                sw = MAC_APPS + [x for x in EXTRA_APPS.get(owner, []) if "Acrobat" in x[0] or "Zoom" in x[0]]
            elif server:
                os_ = {
                    "family": "windows",
                    "name": "Microsoft Windows Server 2022 Standard",
                    "version": "10.0.20348",
                    "build": "20348",
                }
                hw = {
                    "manufacturer": "Dell Inc.",
                    "model": "PowerEdge R760",
                    "chassis": "server",
                    "cpu": "Intel(R) Xeon(R) Silver 4410Y",
                    "cores": 48,
                    "memory_mb": 262144,
                    "disks": [
                        {"mount": "C:", "size_gb": 479.4, "free_gb": round(rng.uniform(90, 300), 1)},
                        {"mount": "D:", "size_gb": 3840.0, "free_gb": round(rng.uniform(300, 1900), 1)},
                    ],
                }
                sw = [
                    ("ESET Server Security", "11.0.12012.0", "ESET, spol. s r.o."),
                    ("Veeam Agent for Microsoft Windows", "6.2.0.121", "Veeam Software Group GmbH"),
                    ("Microsoft SQL Server 2022 (64-bit)", "16.0.1135.2", "Microsoft Corporation"),
                ]
                if "ERP" in it["name"]:
                    sw.append(("SAP Business One Server (64-bit)", "10.00.250", "SAP"))
            else:
                desktop = it["ci_type"] == "desktop"
                os_ = {
                    "family": "windows",
                    "name": "Microsoft Windows 11 Pro",
                    "version": "10.0.26100",
                    "build": "26100",
                }
                hw = {
                    "manufacturer": "Dell Inc." if desktop else "LENOVO",
                    "model": "OptiPlex 7020" if desktop else "21MC",
                    "chassis": "desktop" if desktop else "laptop",
                    "cpu": "Intel(R) Core(TM) i5-14500" if desktop else "Intel(R) Core(TM) Ultra 7 155U",
                    "cores": 20 if desktop else 14,
                    "memory_mb": 16384 if desktop else 32768,
                    "disks": [{"mount": "C:", "size_gb": 511.2, "free_gb": round(rng.uniform(25, 330), 1)}],
                }
                sw = WIN_APPS + EXTRA_APPS.get(owner, []) if owner else [x for x in WIN_APPS if "Zoom" not in x[0]]
            hw["serial"] = it["serial"]
            inv = {
                "agent_version": "1.0.0",
                "hostname": it["tag"] or it["name"],
                "os": os_,
                "hardware": hw,
                "network": [
                    {
                        "name": "Ethernet" if (server or it["ci_type"] == "desktop") else "Wi-Fi",
                        "mac": f"00:1b:21:{n:02x}:{n * 3 % 255:02x}:{n * 7 % 255:02x}",
                        "ipv4": [f"10.20.{4 if server else 8}.{20 + n}"],
                    }
                ],
                "last_user": None if server else (owner or "plant").split()[0].lower(),
                "uptime_seconds": rng.randint(3600, 86400 * 9),
                "software": [{"name": x, "version": v, "publisher": p} for x, v, p in sw],
            }
            Api.ok(anon.post("/api/v1/agent/enrol", json={"token": tok["token"], "inventory": inv}))
        return n

    # ------------------------------------------------------------ make it look lived-in
    def age(self, db: Session) -> None:
        now = desk.now()
        live = set(self.ticket_ids.values())
        hours = {
            "No Wi-Fi": 3.2,
            "Outlook keeps": 27,
            "VPN won't": 50,
            "Makati 3F": 30,
            "ERP month-end": 22,
            "Teams camera": 1.1,
            "Shared recruitment": 6,
            "Second monitor": 75,
            "New starter": 46,
            "Adobe Acrobat": 96,
            "Software or licence": 96,
            "Replacement accessory": 120,
            "AR ageing": 20,
        }
        latest = db.scalar(select(func.max(Ticket.number)))
        for t in db.scalars(select(Ticket).where((Ticket.number.in_(live)) | (Ticket.number == latest))).unique():
            h = next((v for k, v in hours.items() if t.title.startswith(k)), 2)
            delta = timedelta(hours=h)
            evs = db.scalars(select(TicketEvent).where(TicketEvent.ticket_id == t.id).order_by(TicketEvent.id)).all()
            life = delta * 0.85
            for i, e in enumerate(evs):
                e.created_at = now - delta + life * ((i + 1) / (len(evs) + 1))
            t.created_at = now - delta
            if t.first_response_at:
                t.first_response_at = min(
                    (e.created_at for e in evs if e.kind == "reply" and e.author_id != t.requester_id), default=None
                )
            if t.resolved_at:
                t.resolved_at = evs[-1].created_at if evs else now
            if t.sla_paused_at:
                t.sla_paused_at = max(e.created_at for e in evs if e.kind == "status")
            t.updated_at = max([t.created_at] + [e.created_at for e in evs])
            t.warned_at = None
            t.response_breached = t.resolve_breached = False
            desk.apply_sla(db, t)
            if t.first_response_at and t.response_due_at and t.first_response_at > t.response_due_at:
                t.response_breached = True
            if t.resolved_at and t.resolve_due_at and t.resolved_at > t.resolve_due_at:
                t.resolve_breached = True
        db.flush()
        desk.sla_watch(db)
        db.execute(update(Notification).values(created_at=now - timedelta(minutes=20)))
        for sql in AGE_SQL:
            db.execute(text(sql))
        db.commit()


def _pick(rng: random.Random, weighted: list[tuple[str, int]]) -> str:
    return rng.choices([k for k, _ in weighted], weights=[w for _, w in weighted])[0]


def main(argv: list[str] | None = None) -> int:
    ap = argparse.ArgumentParser(
        prog="backroom demo", description="Load the fictional TYCJdev company into an empty Backroom."
    )
    ap.add_argument("--days", type=int, default=90, help="days of ticket history to make up (default 90)")
    args = ap.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    from backroom.main import create_app

    with session_factory()() as db:
        if db.scalar(select(func.count()).select_from(User)):
            print(
                "This database already has people in it. The demo only loads into an empty Backroom, so nothing changed."
            )
            return 1
    app = create_app()
    for name in ("", "backroom", "backroom.http", "httpx", "httpx2"):
        logging.getLogger(name).setLevel(logging.WARNING)
    demo = Demo(app, datetime.now(TZ).date())
    steps = [
        ("Company, people and groups", demo.org),
        ("Devices, services and licences", demo.assets),
        ("Categories, catalogue, articles and rules", demo.desk_setup),
    ]
    for label, fn in steps:
        print(f"· {label}")
        fn()
    with session_factory()() as db:
        print(f"· {demo.history(db, args.days)} past tickets over {args.days} days")
    for label, fn in [
        ("Today's tickets", demo.tickets),
        ("Problems and changes", demo.itil),
        ("Agent reports", demo.agents),
    ]:
        print(f"· {label}")
        fn()
    with session_factory()() as db:
        demo.age(db)
    print("\nDone. Sign in as andrea@tycjdev.example with the password Backroom-demo-1.")
    print("Every demo account uses that password. Use a fresh database for real work.")
    return 0


AGE_SQL = [
    "update changes set actual_start = planned_start + interval '3 minutes', actual_end = planned_start + interval '41 minutes', updated_at = planned_start + interval '41 minutes' where status = 'completed'",
    "update changes set actual_start = planned_start + interval '12 minutes' where status = 'in_progress'",
    """update activities a set created_at = c.planned_start - interval '2 days' + (a.id - (select min(id) from activities x where x.entity='change' and x.entity_id=c.id)) * interval '20 minutes'
       from changes c where a.entity='change' and a.entity_id=c.id and c.status = 'completed'""",
    "update agents set enrolled_at = now() - (interval '1 day' * (12 + (id % 9))), last_report_at = now() - (interval '1 minute' * (20 + id * 37 % 600))",
    "update agents set last_report_at = now() - interval '5 days' where id in (select id from agents order by id desc limit 1)",
    "update configuration_items c set last_seen_at = a.last_report_at from agents a where a.ci_id = c.id",
    "update software_installs s set first_seen_at = a.enrolled_at, last_seen_at = a.last_report_at from agents a where a.ci_id = s.ci_id",
    "update software_installs s set first_seen_at = now() - interval '3 days' where name like 'Wireshark%'",
    "update automation_rules set last_run_at = now() - interval '3 hours 10 minutes', runs = runs + 40 + id * 17",
    "update audit_log set at = now() - interval '23 minutes' * (1 + (select max(id) from audit_log) - id)",
    "update kb_articles set views = greatest(views, (helpful + not_helpful) * 4 + 20 + id * 13), updated_at = now() - interval '1 day' * (6 + id * 9)",
    "update assignments a set checked_out_at = greatest(c.purchase_date + interval '9 days', now() - interval '700 days') from configuration_items c where c.id = a.ci_id and a.returned_at is null and c.purchase_date < current_date - 30",
    "update licence_seats set assigned_at = now() - interval '1 day' * (40 + id * 11 % 260)",
]

ARTICLES = [
    (
        "Connect to the VPN from home",
        "Network and Wi-Fi",
        "## Before you start\n\nYou need the **FortiClient** app. IT installs it on every company laptop.\n\n## Connect\n\n1. Open FortiClient from the Start menu.\n2. Pick **TYCJdev Remote**.\n3. Sign in with your usual email and password.\n4. Approve the prompt in **Microsoft Authenticator** on your phone.\n\n## If it won't connect\n\n- Check your home internet works without the VPN.\n- Restart FortiClient.\n- If it says *credential or SSLVPN configuration is wrong*, your password may have expired. Change it at the office or ask IT.\n",
    ),
    (
        "Reset your password",
        "Accounts and access",
        "You can reset your own password without calling IT.\n\n1. Go to **aka.ms/sspr** on any device.\n2. Enter your work email.\n3. Confirm with the Authenticator app or a text to your registered phone.\n4. Choose a new password: at least 14 characters, not one you've used before.\n\nYour laptop picks up the new password the next time it's on the office network or the VPN.\n",
    ),
    (
        "Add the Makati printer",
        "Printing",
        "## Windows\n\n1. Open **Settings › Bluetooth and devices › Printers and scanners**.\n2. Select **Add device**, then **Add manually**.\n3. Enter `\\\\print01\\MKT-3F-LaserJet` and select **Next**.\n\n## Mac\n\nOpen **System Settings › Printers**, select **+**, and pick **MKT-3F-LaserJet** from the list.\n",
    ),
    (
        "Outlook keeps asking for a password",
        "Email and calendar",
        "## Symptoms\n\nOutlook shows a sign-in window again and again, even after you type the right password.\n\n## Fix\n\n1. Close Outlook.\n2. Open **Credential Manager** from the Start menu.\n3. Under **Windows Credentials**, remove every entry that starts with `MicrosoftOffice`.\n4. Open Outlook and sign in once.\n\n## If that doesn't work\n\nRaise a ticket and mention this article. IT may need to reset your Office activation.\n",
    ),
    (
        "Book a meeting room with a screen",
        "Email and calendar",
        "Rooms with a screen show a TV icon in Outlook's Room Finder.\n\n1. Create a meeting in Outlook.\n2. Select **Room Finder** and pick **Makati 3F**.\n3. Rooms with screens: **Banaue**, **Taal**, **Apo**.\n",
    ),
    (
        "ERP server rebuild runbook",
        "ERP",
        "Internal steps for rebuilding SRV-ERP-01 from backup. Keep this out of the portal.\n\n1. Restore the latest Veeam backup to the standby host.\n2. Re-point DNS `erp.tycjdev.local`.\n3. Check the licence server is reachable before telling Finance.\n",
    ),
]

TITLES = {
    "Hardware": [
        ("Laptop won't charge", "The light on the charger stays off."),
        ("Keyboard keys sticking", "The E and R keys stick."),
        ("Laptop very slow after update", "Takes ten minutes to start since yesterday."),
        ("Docking station not detecting monitors", "Both screens stay black when I dock."),
        ("Headset microphone not working", "People can't hear me on calls."),
        ("Laptop fan is loud", "It sounds like a hairdryer all day."),
        ("Need a replacement mouse", "Scroll wheel is broken."),
        ("Screen has a dead line", "A vertical line down the middle of the screen."),
    ],
    "Accounts and access": [
        ("Locked out of my account", "Typed the wrong password too many times."),
        ("Need access to the Finance shared folder", "For the audit file."),
        ("New phone, need Authenticator moved", "Got a new phone over the weekend."),
        ("Access to the Sales dashboard", "Starting on the Cebu accounts."),
        ("Remove access for a leaver", "Last day was Friday."),
        ("Password expired while on leave", "Can't sign in after coming back."),
        ("Add me to the procurement distribution list", ""),
        ("Need admin rights to install a driver", "For the label printer."),
    ],
    "Email and calendar": [
        ("Outlook not syncing", "Emails from this morning aren't showing."),
        ("Can't open a shared calendar", "Says I don't have permission."),
        ("Mailbox almost full", "Getting warnings every hour."),
        ("Emails to a client bouncing", "Says the recipient's server rejected it."),
        ("Teams meeting link missing from invites", ""),
        ("Signature not showing on phone", ""),
    ],
    "Network and Wi-Fi": [
        ("Wi-Fi drops in the Makati 3F meeting rooms", "Every 20 minutes or so."),
        ("VPN disconnects every hour", "From home."),
        ("Internet very slow at Cebu office", "Pages take ages to load."),
        ("Can't reach the file server from the plant", ""),
        ("Guest Wi-Fi for visitors tomorrow", "Five visitors from the supplier."),
    ],
    "ERP": [
        ("ERP report times out", "The sales report never finishes."),
        ("Can't post invoices in SAP", "Error about the posting period."),
        ("SAP client crashes on start", "Since the update."),
        ("Need a new SAP user for the plant", ""),
    ],
    "Printing": [
        ("Printer offline on 3F", "Everyone's jobs are stuck."),
        ("Can't print to the plant label printer", ""),
        ("Printer prints blank pages", ""),
        ("Need toner for the Makati printer", ""),
    ],
}
REPLIES = [
    "On it now.",
    "Thanks, I've had a look and it's sorted. Try again and tell me if it comes back.",
    "I've reset it on our side. Can you try once more?",
    "Picked this up. I'll come by your desk in ten minutes.",
    "Done. You should have it within the hour.",
    "Fixed. It was a setting on the server.",
]
WIN_APPS = [
    ("Microsoft 365 Apps for business - en-us", "16.0.18129", "Microsoft Corporation"),
    ("Microsoft Edge", "131.0.2903.112", "Microsoft Corporation"),
    ("Google Chrome", "131.0.6778.205", "Google LLC"),
    ("Zoom Workplace (64-bit)", "6.3.1", "Zoom Video Communications, Inc."),
    ("FortiClient VPN", "7.4.0.1658", "Fortinet Technologies Inc"),
    ("ESET Endpoint Security", "11.1.2039.0", "ESET, spol. s r.o."),
    ("7-Zip 24.08 (x64)", "24.08", "Igor Pavlov"),
    ("Microsoft Teams", "24335.206.3315.4408", "Microsoft Corporation"),
]
MAC_APPS = [
    ("Slack", "4.41.105", "Slack Technologies, Inc."),
    ("Google Chrome", "131.0.6778.205", "Google LLC"),
    ("zoom.us", "6.3.1", "Zoom Video Communications, Inc."),
    ("Microsoft Excel", "16.92", "Microsoft Corporation"),
    ("Microsoft Word", "16.92", "Microsoft Corporation"),
    ("Microsoft Outlook", "16.92", "Microsoft Corporation"),
    ("FortiClient", "7.4.1", "Fortinet, Inc"),
    ("Figma", "124.7.4", "Figma, Inc."),
]
EXTRA_APPS = {
    "Bea Villanueva": [
        ("Adobe Acrobat (64-bit)", "24.005.20320", "Adobe"),
        ("SAP Business One Client (64-bit)", "10.00.250", "SAP"),
    ],
    "Carmina Ramos": [("Adobe Acrobat (64-bit)", "24.005.20320", "Adobe")],
    "Paolo Mendoza": [
        ("SAP Business One Client (64-bit)", "10.00.250", "SAP"),
        ("Adobe Acrobat (64-bit)", "24.004.20220", "Adobe"),
    ],
    "Rafael Cruz": [
        ("SAP Business One Client (64-bit)", "10.00.250", "SAP"),
        ("Adobe Acrobat (64-bit)", "24.005.20320", "Adobe"),
    ],
    "Andrei Castillo": [
        ("Adobe Acrobat (64-bit)", "24.005.20320", "Adobe"),
        ("SAP Business One Client (64-bit)", "10.00.250", "SAP"),
    ],
    "Marisol Dizon": [
        ("PuTTY release 0.82 (64-bit)", "0.82.0.0", "Simon Tatham"),
        ("Wireshark 4.4.2 x64", "4.4.2", "The Wireshark developer community"),
    ],
    "Joaquin Bautista": [
        ("PuTTY release 0.82 (64-bit)", "0.82.0.0", "Simon Tatham"),
        ("Wireshark 4.4.2 x64", "4.4.2", "The Wireshark developer community"),
        ("WinBox", "3.41", "MikroTik"),
    ],
    "Lea Santos": [
        ("PuTTY release 0.82 (64-bit)", "0.82.0.0", "Simon Tatham"),
        ("Veeam Backup & Replication Console", "12.2.0.334", "Veeam Software Group GmbH"),
    ],
}
