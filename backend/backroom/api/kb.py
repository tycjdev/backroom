"""Knowledge base, notifications and the email outbox."""

from datetime import datetime
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import Field, field_validator
from sqlalchemy import func, literal_column, or_, select, update

from backroom.api.common import Page, Schema, paginate
from backroom.api.schemas_cmdb import Ref
from backroom.api.schemas_core import UserRef
from backroom.auth import DB, STAFF, CurrentUser, Principal, require
from backroom.errors import Problem, not_found
from backroom.models import Category, Email, KbArticle, KbVersion, Notification
from backroom.services import audit, desk

router = APIRouter(tags=["knowledge"])
Writer = Annotated[Principal, Depends(require("agent"))]
Admin = Annotated[Principal, Depends(require())]
KB_STATUSES = ("draft", "published", "archived")


class ArticleRow(Schema):
    id: int
    title: str
    status: str
    internal: bool
    category: Ref | None
    author: UserRef | None
    version: int
    views: int
    helpful: int
    not_helpful: int
    published_at: datetime | None
    updated_at: datetime
    excerpt: str = ""


class ArticleOut(ArticleRow):
    body: str


class ArticleIn(Schema):
    title: str = Field(min_length=3, max_length=200)
    body: str = Field(default="", max_length=200000)
    status: str = "draft"
    internal: bool = False
    category_id: int | None = None

    @field_validator("status")
    @classmethod
    def _s(cls, v: str) -> str:
        if v not in KB_STATUSES:
            raise ValueError("Status must be draft, published or archived")
        return v


class VersionOut(Schema):
    id: int
    version: int
    title: str
    body: str
    author: UserRef | None = None
    created_at: datetime


def _excerpt(body: str, n: int = 180) -> str:
    text = " ".join(line.lstrip("#>*-0123456789. ").strip() for line in body.splitlines() if line.strip())
    text = text.replace("**", "").replace("`", "")
    return text if len(text) <= n else text[: n - 1].rsplit(" ", 1)[0] + "…"


def _visible(p: Principal):
    """Staff see everything; everyone else sees published, public articles."""
    if p.has("admin", *STAFF):
        return None
    return (KbArticle.status == "published") & KbArticle.internal.is_(False)


def _row(a: KbArticle, out=ArticleRow) -> dict:
    return {**out.model_validate(a).model_dump(exclude={"excerpt"}), "excerpt": _excerpt(a.body)}


DOC = func.setweight(
    func.to_tsvector(literal_column("'english'"), func.coalesce(KbArticle.title, "")), literal_column("'A'::\"char\"")
).op("||")(
    func.setweight(
        func.to_tsvector(literal_column("'english'"), func.coalesce(KbArticle.body, "")),
        literal_column("'B'::\"char\""),
    )
)


@router.get("/kb", response_model=Page[ArticleRow])
def list_articles(
    db: DB,
    p: CurrentUser,
    q: str | None = None,
    status: str | None = None,
    category_id: int | None = None,
    sort: str = "updated",
    limit: int = 50,
    cursor: str | None = None,
) -> dict:
    stmt = select(KbArticle)
    vis = _visible(p)
    if vis is not None:
        stmt = stmt.where(vis)
    elif status:
        stmt = stmt.where(KbArticle.status == status)
    if category_id:
        stmt = stmt.where(KbArticle.category_id == category_id)
    if q and q.strip():
        query = func.websearch_to_tsquery(literal_column("'english'"), q.strip())
        stmt = stmt.where(or_(DOC.op("@@")(query), KbArticle.title.ilike(f"%{q.strip()}%")))
        stmt = stmt.order_by(func.ts_rank(DOC, query).desc(), KbArticle.helpful.desc(), KbArticle.id)
    elif sort == "popular":
        stmt = stmt.order_by((KbArticle.views + KbArticle.helpful * 3).desc(), KbArticle.id)
    else:
        stmt = stmt.order_by(KbArticle.updated_at.desc(), KbArticle.id)
    page = paginate(db, stmt, limit, cursor, ArticleOut)
    page["items"] = [{**r.model_dump(exclude={"body", "excerpt"}), "excerpt": _excerpt(r.body)} for r in page["items"]]
    return page


@router.get("/kb/suggest", response_model=list[ArticleRow])
def suggest(db: DB, p: CurrentUser, q: str) -> list[dict]:
    """Articles that might answer what someone is typing into a new ticket."""
    words = [w for w in q.split() if len(w) > 2][:12]
    if not words:
        return []
    terms = ["".join(ch for ch in w if ch.isalnum()) for w in words]
    terms = [t for t in terms if len(t) > 2]
    if not terms:
        return []
    query = func.to_tsquery(literal_column("'english'"), " | ".join(terms))
    score = func.ts_rank_cd(DOC, query)
    stmt = select(KbArticle, score.label("score")).where(KbArticle.status == "published", DOC.op("@@")(query))
    if not p.has("admin", *STAFF):
        stmt = stmt.where(KbArticle.internal.is_(False))
    rows = db.execute(stmt.order_by(score.desc()).limit(6)).unique().all()
    if not rows:
        return []
    # Cover density rewards several words close together; one stray shared word scores low and is dropped.
    floor = max(1.5, rows[0].score * 0.3)
    return [_row(r.KbArticle) for r in rows if r.score >= floor][:3]


def _get(db, article_id: int, p: Principal) -> KbArticle:
    a = db.get(KbArticle, article_id)
    if a is None:
        raise not_found("That article")
    if not p.has("admin", *STAFF) and (a.status != "published" or a.internal):
        raise not_found("That article")
    return a


