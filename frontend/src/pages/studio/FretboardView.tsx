import { useEffect, useMemo, useRef, useState } from "react";
import type { ChartChord, PartBeat, PartInfo } from "../../lib/api";
import { prettyChord } from "../../lib/format";
import type { BarTicks, PlayerTick } from "./useAlphaTab";

/** Цвет пальца: 1 — указательный … 4 — мизинец. Подобраны так, чтобы различаться и без цвета — по цифре в легенде. */
const FINGER_COLORS: Record<number, string> = {
  1: "#56c7f2",
  2: "#7fe0a0",
  3: "#f6c95c",
  4: "#f28fb1",
};
const FINGER_NAMES = ["указательный", "средний", "безымянный", "мизинец"];
const MARKERS = [3, 5, 7, 9, 15, 17, 19, 21];
const FRET_W = 64;
const STRING_GAP = 34;
const PAD_LEFT = 58;
const PAD_TOP = 30;
const WIDE = 12; // столько ладов видно разом на широком экране
const NARROW = 7; // …и на телефоне: меньше ладов, зато кружки читаются
const AHEAD = 8; // на столько шагов вперёд показываем следующие ноты (две доли)

/** Позиция плеера в шагах сетки (шестнадцатых) по тикам alphaTab и границам тактов. */
function stepAt(tick: number, bars: BarTicks, barSteps: number): number {
  const { starts, durations } = bars;
  if (starts.length === 0) return 0;
  let bar = 0;
  let lo = 0;
  let hi = starts.length - 1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if ((starts[mid] ?? 0) <= tick) {
      bar = mid;
      lo = mid + 1;
    } else {
      hi = mid - 1;
    }
  }
  const length = Math.max(1, durations[bar] ?? 1);
  const inside = Math.min(1, Math.max(0, (tick - (starts[bar] ?? 0)) / length));
  return (bar + inside) * barSteps;
}

/** Плавная позиция: плеер сообщает тики рывками, между сообщениями дотягиваем по последней скорости. */
function useStep(
  subscribe: (listener: (state: PlayerTick) => void) => () => void,
  bars: BarTicks,
  barSteps: number,
): number {
  const [step, setStep] = useState(0);
  const sample = useRef({ tick: 0, at: 0, rate: 0, playing: false });
  useEffect(() => {
    const stop = subscribe((state) => {
      const now = performance.now();
      const last = sample.current;
      const elapsed = now - last.at;
      const moved = state.tick - last.tick;
      const rate = state.playing && elapsed > 5 && elapsed < 500 && moved > 0 ? moved / elapsed : last.rate;
      sample.current = { tick: state.tick, at: now, rate: state.playing ? rate : 0, playing: state.playing };
      if (!state.playing) setStep(stepAt(state.tick, bars, barSteps));
    });
    let frame = 0;
    const loop = () => {
      const last = sample.current;
      if (last.playing) {
        const ahead = Math.min(250, performance.now() - last.at);
        setStep(stepAt(last.tick + last.rate * ahead, bars, barSteps));
      }
      frame = requestAnimationFrame(loop);
    };
    frame = requestAnimationFrame(loop);
    return () => {
      stop();
      cancelAnimationFrame(frame);
    };
  }, [subscribe, bars, barSteps]);
  return step;
}

/** Номер события, которое звучит на шаге (или последнего перед ним); -1 — партия ещё не началась. */
function beatIndex(beats: PartBeat[], step: number): number {
  let lo = 0;
  let hi = beats.length - 1;
  let found = -1;
  while (lo <= hi) {
    const mid = (lo + hi) >> 1;
    if ((beats[mid]?.start ?? 0) <= step) {
      found = mid;
      lo = mid + 1;
    } else {
      hi = mid - 1;
    }
  }
  return found;
}

/** Аккорд, который звучит на шаге, и следующий за ним — по сетке аккордов песни. */
function chordsAt(chart: ChartChord[][], barSteps: number, step: number): [string, string] {
  const marks = chart.flatMap((bar, index) => bar.map((chord) => ({ at: index * barSteps + chord.offset, name: chord.name })));
  let now = "";
  let next = "";
  for (const mark of marks) {
    if (mark.at <= step) now = mark.name;
    else if (mark.name !== now) {
      next = mark.name;
      break;
    }
  }
  return [now, next];
}

