from sqlalchemy.orm import Session

from daylight.models.note import PersonalNote
from daylight.repositories import note_repository


def search_notes(
    db: Session,
    q: str | None = None,
    limit: int | None = None,
) -> list[PersonalNote]:
    """Clean up the search text, then ask the repository.

    - Strip whitespace from q; blank q means "no text filter".
    - Return whatever note_repository.search_notes returns.
    """
    if q is not None:
        q = q.strip()
        if not q:
            q = None

    return note_repository.search_notes(db, q=q, limit=limit)


def create_note(
    db: Session,
    title: str = "Untitled note",
    content: str = "",
    is_pinned: bool = False,
) -> PersonalNote:
    title = title.strip() or "Untitled note"

    note = PersonalNote(title=title, content=content, is_pinned=is_pinned)
    db.add(note)
    db.commit()
    db.refresh(note)
    return note
