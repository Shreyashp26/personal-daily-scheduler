from datetime import datetime, timedelta


def test_blank_query_returns_all_notes(client, make_note):
    make_note("A")
    make_note("B")

    response = client.get("/personal-notes/search")

    assert response.status_code == 200
    assert len(response.json()) == 2


def test_search_matches_title_or_content_case_insensitive(client, make_note):
    make_note("Groceries", "milk and eggs")
    make_note("Gym plan", "Legs on Monday")
    make_note("Random", "nothing relevant")

    by_title = client.get("/personal-notes/search", params={"q": "GROCER"})
    by_content = client.get("/personal-notes/search", params={"q": "legs"})

    assert [n["title"] for n in by_title.json()] == ["Groceries"]
    assert [n["title"] for n in by_content.json()] == ["Gym plan"]


def test_no_match_returns_empty_list(client, make_note):
    make_note("Groceries", "milk")

    response = client.get("/personal-notes/search", params={"q": "zzz"})

    assert response.status_code == 200
    assert response.json() == []


def test_whitespace_only_query_means_no_filter(client, make_note):
    make_note("A")
    make_note("B")

    response = client.get("/personal-notes/search", params={"q": "   "})

    assert len(response.json()) == 2


def test_pinned_first_then_newest_first(client, make_note):
    now = datetime.utcnow()
    make_note("old", updated_at=now - timedelta(days=3))
    make_note("new", updated_at=now - timedelta(days=1))
    make_note("pinned-old", is_pinned=True, updated_at=now - timedelta(days=5))

    titles = [n["title"] for n in client.get("/personal-notes/search").json()]

    assert titles == ["pinned-old", "new", "old"]


def test_limit(client, make_note):
    for i in range(5):
        make_note(f"n{i}")

    response = client.get("/personal-notes/search", params={"limit": 3})

    assert len(response.json()) == 3


def test_limit_applies_after_ordering(client, make_note):
    now = datetime.utcnow()
    make_note("plain", updated_at=now)
    make_note("pinned", is_pinned=True, updated_at=now - timedelta(days=9))

    response = client.get("/personal-notes/search", params={"limit": 1})

    assert [n["title"] for n in response.json()] == ["pinned"]
