# Signals and file formats

## How a recording is represented

Every recording, whether imported, generated or made noisy, is one immutable object, `research_engine.core.Recording`:

| Field | Meaning |
|---|---|
| `signals` | Samples in physical units, 64-bit floating point, one row per time and one column per channel. Missing samples are NaN. |
| `fs` | Sampling frequency in Hz |
| `channel_names`, `units` | One entry per channel. A unit that is not known is stored as `unknown`. |
| `times()` | Time of every sample, computed from `fs` |
| `start_time_s` | Time stamp that the source gave the first sample, or nothing |
| `annotations` | Beat marks as sample numbers, with their source |
| `origin` | `synthetic` or `measured` |
| `source_format`, `metadata`, `provenance` | Where the data come from, and every step since |
| `ground_truth` | The clean signal, the noise and each noise component, only if CardioSignal added noise |
| `warnings` | What deserves attention, such as a constant channel |

Sample $n$ belongs to the time

$$
t_n = \frac{n}{f_s}, \qquad n = 0, 1, \dots, N-1
$$

after the first sample, and the recording lasts $N/f_s$. A segment from $a$ to $b$ seconds contains the samples $\operatorname{round}(a f_s) \le n < \operatorname{round}(b f_s)$.

A digest (SHA-256) of the samples, the sampling frequency and, if present, the two parts of a noisy recording identifies the data. It is checked whenever a recording is opened.

### Assumptions and limits

- **Sampling is uniform.** Time is not stored for every sample, only computed. Files with irregular time stamps are refused, not resampled.
- **All channels share one sampling frequency** and one time axis.
- **Amplitudes are never converted.** Microvolts stay microvolts. Signals with different or unknown units are drawn on separate scales, because their heights cannot be compared.
- **Values are 64-bit numbers.** CSV values are kept as written. WFDB samples are integers that are converted with the gain and baseline of the header.
- **Clock time is not used.** `start_time_s` is kept for reference only. All times in the program count from the first sample.

## Sampling frequency

The sampling frequency comes from the file or from you, never from a guess. A wrong value would scale every frequency: at an assumed 250 Hz, 50 Hz interference recorded at 360 Hz appears at 34.7 Hz.

From a CSV time column it is estimated over the whole file. A column rounded to milliseconds still gives the right rate, and a rate within the rounding uncertainty of a whole number is taken as that number. The value before this step is stored as `fs_from_time_stamps_hz`. The import is refused if

- time stamps repeat or go backwards,
- an interval deviates from the uniform grid by more than rounding explains, which reveals even one missing row,
- the time unit is not stated,
- the rate you enter differs from that of the time column by more than 0.5 %.

A rate below 100 Hz is accepted with a warning.

## CSV files

One column per channel, separated by commas, semicolons or tabs, with an optional header and an optional first time column.

| Content | Treatment |
|---|---|
| `Lead II (mV)` in the header | Name and unit of the channel |
| `time_s`, `time (ms)` | Time column with its unit |
| Empty cell, `NaN`, `NA` or `-` | Missing sample |
| Text or an infinite value among the samples | The file is refused, with the row |
| Unit in the header that contradicts the one you enter | The file is refused |
| Empty line between the samples, without a time column | The file is refused, with the line. It may stand for a missing sample. |
| Quotation mark that is not closed on its line | The file is refused |
| Two columns of whole numbers without a header | Accepted with a remark, because `0,123` with a decimal comma looks the same |
| Column that rises in equal steps, such as a sample number | Accepted with a remark |
| Lines that begin with `#` | Kept as comments in the metadata |

Two comments have a meaning. `# origin: synthetic` marks simulated data. `# layout: noisy, clean, noise` says that the columns hold all noisy channels, then the clean ones, then the noise. Exports of noisy recordings carry it, and the import checks that the parts add up exactly.

## WFDB records

Single-segment records, read with the `wfdb` package. Beyond what the package does, CardioSignal

- refuses a header without a sampling frequency, for which the format would assume 250 Hz,
- refuses channels with several samples per frame, which would otherwise be averaged,
- compares the samples with the checksum of every channel and warns if they differ,
- shows the unit as unknown if the header states no gain,
- notes in the provenance where it relied on the format's default unit, mV,
- names a channel `channel_2` if the header does not name it.

Not supported: multi-segment records, EDF and DICOM.

## Missing and unusual samples

Missing samples stay missing in the stored recording. When a segment is analysed, the policy you choose applies: refuse segments with gaps (default), or fill gaps of up to 50 ms by linear interpolation. The number of filled samples is stated with the result.

The import reports missing samples, constant channels and very low sampling frequencies. These are remarks. They do not judge whether a recording is usable.

## Noisy recordings

*Save to project* in the *Noise Laboratory* stores a noisy version of a segment as a recording of its own. Three signals are kept apart:

$$
x[n] = s[n] + v[n]
$$

the clean signal $s$, the noise $v$ and the noisy signal $x$. The sum holds exactly, bit for bit, and is checked on every load.

The metadata contain the complete noise configuration, the seed, the requested and the measured SNR, the engine version and the digest of the source. With them, the same recording can be produced again. Saving the same condition twice under the same name finds the first recording.

Importing a file again also finds the first recording, but only if name, samples, sampling frequency, channel names, units, annotations and dataset agree. After a correction of the unit or a channel name, the import creates a new recording. Delete the wrong one if no experiment uses it.

In the laboratories and in experiments, the stored clean signal is the reference. More noise cannot be added to such a recording. Use the original instead.

If the source was a real recording, "clean" means the recording before noise was added. It contains noise of its own.

Each noise component is stored on its own as well, with its type, parameters and strength, so that a later analysis can tell them apart. Recordings saved before version 0.4.0 contain the total only.

## Filtered recordings

*Apply and save* in the *Filtering Laboratory* stores the output of one method as a new recording. The original is never changed. The metadata field `processing` contains

| Entry | Content |
|---|---|
| Source | Identifier, name and digest of the original, channel and segment |
| Method | Every step with all parameters, algorithm version and processing class (causal or offline) |
| Noise | Configuration, components and seed, if noise was added before filtering |
| Signals | Digests of input and output, sampling frequency |
| Results | Metrics with the kind of reference, or the reason why there are none |
| Remarks | All warnings, and whether a privileged reference was used |
| Software | Versions of CardioSignal, SciPy, PyWavelets and others |

The recording itself holds identifier and time of creation. *Signal Explorer* shows the history, and *Metadata (JSON)* exports it. The CSV export repeats it in a comment that begins with `# processing:`, which the import reads back.

**A filtered recording is never a clean reference.** This holds also if the original was synthetic, because the output of an algorithm is not the truth. Reconstruction errors are therefore not computed for it, and it cannot be chosen as a paired reference. Noise cannot be added to it either: the filtered signal would become the reference, and the filter that made it would be judged against its own output. Add the noise to the original recording.
