# Benchmarks

Fretlines is checked against [GuitarSet](https://zenodo.org/records/3371780) (Xi et al.,
ISMIR 2018, CC BY 4.0): 360 short recordings by six guitarists, where every note is annotated
with its string and fret. The dataset is not part of this repository. Download it into
`.bench/guitarset/` (the folder is git-ignored):

- `annotation.zip` (39 MB), unpacked into `.bench/guitarset/annotation/`
- `audio_mono-mic.zip` (657 MB), unpacked into `.bench/guitarset/audio_mono-mic/` (for the
  note and chord benchmarks and for `--audio` in the tab benchmark)

## Chord shapes: do we hold chords the way guitarists do?

```bash
python scripts/guitarset_bench.py --level full
```

The script takes the 180 accompaniment recordings. For every chord it finds where the guitarist
held it on the neck, asks Fretlines for shapes for the same chord sequence, and compares them.
Only chords from the Fretlines vocabulary are counted (2037 chords).

| Level `full` | Before (v0.2.0) | After |
|---|---|---|
| Strings where our fret equals the guitarist's | 30.5 % | 47.6 % |
| Hand position within 2 frets of the guitarist's | 45.3 % | 63.6 % |
| Mean distance between our hand position and theirs | 2.9 frets | 2.1 frets |
| Shapes with an open string while the hand is above fret 4 | 36 | 0 |
| Shapes with a barre and an open string under it | 84 | 0 |
| Mean hand shift per chord change (guitarists: 1.49 frets) | 0.34 | 0.92 |

"Before" picked shapes by brute-force search over the fretboard. It stayed close to the nut by
using shapes no hand can hold, which is why its hand shift looks so small. "After" takes shapes
from a library of open chords, E- and A-shape barre chords and small shapes on the top strings,
keeps one shape per chord for the whole part, and chooses the shapes together so that chord
changes are easy.

How to read these numbers:

- GuitarSet accompaniment is mostly jazz, funk and bossa nova. Those players often use
  three-note voicings up the neck, so full agreement with them is not the goal for pop and rock
  songs. The zero counts in the two "impossible shape" rows are the hard requirement.
- The comparison is per string, and a guitarist may play only part of a shape, so the agreement
  figure understates how often the shape is the same.

## Tabs: do we put the notes where guitarists do?

```bash
python scripts/guitarset_tab_bench.py --level full
```

The script feeds the annotated notes and chords into the "as recorded" part, as if note
recognition were perfect, and looks up every note of the guitarist in our tab. "Kept" is the
share of their notes that reach the tab at the same pitch and time; "extra" is the share of
our tab notes that the guitarist did not play; "same position" is the share of kept notes that
sit on the same string and fret. All 360 recordings, 62,476 notes.

| Kept / extra / same position | Before | After |
|---|---|---|
| Solo, level `full` | 85.2 % / 43.2 % / 42.1 % | 92.9 % / 8.7 % / 61.1 % |
| Solo, level `medium` | 67.8 % / 49.6 % / 43.3 % | 89.2 % / 8.5 % / 58.8 % |
| Accompaniment, level `full` | 77.3 % / 51.0 % / 72.0 % | 85.5 % / 42.3 % / 73.5 % |
| Accompaniment, level `medium` | 63.1 % / 53.7 % / 64.1 % | 67.9 % / 42.7 % / 65.0 % |

The same from sound to tab: with `--audio 3` the notes are not taken from the annotation but
recognised from every third microphone recording by the code the song analysis uses (120
recordings, 19,009 notes).

| Kept / extra / same position | Before | After |
|---|---|---|
| Solo, level `full` | 78.9 % / 48.5 % / 44.9 % | 86.2 % / 21.9 % / 60.0 % |
| Solo, level `medium` | 66.0 % / 52.0 % / 42.3 % | 83.2 % / 21.2 % / 55.8 % |
| Accompaniment, level `full` | 69.2 % / 56.5 % / 79.9 % | 74.1 % / 50.3 % / 81.4 % |
| Accompaniment, level `medium` | 57.9 % / 57.7 % / 67.1 % | 60.6 % / 49.3 % / 68.3 % |

What changed in "After":

- The hand now covers four frets. Before, every change of fret counted as a move of the hand,
  even to a note under the next finger, so lines drifted to open strings and the nut.
- An open string no longer lets the hand jump to the other end of the neck for free, and it
  costs a little when the hand is above the third fret.
