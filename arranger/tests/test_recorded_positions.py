"""Партия «как в записи», когда модель слышит не только высоту ноты, но и струну с ладом."""

from dataclasses import replace

from arranger import arrange
from arranger.arrange import PlayerSetup
from arranger.model import STEPS_PER_BEAT, Note, Transcription

OPEN = {6: 40, 5: 45, 4: 50, 3: 55, 2: 59, 1: 64}


def _placed(start: float, string: int, fret: int, duration: float = 0.45) -> Note:
    return Note(start, duration, OPEN[string] + fret, 90, string, fret)


def _tab(
    song: Transcription, notes: list[Note], level: str, **setup: object
) -> list[list[tuple[int, int]]]:
    """(лад, струна) каждой ноты первого такта, по событиям."""
    player = PlayerSetup(id="p1", name="", roles=("original",), difficulty=level, **setup)  # type: ignore[arg-type]
    part = arrange(replace(song, guitar=tuple(notes), guitar_source="guitar"), [player]).parts[0]
    return [
        sorted((n.fret, n.string) for n in b.notes)
        for b in part.beats
        if b.start < 4 * STEPS_PER_BEAT
    ]


def test_note_keeps_its_place_in_the_saved_analysis(song: Transcription) -> None:
    tx = replace(song, guitar=(_placed(0.0, 2, 10), Note(1.0, 0.5, 60, 90)))
    data = tx.to_dict()
    assert data["guitar"][0]["string"] == 2
    assert data["guitar"][0]["fret"] == 10
    assert "string" not in data["guitar"][1]  # старый формат не меняется
    assert Transcription.from_dict(data).guitar == tx.guitar


def test_riff_is_written_where_it_was_played(song: Transcription) -> None:
    # Мелодия мимо аккорда на второй струне у 10-го лада: без подсказки мы взяли бы её иначе.
    line = [(2, 10), (2, 12), (2, 10), (2, 11), (2, 8), (3, 9), (2, 8), (2, 10)]
    notes = [_placed(i * 0.5, string, fret) for i, (string, fret) in enumerate(line)]
    for level in ("full", "medium"):
        assert _tab(song, notes, level) == [[(fret, string)] for string, fret in line], level


def test_place_is_used_only_where_it_gives_the_same_pitch(song: Transcription) -> None:
    line = [(6, 3), (6, 5), (5, 2), (5, 3), (6, 3), (6, 5), (5, 5), (5, 3)]
    notes = [_placed(i * 0.5, string, fret) for i, (string, fret) in enumerate(line)]
    pitches = [OPEN[string] + fret for string, fret in line]
    # Drop D: шестая струна настроена ниже, тот же лад дал бы другую ноту — берём ноту иначе.
    dropped = _tab(song, notes, "full", tuning="drop-d")
    assert dropped[0] != [(3, 6)]
    assert dropped[2] == [(2, 5)]
    # Другой строй, каподастр или транспонирование: высоты те же, что в записи.
    for setup in ({"tuning": "drop-d"}, {"capo": 2}):
        player = PlayerSetup(id="p1", name="", roles=("original",), difficulty="full", **setup)  # type: ignore[arg-type]
        tx = replace(song, guitar=tuple(notes), guitar_source="guitar")
        part = arrange(tx, [player]).parts[0]
        bar = [b for b in part.beats if b.start < 4 * STEPS_PER_BEAT]
        assert [b.notes[0].pitch for b in bar] == pitches, setup
    up = arrange(
        replace(song, guitar=tuple(notes), guitar_source="guitar"),
        [PlayerSetup(id="p1", name="", roles=("original",), difficulty="full")],
        transpose=2,
    ).parts[0]
    assert [b.notes[0].pitch for b in up.beats[:8]] == [p + 2 for p in pitches]


def test_wide_stretch_from_the_model_is_not_trusted(song: Transcription) -> None:
    # Двойная нота с растяжкой в семь ладов — так рукой не взять: раскладываем сами.
    notes = [
        _placed(i * 1.0 + k * 0.01, s, f)
        for i in range(4)
        for k, (s, f) in enumerate(((1, 2), (2, 9)))
    ]
    for pair in _tab(song, notes, "full"):
        frets = [fret for fret, _ in pair if fret > 0]
        assert len(pair) == 2
        assert not frets or max(frets) - min(frets) < 4


def test_full_level_plays_the_stroke_as_heard_and_medium_the_whole_shape(
    song: Transcription,
) -> None:
    # Бой по C на восьмом ладу, слышны четыре тонкие струны из шести.
    stroke = ((4, 10), (3, 9), (2, 8), (1, 8))
    notes = [_placed(i * 0.5 + k * 0.01, s, f) for i in range(8) for k, (s, f) in enumerate(stroke)]
    literal = sorted((fret, string) for string, fret in stroke)
    assert _tab(song, notes, "full") == [literal] * 8
    whole = _tab(song, notes, "medium")
    assert all(len(beat) >= 3 for beat in whole)
    # Аккорд целиком, но там же, где его держит гитарист: услышанные струны на своих ладах.
    assert all(set(literal) <= set(beat) for beat in whole if len(beat) >= 5)
    assert any(len(beat) >= 5 for beat in whole)
