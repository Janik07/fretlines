"""Ноты гитары сразу со струной и ладом — модель Guitab (Daniele Morotti).

Модель и разбор её ответа перенесены из https://github.com/DanieleMorotti/guitab (guitab/model.py,
guitab/audio.py, guitab/inference.py; только то, что нужно для распознавания) с типами и
русскими комментариями. Исходный код — под лицензией MIT:

    MIT License. Copyright (c) 2026 Daniele Morotti

    Permission is hereby granted, free of charge, to any person obtaining a copy of this software
    and associated documentation files (the "Software"), to deal in the Software without
    restriction, including without limitation the rights to use, copy, modify, merge, publish,
    distribute, sublicense, and/or sell copies of the Software, and to permit persons to whom the
    Software is furnished to do so, subject to the following conditions: The above copyright
    notice and this permission notice shall be included in all copies or substantial portions of
    the Software. THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND.

Веса (вариант E25, 24 МБ) в репозиторий не входят и скачиваются при первом включении режима.
Они обучены на GuitarSet, GAPS и SynthTab и распространяются под CC BY-NC-SA 4.0 — только для
личного и исследовательского использования, не для коммерческого.

Как устроено: лог-CQT (36 полос на октаву от E1) → стопка гармоник → свёртки → трансформер →
на каждый кадр и каждую струну: молчит или лад 0–19, плюс вероятность атаки. Модель рассчитана
на стандартный строй; по обучению — акустика, на чистой электрогитаре высоты слышит почти так же,
струны — хуже.
"""

from __future__ import annotations

import hashlib
import json
import logging
import math
import urllib.request
from dataclasses import dataclass
from functools import cache
from pathlib import Path
from typing import Any

import numpy as np
from numpy.typing import NDArray

log = logging.getLogger("fretlines.tabmodel")

NAME = "guitab-e25"
# Версия репозитория весов закреплена, файл сверяется по SHA-256.
WEIGHTS_URL = (
    "https://huggingface.co/danmor/guitab/resolve/"
    "883d88c9f134ca8a0db3659fc26656fd027407eb/guitab_e25.safetensors"
)
WEIGHTS_BYTES = 24_776_472
WEIGHTS_SHA256 = "9b25c6361062e6b40e4d5bb0122141b73e5e1fa82bfd850fb18575e4f3089076"

SR = 22_050
HOP = 256
FPS = SR / HOP
N_BINS = 288
BINS_PER_OCTAVE = 36
BASE_BIN = 36  # E2 в CQT, которая начинается с E1
N_PITCH_BINS = 144
HARMONICS = (0.5, 1, 2, 3, 4, 5)
STRINGS = (6, 5, 4, 3, 2, 1)  # порядок столбцов в ответе модели: от шестой струны к первой
OPEN_PITCH = {6: 40, 5: 45, 4: 50, 3: 55, 2: 59, 1: 64}
N_CLASSES = 21  # струна молчит или лад 0..19
WINDOW = 432  # кадров на окно (5 с) и шаг окна
WINDOW_HOP = 288
# Настройки разбора ответа: подобраны автором на проверочном игроке GuitarSet, порог атаки 0.45 —
# собственный для E25 (записан в файле весов).
ONSET = 0.45
FRAME = 0.6
FRET_FRAMES = 3
LEGATO = 8
DEDUP = 4
REATTACK = 0.75


@dataclass(frozen=True, slots=True)
class PlacedNote:
    start: float  # секунды
    end: float
    pitch: int
    string: int  # 1 — тонкая
    fret: int
    score: float  # уверенность в атаке, 0..1


def weights_path(models_dir: Path) -> Path:
    """Файл весов; при первом обращении скачивается (24 МБ) и сверяется по SHA-256."""
    path = models_dir / "guitab" / "guitab_e25.safetensors"
    if path.exists() and path.stat().st_size == WEIGHTS_BYTES:
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    log.info("скачиваю веса Guitab E25 (24 МБ, лицензия CC BY-NC-SA 4.0)")
    tmp = path.with_suffix(".part")
    request = urllib.request.Request(WEIGHTS_URL, headers={"User-Agent": "Fretlines/0.4"})
    digest = hashlib.sha256()
    with urllib.request.urlopen(request, timeout=120) as response, tmp.open("wb") as out:
        while chunk := response.read(1 << 20):
            digest.update(chunk)
            out.write(chunk)
    if tmp.stat().st_size != WEIGHTS_BYTES or digest.hexdigest() != WEIGHTS_SHA256:
        tmp.unlink(missing_ok=True)
        raise OSError("веса Guitab скачались не целиком или не совпали по контрольной сумме")
    tmp.replace(path)
    return path


