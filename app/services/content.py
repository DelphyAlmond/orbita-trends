"""Publication/user catalog: local mirror with read-only fallback to Orbita."""

from __future__ import annotations

from sqlalchemy.orm import Session

from ..config import settings
from ..models import Post, User
from .errors import NotFoundError
from .orbita import OrbitaSource, html_to_text

_orbita = OrbitaSource()


def resolve_post(db: Session, post_id: int) -> Post:
    post = db.get(Post, post_id)
    if post is not None and (post.body_md or "").strip():
        return post
    if _orbita.available:
        remote = _orbita.fetch_post(post_id)
        if remote is not None:
            if post is None:
                post = Post(
                    id=remote.id,
                    author_id=remote.author_id,
                    title=remote.title,
                    body_md=remote.body_md,
                    category=remote.category,
                    status=remote.status,
                    published_at=remote.published_at,
                    source="orbita",
                )
                db.add(post)
            else:
                post.title = post.title or remote.title
                post.author_id = post.author_id or remote.author_id
                post.body_md = post.body_md or remote.body_md
                post.category = post.category or remote.category
                post.source = "orbita"
            db.flush()
            return post
    if post is not None:
        return post
    raise NotFoundError(f"Публикация post_id={post_id} не найдена в хранилище блога")


def resolve_user(db: Session, user_id: int) -> User:
    user = db.get(User, user_id)
    if user is not None:
        return user
    if _orbita.available:
        remote = _orbita.fetch_user(user_id)
        if remote is not None:
            user = User(id=remote.id, login=remote.login, role=remote.role)
            db.add(user)
            db.flush()
            return user
    raise NotFoundError(f"Пользователь user_id={user_id} не найден в блоге")


def import_orbita_reference(db: Session, orbita: OrbitaSource | None = None) -> dict:
    """Copy Orbita users and posts into the module's local mirror (read-only source)."""
    source = orbita or _orbita
    if not source.available:
        raise NotFoundError(f"База Orbita недоступна: {source.path}")
    users_added = 0
    posts_added = 0
    users_updated = 0
    posts_updated = 0
    for remote in source.list_users():
        local = db.get(User, remote.id)
        if local is None:
            db.add(User(id=remote.id, login=remote.login, role=remote.role))
            users_added += 1
        elif local.login != remote.login or local.role != remote.role:
            local.login = remote.login
            local.role = remote.role
            users_updated += 1
    for remote in source.list_posts():
        local = db.get(Post, remote.id)
        body = remote.body_md or ""
        if local is None:
            db.add(
                Post(
                    id=remote.id,
                    author_id=remote.author_id,
                    title=remote.title,
                    body_md=body,
                    category=remote.category,
                    status=remote.status,
                    published_at=remote.published_at,
                    source="orbita",
                )
            )
            posts_added += 1
        elif local.body_md != body or local.title != remote.title:
            local.title = remote.title
            local.body_md = body
            local.category = remote.category
            local.status = remote.status
            local.published_at = remote.published_at
            local.source = "orbita"
            posts_updated += 1
    db.commit()
    return {
        "orbita_db": str(source.path),
        "users_added": users_added,
        "users_updated": users_updated,
        "posts_added": posts_added,
        "posts_updated": posts_updated,
    }
