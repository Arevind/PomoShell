from focusflow.rag import StudyRag


def test_chunks_overlap_and_supported_text_source(tmp_path):
    source = tmp_path / "notes.md"
    source.write_text("important concept " * 200, encoding="utf-8")
    assert "important concept" in StudyRag._read(source)
    chunks = StudyRag._chunks("x" * 2000)
    assert len(chunks) > 2
    assert all(len(chunk) <= 900 for chunk in chunks)


def test_rejects_unsupported_source(tmp_path):
    source = tmp_path / "notes.csv"
    source.write_text("a,b", encoding="utf-8")
    try:
        StudyRag._read(source)
    except ValueError as error:
        assert "Unsupported" in str(error)
    else:
        raise AssertionError("Expected unsupported source error")