- Free notes (riffs and solos) are drawn towards the middle of the neck (fret 7) instead of
  the nut: GuitarSet players take a third of their solo notes on frets 6-8 and a tenth near
  the nut. The two weights were chosen on every second recording and checked on the rest
  (60.7 % same position on the held-out half, the same as on all recordings at that point).
- A melody that repeats its notes is no longer taken for strumming. The rule "a strum of which
  only the top string was heard" now also requires the top notes to be chord tones, with at
  most three different ones per chord. Before, it turned such melodies into full chord
  strokes; this is where most of the extra notes in solos came from.
- Whether a bar is strummed, picked or a melody is decided on the sixteenth-note grid for
  every level. On the eighth-note grid of `medium` and `easy`, neighbouring strokes merged and
  the decision changed with the level.
- A bar with one stroke heard on five or more strings is a strum when nearly all its other
  notes are tones of the same chords: nobody plucks five strings at once, and between full
  strokes the model hears only a string or two on a separated stem. This was checked on the
  notes of a real separated song as well (not part of the repository).
- A bar counts as strummed by its chords only when at least 70 % of its notes are tones of
  the chords. A melody in thirds or sixths is made of two-note chords as well, and one ghost
  note used to turn it into full chord strokes.
- In picked bars a chord tone that the shape lacks in the heard octave is played at the heard
  pitch when it lies under the hand, instead of the same tone an octave away.
- On `medium`, melody bars keep the sixteenth-note grid: a riff without every second note is a
  different riff. Strummed and picked bars stay on eighths.
- Notes that follow each other within one grid step are no longer stacked into a chord, a
  riff over power chords keeps its thirds, and a double stop in a melody is not replaced by
  the chord shape.

How to read these numbers: in the first table the input is the annotation, not our note
recognition, so it measures only the layout on the neck; the second table adds the errors of
note recognition on a clean guitar. In accompaniment "extra" is high and "kept" is below
100 % by design: in strummed bars the part plays the whole chord shape instead of the few
strings that were heard (on a separated stem the model misses strings), and GuitarSet players
often use other voicings than ours. The levels below `full` use an eighth-note grid. A different string for the same note is not an error in
itself; the figure shows how close the default is to what players choose.

### With a model that hears the string and fret

```bash
python scripts/guitarset_tab_bench.py --audio 1 --player 05 --model guitab
```

