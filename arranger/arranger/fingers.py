"""Каким пальцем брать каждую ноту партии — для вида «Гриф».

Созвучия (от двух прижатых нот) раскладываются по той же строгой модели руки, что и
аппликатуры аккордов: указательный на нижнем ладу (баррэ, если там несколько струн),
остальным нотам — по пальцу. Одиночные ноты берутся пальцем по положению руки: она стоит на
месте, пока нота под одним из четырёх пальцев, и сдвигается ровно настолько, чтобы достать.
Это расчёт удобной постановки, а не то, как играл гитарист в записи.
"""

from __future__ import annotations

from collections.abc import Sequence
from dataclasses import dataclass

from arranger.model import TabBeat
from arranger.voicings import _hand

OPEN = 0  # открытая струна — палец не нужен
DEAD = -1  # глухая нота


@dataclass(frozen=True, slots=True)
class BeatFingers:
    fingers: tuple[int, ...]  # по нотам события: 1–4, OPEN или DEAD
    barre: int | None = None  # лад баррэ, если указательный лежит на нескольких струнах
    hand: int = 0  # лад указательного пальца после этого события; 0 — рука ещё не стояла


def beat_fingers(beats: Sequence[TabBeat], strings: int = 6) -> list[BeatFingers]:
    """Пальцы для каждого события партии, по порядку нот в событии."""
    out: list[BeatFingers] = []
    hand = 0
    for beat in beats:
        fretted = [n for n in beat.notes if n.fret > 0 and not n.dead]
        by_string: dict[int, int] = {}
        barre: int | None = None
        if len(fretted) >= 2:
            frets: list[int | None] = [None] * strings
            for note in beat.notes:
                if not note.dead and 1 <= note.string <= strings:
                    frets[note.string - 1] = note.fret
            held = _hand(tuple(frets))
            low = min(n.fret for n in fretted)
            if held is not None:
                placed, barre = held
                by_string = {i + 1: f for i, f in enumerate(placed) if f}
            else:  # так рукой не взять — показываем хотя бы порядок пальцев по ладам
                by_string = {n.string: min(4, n.fret - low + 1) for n in fretted}
            hand = low
        elif fretted:
            fret = fretted[0].fret
            if hand == 0 or fret < hand:
                hand = fret
            elif fret > hand + 3:
                hand = fret - 3
            by_string = {fretted[0].string: fret - hand + 1}
        fingers = tuple(
            DEAD if note.dead else OPEN if note.fret == 0 else by_string.get(note.string, 1)
            for note in beat.notes
        )
        out.append(BeatFingers(fingers, barre, hand))
    return out