export function FretboardView({
  part,
  chart,
  stringNames,
  barSteps,
  bars,
  subscribe,
}: {
  part: PartInfo;
  /** Сетка аккордов песни по тактам — для подписи «сейчас» и «дальше». */
  chart: ChartChord[][];
  /** Ноты открытых струн, первая — тонкая. */
  stringNames: string[];
  barSteps: number;
  bars: BarTicks;
  subscribe: (listener: (state: PlayerTick) => void) => () => void;
}) {
  const beats = part.beats;
  const step = useStep(subscribe, bars, barSteps);
  const frame = useRef<HTMLDivElement>(null);
  const [shown, setShown] = useState(WIDE);
  useEffect(() => {
    const element = frame.current;
    if (!element) return;
    const fit = () => {
      setShown(element.clientWidth < 520 ? NARROW : element.clientWidth < 760 ? 10 : WIDE);
    };
    fit();
    const observer = new ResizeObserver(fit);
    observer.observe(element);
    return () => {
      observer.disconnect();
    };
  }, []);
  const strings = Math.max(stringNames.length, 4);
  const lastFret = useMemo(() => {
    const highest = beats.reduce((top, beat) => Math.max(top, ...beat.notes.map((n) => n[1])), 0);
    return Math.max(WIDE, Math.min(24, highest + 2));
  }, [beats]);

  const index = beatIndex(beats, step);
  const current = index >= 0 ? beats[index] : undefined;
  const sounding = current !== undefined && step < current.start + Math.max(current.duration, 1) + 0.5;
  const upcoming = beats.slice(index + 1, index + 7).filter((beat) => beat.start - step <= AHEAD);
  // Окно грифа едет за рукой: смотрим на то, что звучит, и на ближайшее следующее событие.
  const focus = (sounding ? current : upcoming[0]) ?? current ?? beats[0];
  const hand = focus?.hand ?? 0;
  const first = Math.max(0, Math.min(lastFret - shown, hand - (shown > NARROW ? 3 : 2)));

  const [chordNow, chordNext] = chordsAt(chart, barSteps, step);
  const width = PAD_LEFT + shown * FRET_W + 24;
  const height = PAD_TOP + (strings - 1) * STRING_GAP + 54;
  const y = (string: number) => PAD_TOP + (string - 1) * STRING_GAP;
  const x = (fret: number) => (fret === 0 ? -20 : (fret - 0.5) * FRET_W);

  const dots = (beat: PartBeat, strength: number, ring: number) =>
    beat.notes.map(([string, fret, finger]) => {
      const colour = finger > 0 ? (FINGER_COLORS[finger] ?? "var(--accent)") : "var(--accent)";
      const cx = x(fret);
      const cy = y(string);
      return (
        <g key={`${String(beat.start)}-${String(string)}`} opacity={strength}>
          {ring > 0 && <circle cx={cx} cy={cy} r={13 + ring * 16} fill="none" stroke={colour} strokeWidth={1.5} opacity={0.7} />}
          {finger < 0 ? (
            <text x={cx} y={cy + 6} textAnchor="middle" fontSize={18} fill="var(--text-dim)">
              ×
            </text>
          ) : (
            <>
              <circle cx={cx} cy={cy} r={13} fill={fret === 0 ? "var(--bg)" : colour} stroke={colour} strokeWidth={2} />
              <text x={cx} y={cy + 4.5} textAnchor="middle" fontSize={12.5} fontWeight={700} fill={fret === 0 ? "var(--accent)" : "#0a0a0b"}>
                {fret}
              </text>
            </>
          )}
        </g>
      );
    });

  const barre = (beat: PartBeat, strength: number) => {
    if (beat.barre === null) return null;
    const under = beat.notes.filter(([, fret, finger]) => fret === beat.barre && finger === 1).map(([string]) => string);
    const all = beat.notes.map(([string]) => string);
    if (under.length < 2) return null;
    // Указательный лежит от самой толстой прижатой им струны до первой.
    const from = Math.min(...all, ...under);
    const to = Math.max(...under);
    return (
      <rect
        x={x(beat.barre) - 9}
        y={y(from) - 13}
        width={18}
        height={y(to) - y(from) + 26}
        rx={9}
        fill={FINGER_COLORS[1]}
        opacity={0.35 * strength}
      />
    );
  };

  if (beats.length === 0) {
    return <p className="px-6 pt-8 text-small text-text-dim">В этой партии пока нет нот — на грифе нечего показать.</p>;
  }

  return (
    <div className="mx-auto max-w-[980px] space-y-4 px-4 pt-5 pb-28 sm:px-6">
      <div className="flex items-baseline justify-between gap-4 px-1">
        <p className="font-display text-[34px] leading-none font-[780]" aria-label="Аккорд сейчас">
          {chordNow ? prettyChord(chordNow) : "—"}
        </p>
        {chordNext && (
          <p className="text-small text-text-dim">
            дальше <span className="font-semibold text-text">{prettyChord(chordNext)}</span>
          </p>
        )}
      </div>
      <div ref={frame} className="panel overflow-hidden p-3">
        <svg viewBox={`0 0 ${String(width)} ${String(height)}`} className="block w-full" role="img" aria-label="Гриф: какие лады зажимать сейчас">
          <g transform={`translate(${String(PAD_LEFT)} 0)`}>
            <g style={{ transform: `translateX(${String(-first * FRET_W)}px)`, transition: "transform 420ms cubic-bezier(.22,.8,.3,1)" }}>
              {/* порожек или каподастр и лады */}
              <rect x={-4} y={PAD_TOP - 12} width={5} height={(strings - 1) * STRING_GAP + 24} rx={2} fill="var(--accent)" opacity={0.85} />
              {Array.from({ length: lastFret }, (_, i) => i + 1).map((fret) => (
                <g key={fret}>
                  <line x1={fret * FRET_W} x2={fret * FRET_W} y1={PAD_TOP - 10} y2={PAD_TOP + (strings - 1) * STRING_GAP + 10} stroke="var(--line-strong)" strokeWidth={2} />
                  <text x={(fret - 0.5) * FRET_W} y={height - 12} textAnchor="middle" fontSize={12} fill="var(--text-dim)" className="tabular">
                    {fret}
                  </text>
                  {MARKERS.includes(fret) && <circle cx={(fret - 0.5) * FRET_W} cy={PAD_TOP + ((strings - 1) * STRING_GAP) / 2} r={5} fill="var(--surface-3)" />}
                  {fret === 12 && (
                    <>
                      <circle cx={(fret - 0.5) * FRET_W} cy={PAD_TOP + STRING_GAP} r={5} fill="var(--surface-3)" />
                      <circle cx={(fret - 0.5) * FRET_W} cy={PAD_TOP + (strings - 2) * STRING_GAP} r={5} fill="var(--surface-3)" />
                    </>
                  )}
                </g>
              ))}
              {/* струны: тонкая сверху, толстая снизу — как в табах */}
              {Array.from({ length: strings }, (_, i) => i + 1).map((string) => (
                <line key={string} x1={-30} x2={lastFret * FRET_W} y1={y(string)} y2={y(string)} stroke="var(--text-dim)" strokeWidth={0.8 + string * 0.28} opacity={0.75} />
              ))}
              {/* следующие ноты — заранее, чем ближе, тем ярче */}
              {upcoming.map((beat) => {
                const left = Math.max(0, beat.start - step) / AHEAD;
                return (
                  <g key={`next-${String(beat.start)}`}>
                    {barre(beat, 0.5 * (1 - left))}
                    {dots(beat, 0.18 + 0.45 * (1 - left), left)}
                  </g>
                );
              })}
              {/* то, что звучит сейчас */}
              {current && sounding && (
                <g>
                  {barre(current, 1)}
                  {dots(current, 1, 0)}
                </g>
              )}
            </g>
          </g>
          {/* подписи струн остаются на месте */}
          <rect x={0} y={0} width={PAD_LEFT - 34} height={height} fill="var(--surface)" />
          {Array.from({ length: strings }, (_, i) => i + 1).map((string) => (
            <text key={string} x={12} y={y(string) + 4} fontSize={12} fill="var(--text-dim)">
              {stringNames[string - 1] ?? ""}
            </text>
          ))}
        </svg>
      </div>

      <div className="flex flex-wrap items-center gap-x-5 gap-y-2 px-1 text-small text-text-dim">
        {FINGER_NAMES.map((name, i) => (
          <span key={name} className="inline-flex items-center gap-2">
            <span className="inline-block size-3 rounded-full" style={{ background: FINGER_COLORS[i + 1] }} />
            {i + 1} — {name}
          </span>
        ))}
        <span className="inline-flex items-center gap-2">
          <span className="inline-block size-3 rounded-full border-2 border-accent" /> открытая струна
        </span>
        {current && sounding && current.stroke && (
          <span className="ml-auto font-semibold text-text">{current.stroke === "down" ? "↓ удар вниз" : "↑ удар вверх"}</span>
        )}
      </div>
      <p className="px-1 text-[12px] leading-snug text-text-dim">
        В кружке — номер лада{part.capo > 0 ? ` от каподастра (он на ${String(part.capo)}-м ладу)` : ""}, цвет — палец. Бледные кружки с
        кольцом — следующие ноты: кольцо сжимается к моменту, когда их брать. Пальцы подобраны как самая удобная постановка, а
        не списаны с гитариста.
      </p>
    </div>
  );
}