@cache
def _model(weights: str) -> Any:  # noqa: ANN401 — модуль PyTorch
    import torch
    from safetensors import safe_open
    from safetensors.torch import load_file
    from torch import nn
    from torch.nn import functional

    def conv_block(cin: int, cout: int) -> nn.Sequential:
        return nn.Sequential(nn.Conv2d(cin, cout, 3, padding=1), nn.BatchNorm2d(cout), nn.GELU())

    class TabModel(nn.Module):
        """Вариант «small» из Guitab: свёртки 64-128-256, трансформер 4 слоя шириной 256."""

        def __init__(self, dropout: float = 0.1, max_len: int = 4096) -> None:
            super().__init__()
            c1, c2, c3, d = 64, 128, 256, 256
            self.shifts = [round(BINS_PER_OCTAVE * math.log2(h)) for h in HARMONICS]
            self.cnn = nn.Sequential(
                conv_block(len(HARMONICS), c1),
                conv_block(c1, c1),
                nn.MaxPool2d((1, 3)),  # 144 полосы → 48 полутонов
                conv_block(c1, c2),
                conv_block(c2, c2),
                nn.MaxPool2d((1, 2)),
                conv_block(c2, c3),
                conv_block(c3, c3),
                nn.MaxPool2d((1, 2)),
                nn.Dropout(dropout),
            )
            self.proj = nn.Linear(c3 * 12, d)
            self.pos = nn.Parameter(torch.zeros(1, max_len, d))
            layer = nn.TransformerEncoderLayer(
                d, 4, 4 * d, dropout, activation="gelu", batch_first=True, norm_first=True
            )
            self.encoder = nn.TransformerEncoder(layer, 4, enable_nested_tensor=False)
            self.norm = nn.LayerNorm(d)
            self.tab_head = nn.Linear(d, 6 * N_CLASSES)
            self.onset_head = nn.Linear(d, 6)
            self.pitch_head = nn.Linear(d, N_PITCH_BINS // 3)  # вспомогательная, нужна для весов

        def forward(self, x: torch.Tensor) -> tuple[torch.Tensor, torch.Tensor]:
            b, t, _ = x.shape
            # Стопка гармоник: [B, T, 288] → [B, 6, T, 144], обертоны ноты встают друг над другом.
            pad = functional.pad(x, (0, max(self.shifts) + BASE_BIN + N_PITCH_BINS - x.shape[-1]))
            stack = torch.stack(
                [pad[..., BASE_BIN + s : BASE_BIN + s + N_PITCH_BINS] for s in self.shifts], dim=1
            )
            h = self.cnn(stack).permute(0, 2, 1, 3).reshape(b, t, -1)
            h = self.norm(self.encoder(self.proj(h) + self.pos[:, :t]))
            return self.tab_head(h).view(b, t, 6, N_CLASSES), self.onset_head(h)

    with safe_open(weights, "pt") as file:
        meta = {key: json.loads(value) for key, value in (file.metadata() or {}).items()}
    if meta.get("size") != "small":
        raise ValueError(f"веса Guitab не того варианта: {meta.get('size')}")
    model = TabModel()
    model.load_state_dict(load_file(weights))
    model.eval()
    return model


def features(audio: NDArray[np.float32]) -> NDArray[np.float32]:
    """Лог-CQT дорожки (22.05 кГц): [кадры, 288], 0 — на 80 дБ тише самого громкого места."""
    import librosa

    spectrum = np.abs(
        librosa.cqt(
            audio,
            sr=SR,
            hop_length=HOP,
            fmin=float(librosa.note_to_hz("E1")),
            n_bins=N_BINS,
            bins_per_octave=BINS_PER_OCTAVE,
        )
    )
    db = librosa.amplitude_to_db(spectrum, ref=float(np.max(spectrum)) + 1e-9, top_db=80.0)
    return np.asarray(((db + 80.0) / 80.0).T, dtype=np.float32)


def predict(
    model: Any,  # noqa: ANN401 — модуль PyTorch
    feat: NDArray[np.float32],
    batch: int = 16,
) -> tuple[NDArray[np.float32], NDArray[np.float32]]:
    """Вероятности по кадрам: лады [T, 6, 21] и атаки [T, 6]. Окна внахлёст, края сглажены."""
    import torch

    total = len(feat)
    if total < WINDOW:  # короткую дорожку дополняем тишиной до одного окна
        feat = np.concatenate([feat, np.zeros((WINDOW - total, feat.shape[1]), dtype=np.float32)])
    length = len(feat)
    tab = np.zeros((length, 6, N_CLASSES), dtype=np.float32)
    onset = np.zeros((length, 6), dtype=np.float32)
    weight = np.zeros((length, 1), dtype=np.float32)
    starts = list(range(0, length - WINDOW + 1, WINDOW_HOP))
    if starts[-1] + WINDOW < length:
        starts.append(length - WINDOW)
    taper = np.hanning(WINDOW + 2)[1:-1].astype(np.float32)[:, None] + 1e-3
    with torch.inference_mode():
        for first in range(0, len(starts), batch):
            group = starts[first : first + batch]
            x = torch.from_numpy(np.stack([feat[s : s + WINDOW] for s in group]))
            tab_logits, onset_logits = model(x)
            tab_part = torch.softmax(tab_logits.float(), -1).numpy()
            onset_part = torch.sigmoid(onset_logits.float()).numpy()
            for i, s in enumerate(group):
                tab[s : s + WINDOW] += tab_part[i] * taper[:, :, None]
                onset[s : s + WINDOW] += onset_part[i] * taper
                weight[s : s + WINDOW] += taper
    return (tab / weight[:, :, None])[:total], (onset / weight)[:total]


def extract_notes(tab: NDArray[np.float32], onset: NDArray[np.float32]) -> list[PlacedNote]:
    """Ноты по струнам.

    Нота начинается на пике вероятности атаки; её лад — самый вероятный за первые кадры;
    кончается, когда струна замолкает, на следующей атаке или когда лад сменился надолго
    (легато, слайд — тогда там же начинается новая нота).
    """
    total = len(tab)
    found: list[tuple[PlacedNote, float]] = []  # нота и уверенность в ладе
    for column, string in enumerate(STRINGS):
        active = 1.0 - tab[:, column, 0]
        frets = tab[:, column, 1:].argmax(-1)
        attack = onset[:, column]
        peaks = {
            t
            for t in range(total)
            if attack[t] >= ONSET
            and attack[t] >= attack[max(t - 1, 0)]
            and attack[t] > attack[min(t + 1, total - 1)]
        }
        t = 0
        while t < total:
            if t not in peaks:
                t += 1
                continue
            start = t
            fret = int(tab[start : start + FRET_FRAMES, column, 1:].mean(0).argmax())
            end, changed = start + 1, 0
            while end < total:
                if end in peaks or active[end] <= FRAME:
                    break
                changed = changed + 1 if frets[end] != fret else 0
                if changed >= LEGATO:
                    end -= changed - 1
                    break
                end += 1
            confidence = float(tab[start : max(end, start + 1), column, fret + 1].mean())
            note = PlacedNote(
                start / FPS,
                end / FPS,
                OPEN_PITCH[string] + fret,
                string,
                fret,
                float(max(attack[start], active[start])),
            )
            found.append((note, confidence))
            if end < total and end not in peaks and active[end] > FRAME:
                peaks.add(end)  # смена лада без атаки: новая нота начинается здесь же
            t = max(end, start + 1)
    found.sort(key=lambda item: (item[0].start, item[0].string))
    return _merge_reattacks(_without_duplicates(found), onset)


def _without_duplicates(found: list[tuple[PlacedNote, float]]) -> list[PlacedNote]:
    """Одна высота, начатая разом на двух струнах, — одна нота: оставляем ту, где лад увереннее."""
    keep = [True] * len(found)
    for i, (a, a_confidence) in enumerate(found):
        for j in range(i + 1, len(found)):
            b, b_confidence = found[j]
            if b.start - a.start > DEDUP / FPS:
                break
            if keep[i] and keep[j] and a.pitch == b.pitch and a.string != b.string:
                if a_confidence >= b_confidence:
                    keep[j] = False
                else:
                    keep[i] = False
    return [note for (note, _), kept in zip(found, keep, strict=True) if kept]


def _merge_reattacks(notes: list[PlacedNote], onset: NDArray[np.float32]) -> list[PlacedNote]:
    """Звенящую ноту слабый пик атаки делит надвое: такие половины склеиваем обратно."""
    out: list[PlacedNote] = []
    last: dict[int, int] = {}  # струна → номер её последней ноты в out
    for note in sorted(notes, key=lambda n: n.start):
        index = last.get(note.string)
        frame = min(round(note.start * FPS), len(onset) - 1)
        column = STRINGS.index(note.string)
        if index is not None:
            previous = out[index]
            if (
                previous.fret == note.fret
                and abs(previous.end - note.start) <= 1.5 / FPS
                and onset[frame, column] < REATTACK
            ):
                out[index] = PlacedNote(
                    previous.start,
                    note.end,
                    previous.pitch,
                    previous.string,
                    previous.fret,
                    previous.score,
                )
                continue
        last[note.string] = len(out)
        out.append(note)
    return sorted(out, key=lambda n: (n.start, n.string))


def listen(audio: NDArray[np.float32], models_dir: Path) -> list[PlacedNote]:
    """Ноты дорожки (22.05 кГц моно) со струной и ладом в стандартном строе."""
    model = _model(str(weights_path(models_dir)))
    tab, onset = predict(model, features(audio))
    return extract_notes(tab, onset)
