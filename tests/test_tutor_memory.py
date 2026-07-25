from focusflow.assistant import TutorMemory


def test_memory_compacts_every_ten_turns_and_clears():
    memory = TutorMemory()
    for number in range(10):
        memory.add(f"q{number}", f"a{number}")
    assert memory.should_summarize()
    memory.replace_with_summary("learner is studying networking")
    assert memory.turn_count == 0
    assert "networking" in memory.context()
    memory.clear()
    assert memory.summary == ""
    assert memory.turn_count == 0
