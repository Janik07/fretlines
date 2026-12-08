"""Пальцы для вида «Гриф»: аккорды по модели руки, одиночные ноты — по положению руки."""

from arranger import arrange, arrangement_to_dict
from arranger.arrange import PlayerSetup
from arranger.fingers import DEAD, OPEN, beat_fingers
from arranger.model import TabBeat, TabNote, Transcription


def _beat(start: int, *spots: tuple[int, int], dead: bool = False) -> TabBeat:
    notes = tuple(TabNote(string, fret, 0, dead) for string, fret in spots)
    return TabBeat(start, 2, notes)


def test_open_chord_gets_its_usual_fingers() -> None:
    # Открытый C: x32010 — безымянный, средний, указательный; открытые струны без пальца.
    c_major = _beat(0, (5, 3), (4, 2), (3, 0), (2, 1), (1, 0))
    held = beat_fingers([c_major])[0]
    assert held.fingers == (3, 2, OPEN, 1, OPEN)
    assert held.barre is None


def test_barre_chord_reports_the_barre() -> None:
    f_major = _beat(0, (6, 1), (5, 3), (4, 3), (3, 2), (2, 1), (1, 1))
    held = beat_fingers([f_major])[0]
    assert held.barre == 1
    assert held.fingers[0] == 1
    assert held.fingers[-1] == 1
    assert sorted(set(held.fingers)) == [1, 2, 3, 4]


def test_single_notes_stay_under_one_hand_position() -> None:
    # Лады 5-7-8-5 на соседних струнах — одна позиция: 1-й, 3-й, 4-й, 1-й пальцы.
    line = [_beat(i * 2, spot) for i, spot in enumerate(((3, 5), (3, 7), (2, 8), (2, 5)))]
    assert [h.fingers for h in beat_fingers(line)] == [(1,), (3,), (4,), (1,)]
    assert {h.hand for h in beat_fingers(line)} == {5}


def test_hand_moves_only_as_far_as_it_must() -> None:
    line = [_beat(i * 2, spot) for i, spot in enumerate(((1, 5), (1, 10), (1, 12), (1, 3)))]
    held = beat_fingers(line)
    assert [h.fingers[0] for h in held] == [1, 4, 4, 1]
    assert [h.hand for h in held] == [5, 7, 9, 3]


def test_open_and_dead_notes_take_no_finger() -> None:
    held = beat_fingers([_beat(0, (6, 0)), _beat(2, (5, 0), (4, 0), dead=True)])
    assert held[0].fingers == (OPEN,)
    assert held[1].fingers == (DEAD, DEAD)


def test_arrangement_carries_beats_for_the_fretboard(song: Transcription) -> None:
    result = arrange(song, [PlayerSetup(id="p1", name="", roles=("rhythm",), difficulty="easy")])
    part = arrangement_to_dict(result)["parts"][0]
    beats = part["beats"]
    assert len(beats) == part["notes"]
    first = beats[0]
    assert first["start"] == 0
    assert first["stroke"] in ("down", "up")
    assert all(len(note) == 3 for note in first["notes"])
    # У каждой прижатой ноты есть палец, у открытой струны — нет.
    for string, fret, finger in first["notes"]:
        assert 1 <= string <= 6
        assert (finger == OPEN) == (fret == 0)
