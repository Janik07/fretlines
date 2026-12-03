"""Ноты гитары, отделённой от «группы»: выдерживают ли модели работу разделителя.

К записи GuitarSet (игрок 05, которого модель Guitab не видела) подмешиваются барабаны, бас,
клавиши и «остальное» из разобранной песни, смесь делится на дорожки тем же Demucs, что в
разборе, и ноты гитарной дорожки сверяются с разметкой — рядом с нотами чистой записи.

Нужны GuitarSet (см. docs/benchmarks.md) и любая разобранная песня с дорожками FLAC, например
демо-песня (scripts/seed_demo.py):
    python scripts/guitarset_stem_bench.py storage/songs/<id>/stems/flac --files 12
"""

from __future__ import annotations

import argparse
import json
from collections import defaultdict
from collections.abc import Callable, Sequence
from pathlib import Path

import librosa
import numpy as np
import soundfile
from guitarset_tab_bench import ANNOTATIONS, TabNote, load

from fretlines_worker import separation, tabmodel
from fretlines_worker.audio import SAMPLE_RATE
from fretlines_worker.guitar import listen
from fretlines_worker.notes import SR as NOTES_SR

MODELS = ANNOTATIONS.parent.parent.parent / ".models"
Found = tuple[float, int, int, int]  # начало, высота, струна, лад


def matches(
    truth: Sequence[TabNote], found: Sequence[Found], ident: Callable[[Found], object]
) -> int:
    """Совпадения один к одному: то же ident, начало в пределах 50 мс; ближайшие пары первыми."""
    pairs = sorted(
        (abs(t[0] - f[0]), i, j)
        for i, t in enumerate(truth)
        for j, f in enumerate(found)
        if ident(t) == ident(f) and abs(t[0] - f[0]) <= 0.05
    )
    used_truth: set[int] = set()
    used_found: set[int] = set()
    for _, i, j in pairs:
        if i not in used_truth and j not in used_found:
            used_truth.add(i)
            used_found.add(j)
    return len(used_truth)


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("stems", type=Path, help="папка с drums/bass/piano/other .flac")
    parser.add_argument("--files", type=int, default=12)
    parser.add_argument("--json", type=Path)
    args = parser.parse_args()
    band = np.zeros((2, 0), dtype=np.float32)
    for name in ("drums", "bass", "piano", "other"):
        audio, rate = soundfile.read(args.stems / f"{name}.flac", dtype="float32", always_2d=True)
        if rate != SAMPLE_RATE:
            raise SystemExit(f"{name}.flac: нужна частота {SAMPLE_RATE}")
        part = audio.T[:2]
        size = max(band.shape[1], part.shape[1])
        band = np.pad(band, ((0, 0), (0, size - band.shape[1])))
        band = band + np.pad(part, ((0, 0), (0, size - part.shape[1])))
    files = sorted(ANNOTATIONS.glob("05_*.jams"))
    files = files[:: max(1, len(files) // args.files)][: args.files]
    totals: dict[tuple[str, str], list[int]] = defaultdict(lambda: [0, 0, 0])
    for number, path in enumerate(files, 1):
        _, truth, _, _ = load(path)
        wav = ANNOTATIONS.parent / "audio_mono-mic" / f"{path.stem}_mic.wav"
        guitar, _ = librosa.load(wav, sr=SAMPLE_RATE, mono=True)
        start = (number * 5 * SAMPLE_RATE) % max(1, band.shape[1] - guitar.size)
        backing = band[:, start : start + guitar.size]
        backing = np.pad(backing, ((0, 0), (0, guitar.size - backing.shape[1])))
        level = float(np.sqrt(np.mean(backing**2))) / max(float(np.sqrt(np.mean(guitar**2))), 1e-9)
        mix = (backing + np.stack([guitar, guitar]) * level * 0.8).astype(np.float32)
        mix /= max(1.0, float(np.abs(mix).max()))
        stem = separation._demucs(mix, "cpu", lambda _: None)["guitar"].mean(axis=0)
        for source, audio in (("clean", guitar), ("separated", stem)):
            mono = librosa.resample(audio, orig_sr=SAMPLE_RATE, target_sr=NOTES_SR)
            mono = mono.astype(np.float32)
            basic: list[Found] = [(e.start, e.pitch, 0, -1) for e in listen(mono)]
            placed: list[Found] = [
                (n.start, n.pitch, n.string, n.fret) for n in tabmodel.listen(mono, MODELS)
            ]
            checks: tuple[tuple[str, list[Found], Callable[[Found], object]], ...] = (
                ("basic-pitch pitch", basic, lambda n: n[1]),
                ("guitab pitch", placed, lambda n: n[1]),
                ("guitab string+fret", placed, lambda n: (n[2], n[3])),
            )
            for name, found, ident in checks:
                row = totals[source, name]
                row[0] += matches(truth, found, ident)
                row[1] += len(found)
                row[2] += len(truth)
        print(f"{number} из {len(files)}: {path.stem}", flush=True)
    report = {}
    for (source, name), (hit, found_count, truth_count) in sorted(totals.items()):
        precision, recall = hit / max(found_count, 1), hit / max(truth_count, 1)
        f1 = 2 * precision * recall / max(precision + recall, 1e-9)
        report[f"{source} {name}"] = round(f1, 3)
        print(f"{source:9s} {name:19s} P {precision:.3f} R {recall:.3f} F1 {f1:.3f}")
    if args.json:
        args.json.write_text(json.dumps(report, indent=2))


if __name__ == "__main__":
    main()
