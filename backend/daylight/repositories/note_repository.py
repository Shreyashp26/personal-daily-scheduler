from sqlalchemy.orm import Session
from sqlalchemy import or_
from daylight.models.note import PersonalNote


def search_notes(
    db: Session,
    q: str | None = None,
    limit: int | None = None,
) -> list[PersonalNote]:

    query = db.query(PersonalNote)

    # Filter by title OR content when a search term exists
    if q:
        search_term = f"%{q}%"

        query = query.filter(
            or_(
                PersonalNote.title.ilike(search_term),
                PersonalNote.content.ilike(search_term)
            )
        )

    # Pinned notes first, then recently updated notes
    query = query.order_by(
        PersonalNote.is_pinned.desc(),
        PersonalNote.updated_at.desc()
    )

    # Apply limit only when provided
    if limit is not None:
        query = query.limit(limit)

    return query.all()
