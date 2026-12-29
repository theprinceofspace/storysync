from storysync.matching import best_match, title_score, authors_match


def r(title, author, **kw):
    return {"title": title, "author": {"authorName": author}, "foreignBookId": kw.pop("fid", "hc:" + title), **kw}


def test_titles_that_differ_only_in_formatting_match():
    assert title_score("The Way of Kings", "Way of Kings") == 1.0
    assert title_score("Dune: Deluxe Edition", "Dune") == 1.0
    assert title_score("Mistborn (Mistborn, #1)", "Mistborn") == 1.0
    assert title_score("Les Misérables", "Les Miserables") == 1.0
    assert title_score("Pride & Prejudice", "Pride and Prejudice") == 1.0


def test_different_books_dont_match():
    assert title_score("Dune", "Dune Messiah") < 0.88
    assert title_score("The Hobbit", "The Hobbit Companion") < 0.88


def test_author_names():
    assert authors_match("J.R.R. Tolkien", "J. R. R. Tolkien")
    assert authors_match("Martin Luther King Jr.", "Martin Luther King")
    assert not authors_match("Stephen King", "Stephen Fry")


def test_best_match_needs_title_and_author():
    book = {"title": "Project Hail Mary", "author": "Andy Weir"}
    assert best_match(book, [r("Project Hail Mary", "Someone Else")]) is None
    got = best_match(book, [r("Project Hail Mary: A Novel", "Andy Weir")])
    assert got and got["title"].startswith("Project Hail Mary")


def test_best_match_prefers_the_copy_in_your_library():
    book = {"title": "Circe", "author": "Madeline Miller"}
    remote = r("Circe", "Madeline Miller", fid="hc:1")
    local = r("Circe", "Madeline Miller", fid="hc:2", localAudiobookBooks=[{"id": 5, "monitored": False}])
    assert best_match(book, [remote, local])["foreignBookId"] == "hc:2"
