"""Аккорды разбора против разметки GuitarSet: 180 записей аккомпанемента одной гитары.

Гармония считается тем же кодом, что в разборе песни (CQT и ноты Basic Pitch по долям).
Доли берём из разметки, чтобы мерить сами аккорды, а не поиск ритма. Баса в записях нет —
вместо басовой дорожки подаём ту же гитару; в настоящей песне основной тон подсказывает бас.

Сравниваем по времени: какую долю длительности размеченных аккордов мы назвали верно —
по основному тону и по основному тону вместе с ладом (мажор или минор; септаккорды считаются
по своему трезвучию, уменьшённые и полууменьшённые не учитываются).

Данные (CC BY 4.0, в репозиторий не входят) — см. docs/benchmarks.md:
    .bench/guitarset/annotation/*.jams
    .bench/guitarset/audio_mono-mic/*.wav

Запуск:
    python scripts/guitarset_chords_bench.py
"""

from __future__ import annotations

import argparse
import json
from collections import Counter
from pathlib import Path

import librosa
import numpy as np

from arranger.theory import Chord, parse_pc
from fretlines_worker.grid import BeatGrid
from fretlines_worker.harmony import ANALYSIS_SR, analyze
from fretlines_worker.notes import posteriors

ROOT = Path(__file__).resolve().parent.parent / ".bench" / "guitarset"
STYLES = {"BN": "Босса-нова", "Funk": "Фанк", "Jazz": "Джаз", "Rock": "Рок", "SS": "Авторская"}
MAJOR = {"maj", "7", "maj7", "sus2", "sus4", "aug", "6", "9", "maj6"}
MINOR = {"min", "min7", "min6"}
Label = tuple[int, str]  # основной тон и лад


def reference(label: str) -> Label | None:
    """«D#:min7» → (3, "min"); без аккорда и уменьшённые — None."""
    root, _, quality = label.partition(":")
    quality = quality.split("/")[0].split("(")[0]
    if not root or root == "N" or quality not in MAJOR | MINOR:
        return None
    return parse_pc(root[0], root[1:]), "maj" if quality in MAJOR else "min"  # type: ignore[arg-type]


def ours(chord: Chord) -> Label:
    if chord.quality in ("min", "min7"):
        return chord.root, "min"
    return chord.root, "maj" if chord.quality in ("maj", "7", "maj7", "sus2", "sus4") else "other"


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--every", type=int, default=1, help="брать каждую N-ю запись")
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    files = sorted((ROOT / "annotation").glob("*_comp.jams"))[:: args.every]
    if not files:
        raise SystemExit(f"Нет разметки GuitarSet в {ROOT}")
    seconds: Counter[str] = Counter()
    root_ok: Counter[str] = Counter()
    both_ok: Counter[str] = Counter()
    for path in files:
        data = json.loads(path.read_text(encoding="utf-8"))
        style = path.stem.split("_")[1].split("-")[0].rstrip("0123456789")
        marks = next(a["data"] for a in data["annotations"] if a["namespace"] == "beat_position")
        beats = [float(m["time"]) for m in marks]
        downbeats = [float(m["time"]) for m in marks if int(m["value"]["position"]) == 1]
        wav = ROOT / "audio_mono-mic" / f"{path.stem}_mic.wav"
        audio, _ = librosa.load(wav, sr=ANALYSIS_SR, mono=True)
        audio = audio.astype(np.float32)
        grid = BeatGrid.build(beats, downbeats, audio.size / ANALYSIS_SR)
        harmony = analyze(audio, audio, grid, posteriors(audio))
        times = np.asarray(grid.times)
        index = np.arange(times.size)
        found = [
            (float(np.interp(c.start, index, times)), float(np.interp(c.end, index, times)), c)
            for c in harmony.chords
        ]
        for span in next(a["data"] for a in data["annotations"] if a["namespace"] == "chord"):
            ref = reference(span["value"])
            if ref is None:
                continue
            start, end = float(span["time"]), float(span["time"] + span["duration"])
            for key in (style, "all"):
                seconds[key] += end - start
            for chord_start, chord_end, chord in found:
                overlap = min(end, chord_end) - max(start, chord_start)
                if overlap <= 0:
                    continue
                root, kind = ours(chord.chord)
                for key in (style, "all"):
                    root_ok[key] += overlap * (root == ref[0])
                    both_ok[key] += overlap * ((root, kind) == ref)
    report = {}
    for key in [*STYLES, "all"]:
        if not seconds[key]:
            continue
        report[key] = {
            "seconds": round(seconds[key]),
            "root": round(root_ok[key] / seconds[key], 3),
            "root_and_mode": round(both_ok[key] / seconds[key], 3),
        }
        print(
            f"{STYLES.get(key, 'Все записи')}: основной тон {root_ok[key] / seconds[key]:.1%}, "
            f"тон и лад {both_ok[key] / seconds[key]:.1%} ({seconds[key] / 60:.0f} мин)"
        )
    if args.json:
        args.json.write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