`FRETLINES_GUITAR_MODEL=guitab` replaces Basic Pitch on the guitar stem with
[Guitab](https://github.com/DanieleMorotti/guitab) (variant E25), which outputs the string and
fret of every note. Guitab was trained on GuitarSet players 00-03 and tuned on player 04, so it
can only be measured fairly on player 05: 60 recordings, 8,715 notes, from sound to tab.

| Kept / extra / same position | Basic Pitch | Guitab |
|---|---|---|
| Solo, level `full` | 89.8 % / 14.6 % / 58.8 % | 93.1 % / 9.2 % / 95.8 % |
| Solo, level `medium` | 88.1 % / 14.7 % / 59.8 % | 90.9 % / 10.0 % / 94.6 % |
| Accompaniment, level `full` | 74.6 % / 50.8 % / 61.1 % | 89.8 % / 19.6 % / 97.6 % |
| Accompaniment, level `medium` | 63.6 % / 48.9 % / 54.6 % | 67.5 % / 38.7 % / 79.4 % |

What the "as recorded" part does with the string and fret:

- Melody bars and picked bars are written where they were played, when the notes of a beat can
  be held by one hand. That is the same check as for chord shapes: different strings, a span of
  at most four frets and, from three notes up, four fingers, a barre only with the index finger
  and no open strings high up the neck. Otherwise Fretlines places the notes itself. With these
  checks no beat of the part fails the hand model, with either model.
- Chord shapes are chosen to match the strings that were heard, not only the pitches.
- On `full`, a stroke whose every string was heard is played literally. On `medium` and `easy`
  the whole chord shape is strummed, which is why accompaniment gains less there.
- When one string of a heard stroke does not fit under the hand, that string is left out and
  the rest of the stroke is still played as recorded, instead of the whole chord shape.
- A chord shape picked by hand wins over the recording: its bars follow the picked shape.
- A string and fret is used only when it gives the same note on the player's instrument, so
  another tuning, a capo or a transposed key fall back to the usual layout note by note.

How to read these numbers: this is the model's home ground. Player 05 is new to it, but the
guitar, the pickup and the room are the ones it was trained on. Its author reports a pitch F1
of about 0.85 and a string-and-fret F1 of 0.65-0.72 on clean electric guitar (EGDB) and did not
test heavy distortion. The weights are CC BY-NC-SA 4.0 (non-commercial) and are not part of
this repository.

Does separation hurt? `scripts/guitarset_stem_bench.py` mixes a player-05 recording with the
drums, bass, keys and "other" stems of an analysed song, separates the mix with the same Demucs
model as the analysis and reads the notes from the guitar stem (12 recordings, the demo song's
stems, onsets within 50 ms):

| F1 | Clean recording | Guitar stem separated from the mix |
|---|---|---|
| Basic Pitch, pitch | 0.792 | 0.790 |
| Guitab, pitch | 0.905 | 0.904 |
| Guitab, string and fret | 0.880 | 0.882 |

Neither model loses anything. The backing here is the synthetic demo song and the guitar is the
only guitar in the mix; a real song with several guitars, reverb and vocals bleeding into the
stem is harder, and that was not measured.

## Chords: do we name them right?

```bash
python scripts/guitarset_chords_bench.py
```

The script runs the chord recognition of the song analysis on the 180 accompaniment
recordings and compares it with the annotated chords by time. Beats come from the annotation,
so this measures the chords and not the beat tracking. Seventh chords count by their triad;
diminished and half-diminished chords are left out.

| Style | Root right | Root and major/minor right |
|---|---|---|
| Singer-songwriter | 95.2 % | 94.0 % |
| Rock | 89.7 % | 87.4 % |
| Bossa nova | 78.2 % | 76.4 % |
| Jazz | 61.4 % | 59.9 % |
| Funk | 49.1 % | 42.0 % |
| All 180 recordings (87 minutes) | 76.0 % | 73.2 % |

How to read these numbers: there is one guitar and no bass. In funk and jazz the guitarist
often leaves the root out (a C#7 played as its third, fifth and seventh sounds like a G#
minor chord), and that is what the errors are: the chord a fifth above or the relative major,
with the changes in the right places. In a real song the bass stem gives the root, so these
styles should do better there; nothing was tuned on this benchmark.

### Key

Each GuitarSet progression is played in a known key (it is in the file name). The key used to
be taken from the overall pitch-class profile alone, which mixes up keys a fifth apart: C
major and G major share six notes of seven. Now the recognised chords decide: the share of
time spent on chords of the key, the time on the tonic chord, and whether the song starts or
ends on it; the profile only breaks ties.

| 180 accompaniment recordings | Before | After |
|---|---|---|
| Tonic right | 124 (69 %) | 143 (79 %) |
| Key a fifth away | 21 | 15 |
| Relative major or minor | 20 | 16 |
| Other | 15 | 6 |

By style, tonic right: rock 24 → 33 of 36, bossa nova 25 → 32, jazz 18 → 23, funk 21 → 19,
singer-songwriter 36 → 36. Fed with the annotated chords instead of the recognised ones, the
same rule names the tonic in all 180 recordings, so what is left are chord errors. The three
weights were picked on this benchmark; the chord accuracy above did not change.

## Notes: how well do we hear the guitar?

```bash
python scripts/guitarset_notes_bench.py
```

The script runs the same note recognition the song analysis uses (Basic Pitch plus cleanup) on
the GuitarSet microphone recordings. A note counts as found when the pitch is the same and the
onset is within 50 ms.

All 360 recordings (accompaniment and solo), precision / recall / F1:

| | Before (v0.2.0) | After |
|---|---|---|
| Accompaniment | 0.758 / 0.748 / 0.753 | 0.794 / 0.718 / 0.754 |
| Solo | 0.761 / 0.918 / 0.832 | 0.851 / 0.907 / 0.878 |
| All | 0.759 / 0.794 / 0.776 | 0.811 / 0.769 / 0.789 |

Precision is the share of found notes that are real; recall is the share of real notes that
were found. "After" changes two cleanup settings chosen on this benchmark: the detection
threshold is lowered only when a track has fewer than 2 notes per second (it used to be 4), and
notes quieter than 0.6 of the loud ones are dropped (it used to be 0.5). Fewer stray notes, at
the cost of some quiet real ones.

How to read these numbers: GuitarSet is a clean microphone recording of one guitar. In a real
song the guitar first has to be separated from the mix, so expect lower figures there. This
benchmark measures the note model and its cleanup, not the whole pipeline.
