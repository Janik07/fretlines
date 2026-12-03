"""Модель, которая слышит струну и лад: разбор её ответа и перевод нот в доли. Без весов и сети."""

from pathlib import Path

import numpy as np
import pytest

from fretlines_worker import guitar, tabmodel
from fretlines_worker.grid import BeatGrid

FRAMES = 200


def _silence() -> tuple[np.ndarray, np.ndarray]:
    tab = np.zeros((FRAMES, 6, tabmodel.N_CLASSES), dtype=np.float32)
    tab[:, :, 0] = 1.0  # все струны молчат
    return tab, np.zeros((FRAMES, 6), dtype=np.float32)


def _play(tab: np.ndarray, onset: np.ndarray, string: int, fret: int, start: int, end: int) -> None:
    column = tabmodel.STRINGS.index(string)
    tab[start:end, column, :] = 0.0
    tab[start:end, column, fret + 1] = 1.0
    onset[start, column] = 0.9


def test_note_is_read_with_its_string_and_fret() -> None:
    tab, onset = _silence()
    _play(tab, onset, string=2, fret=10, start=20, end=60)
    notes = tabmodel.extract_notes(tab, onset)
    assert [(n.string, n.fret, n.pitch) for n in notes] == [(2, 10, 69)]
    assert notes[0].start == pytest.approx(20 / tabmodel.FPS)
    assert notes[0].end == pytest.approx(60 / tabmodel.FPS)


def test_same_pitch_on_two_strings_is_one_note() -> None:
    # A4 разом на второй струне (10-й лад) и на первой (5-й): остаётся та, где лад увереннее.
    tab, onset = _silence()
    _play(tab, onset, string=2, fret=10, start=20, end=60)
    _play(tab, onset, string=1, fret=5, start=21, end=60)
    tab[21:60, tabmodel.STRINGS.index(1), 6] = 0.6
    tab[21:60, tabmodel.STRINGS.index(1), 7] = 0.4
    notes = tabmodel.extract_notes(tab, onset)
    assert [(n.string, n.fret) for n in notes] == [(2, 10)]


def test_weak_attack_inside_a_ringing_note_does_not_split_it() -> None:
    tab, onset = _silence()
    _play(tab, onset, string=3, fret=7, start=10, end=90)
    onset[50, tabmodel.STRINGS.index(3)] = 0.5  # выше порога атаки, но ниже порога повтора
    assert len(tabmodel.extract_notes(tab, onset)) == 1
    onset[50, tabmodel.STRINGS.index(3)] = 0.9  # уверенная атака — это новая нота
    assert len(tabmodel.extract_notes(tab, onset)) == 2


def test_change_of_fret_without_attack_starts_a_new_note() -> None:
    # Хаммер: лад на той же струне сменился без атаки.
    tab, onset = _silence()
    _play(tab, onset, string=1, fret=5, start=10, end=40)
    column = tabmodel.STRINGS.index(1)
    tab[40:80, column, :] = 0.0
    tab[40:80, column, 8] = 1.0
    assert [(n.string, n.fret) for n in tabmodel.extract_notes(tab, onset)] == [(1, 5), (1, 7)]


def test_placed_notes_come_out_in_beats(monkeypatch: pytest.MonkeyPatch) -> None:
    heard = [
        tabmodel.PlacedNote(1.0, 1.4, 69, 2, 10, 0.9),
        tabmodel.PlacedNote(1.5, 1.9, 71, 2, 12, 0.5),
    ]
    monkeypatch.setattr(tabmodel, "listen", lambda audio, models_dir: heard)
    grid = BeatGrid.build([i * 0.5 for i in range(16)], [0.0, 2.0, 4.0, 6.0], 8.0)
    notes = guitar.transcribe_placed(np.zeros(44_100, dtype=np.float32), grid, Path("unused"))
    assert [(n.start, n.pitch, n.string, n.fret) for n in notes] == [
        (2.0, 69, 2, 10),
        (3.0, 71, 2, 12),
    ]
    assert notes[0].velocity > notes[1].velocity


def test_real_weights_load_and_answer_if_they_are_here() -> None:
    models = Path(__file__).resolve().parents[2] / ".models"
    if not (models / "guitab" / "guitab_e25.safetensors").exists():
        pytest.skip("веса Guitab не скачаны (режим выключен)")
    seconds = np.arange(tabmodel.SR * 2) / tabmodel.SR
    tone = (0.4 * np.sin(2 * np.pi * 220.0 * seconds) * np.exp(-2.0 * seconds)).astype(np.float32)
    for note in tabmodel.listen(tone, models):
        assert 1 <= note.string <= 6
        assert 0 <= note.fret <= 19
        assert note.pitch == tabmodel.OPEN_PITCH[note.string] + note.fret