@router.get("/kb/{article_id}", response_model=ArticleOut)
def read_article(article_id: int, db: DB, p: CurrentUser, view: bool = False) -> dict:
    a = _get(db, article_id, p)
    if view and a.status == "published":
        db.execute(update(KbArticle).where(KbArticle.id == a.id).values(views=KbArticle.views + 1))
        db.commit()
        db.refresh(a)
    return _row(a, ArticleOut)


def _check_category(db, category_id: int | None) -> None:
    if category_id is not None and db.get(Category, category_id) is None:
        raise Problem(
            422,
            "That category doesn't exist.",
            code="bad_reference",
            errors=[{"field": "category_id", "message": "Unknown category"}],
        )


@router.post("/kb", response_model=ArticleOut, status_code=201)
def create_article(body: ArticleIn, db: DB, p: Writer) -> dict:
    _check_category(db, body.category_id)
    a = KbArticle(
        title=body.title.strip(),
        body=body.body,
        status=body.status,
        internal=body.internal,
        category_id=body.category_id,
        author_id=p.id,
        version=1,
        published_at=desk.now() if body.status == "published" else None,
    )
    db.add(a)
    db.flush()
    db.add(KbVersion(article_id=a.id, version=1, title=a.title, body=a.body, author_id=p.id))
    audit.record(db, p, "create", "kb_article", a.id, f"Wrote article {a.title}")
    db.commit()
    db.refresh(a)
    return _row(a, ArticleOut)


@router.put("/kb/{article_id}", response_model=ArticleOut)
def update_article(article_id: int, body: ArticleIn, db: DB, p: Writer) -> dict:
    a = db.scalars(select(KbArticle).where(KbArticle.id == article_id).with_for_update(of=KbArticle)).unique().first()
    if a is None:
        raise not_found("That article")
    _check_category(db, body.category_id)
    before = audit.snapshot(a, ["title", "status", "internal", "category_id", "version"])
    text_changed = body.title.strip() != a.title or body.body != a.body
    a.title, a.body, a.internal, a.category_id = body.title.strip(), body.body, body.internal, body.category_id
    if body.status == "published" and a.status != "published":
        a.published_at = desk.now()
    a.status = body.status
    if text_changed:
        a.version += 1
        db.add(KbVersion(article_id=a.id, version=a.version, title=a.title, body=a.body, author_id=p.id))
    db.flush()
    b, after = audit.diff(before, audit.snapshot(a, list(before)))
    if after:
        audit.record(db, p, "update", "kb_article", a.id, f"Edited article {a.title}", b, after)
    db.commit()
    db.refresh(a)
    return _row(a, ArticleOut)


@router.get("/kb/{article_id}/versions", response_model=list[VersionOut])
def article_versions(article_id: int, db: DB, p: Annotated[Principal, Depends(require(*STAFF))]) -> list[KbVersion]:
    _get(db, article_id, p)
    return list(
        db.scalars(select(KbVersion).where(KbVersion.article_id == article_id).order_by(KbVersion.version.desc()))
    )


class Feedback(Schema):
    helpful: bool


@router.post("/kb/{article_id}/feedback", status_code=204)
def article_feedback(article_id: int, body: Feedback, db: DB, p: CurrentUser) -> None:
    a = _get(db, article_id, p)
    col = KbArticle.helpful if body.helpful else KbArticle.not_helpful
    db.execute(update(KbArticle).where(KbArticle.id == a.id).values({col.key: col + 1}))
    db.commit()


# ---- notifications -----------------------------------------------------------------------------


class NotificationOut(Schema):
    id: int
    kind: str
    title: str
    body: str | None
    link: str | None
    created_at: datetime
    read_at: datetime | None


@router.get("/notifications", response_model=Page[NotificationOut], tags=["notifications"])
def list_notifications(
    db: DB, p: CurrentUser, unread: bool = False, limit: int = 30, cursor: str | None = None
) -> dict:
    stmt = select(Notification).where(Notification.user_id == p.id)
    if unread:
        stmt = stmt.where(Notification.read_at.is_(None))
    return paginate(db, stmt.order_by(Notification.id.desc()), limit, cursor, NotificationOut)


@router.get("/notifications/unread-count", tags=["notifications"])
def unread_count(db: DB, p: CurrentUser) -> dict:
    n = db.scalar(
        select(func.count())
        .select_from(Notification)
        .where(Notification.user_id == p.id, Notification.read_at.is_(None))
    )
    return {"count": n or 0}


class MarkRead(Schema):
    ids: list[int] | None = None  # None marks everything read


@router.post("/notifications/read", status_code=204, tags=["notifications"])
def mark_read(body: MarkRead, db: DB, p: CurrentUser) -> None:
    stmt = update(Notification).where(Notification.user_id == p.id, Notification.read_at.is_(None))
    if body.ids is not None:
        stmt = stmt.where(Notification.id.in_(body.ids))
    db.execute(stmt.values(read_at=desk.now()))
    db.commit()


# ---- outbox ------------------------------------------------------------------------------------


class EmailOut(Schema):
    id: int
    to_addr: str
    subject: str
    body: str
    status: str
    error: str | None
    ticket_id: int | None
    created_at: datetime
    sent_at: datetime | None


@router.get("/emails", response_model=Page[EmailOut], tags=["notifications"])
def list_emails(db: DB, _: Admin, limit: int = 50, cursor: str | None = None) -> dict:
    return paginate(db, select(Email).order_by(Email.id.desc()), limit, cursor, EmailOut)
