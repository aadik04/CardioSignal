# Quality-aware strategy

A first, rule-based version of processing that depends on measured signal quality. It divides the signal into segments, measures quality indicators in each, and applies only the steps whose rule holds. Every decision is stored with its reason.

> **These are initial engineering rules, not proven optimal decisions.** On held-out recordings the strategy was better than its control under some conditions, worse under others, and no different in SNR when the noise changed over time. See [Measured results](#measured-results).

It contains no machine learning. Each decision can be repeated by hand from the stored values.

## How it decides

1. **Reference.** If a reference input was supplied, it is examined first. It is used, with an NLMS canceller over the whole signal, only if it is related to the input and no heartbeat is found in it. See [Adaptive filters](adaptive_algorithms.md#examination-of-a-reference).
2. **Segments.** The signal is divided into segments of at least 8 s that overlap by 2 s.
3. **Indicators.** Each segment is measured as described in [Signal quality](signal_quality.md).
4. **Rules.** A rule holds if all its indicators exceed their limits. If a needed indicator is unavailable, the rule is *undecided* and nothing is done.
5. **Processing.** The steps run in the order mains, drift, broadband. Without a finding, the segment is returned bit for bit.
6. **Record.** Findings, steps, reasons, indicators before and after, and the RMS change of every segment are stored.

| Rule | Holds if | Step (default) | Alternatives |
|---|---|---|---|
| Signal missing | Flat fraction > 0.1 | None, and nothing else is done | |
| Signal saturated | Clipped fraction > 0.01 | None, and nothing else is done | |
| Mains | Peak above surroundings > 16 dB **and** share of power > 0.003 | Notch, quality 30, zero phase | RLS with a generated sinusoid; report only |
| Drift | Relative baseline drift > 0.9 | Butterworth high-pass 0.5 Hz, order 2, zero phase. The usual level of the signal is kept. | Report only |
| Broadband noise | Share of power above 40 Hz > 0.013 | Butterworth low-pass 40 Hz, order 4, zero phase | Wavelet shrinkage per segment; report only |
| Abrupt change | Abrupt baseline change > 1.4 | None, reported only | |

Abrupt changes suggest electrode motion. No filter here separates that from the ECG, because both occupy the same frequencies.

All limits and settings are parameters. The clean signal is never an input.

## Where the limits come from

One rule was used for all of them: a limit is the value that 5 % of the segments of the development recordings exceed **without added noise**, rounded. It says what is unusual there, not what is bad.

29 MIT-BIH records, 300 to 600 s, first channel, 1073 segments of 8 s:

| Indicator | Median | 95th percentile | 99th percentile | Limit |
|---|---|---|---|---|
| Relative baseline drift | 0.19 | 0.873 | 1.83 | 0.9 |
| Abrupt baseline change | 0.51 | 1.44 | 2.41 | 1.4 |
| Power above 40 Hz without mains | 0.00285 | 0.013 | 0.0192 | 0.013 |
| Mains peak above surroundings (dB) | 5.86 | 16.0 | 17.9 | 16 |
| Mains share of power | 0.000414 | 0.00256 | 0.00704 | 0.003 |

Flat and clipped samples hardly occur in these recordings, so those two limits are plain choices.

Share of segments in % in which a rule holds after noise was added:

| Added noise | Mains | Drift | Broadband | Abrupt change |
|---|---|---|---|---|
| None | 2 | 5 | 5 | 5 |
| Mains, 18 dB | 96 | 5 | 5 | 5 |
| Muscle noise, 18 dB | 0 | 5 | 93 | 5 |
| Baseline wander, 6 dB | 2 | 9 | 5 | 17 |
| Baseline wander, 0 dB | 2 | 52 | 3 | 61 |
| Electrode motion, 6 dB | 2 | 6 | 4 | 38 |
| Electrode motion, 0 dB | 1 | 13 | 3 | 67 |

Mains and muscle noise are recognised reliably. **Drift is not**: the recordings themselves drift, so a limit that most of them stay below misses added drift until it is as strong as the ECG.

The script `experiments/scripts/measure_indicators.py` prints these tables. The records are listed in `experiments/mitdb_split.json`.

The other defaults were compared on the same 29 records. The low-pass was preferred to wavelet shrinkage because it lowers the R peak less, at the cost of less noise reduction.

## Joining the segments

Segment $j$ has a weight $h_j[n]$ that rises and falls as $\sin^2$ and $\cos^2$ in the overlap, so that $\sum_j h_j[n]=1$ everywhere. With $F_j(x)$ as the processed signal,

$$
y[n] = x[n] + \sum_{j:\ \text{rule holds}} h_j[n]\,\bigl(F_j(x)[n]-x[n]\bigr)
$$

Neighbours that are treated alike leave no trace of the border. Where the treatment changes, the correction $c$ fades in or out over the overlap of $O$ samples. The fade adds a slope of at most

$$
\frac{\pi}{2O}\,\max|c| \quad\text{per sample.}
$$

There is no jump, but a large correction leaves a slow transition. Linear filters and cancellers run once over the whole signal and are then faded in, so segment borders cause no boundary effects of their own.

## The control

The setting *Decision: always* applies the same three steps to every segment. It differs from the strategy **only** in ignoring the measured quality. Always include it: a comparison with some other filter cannot show what quality awareness contributes.

The second control, an **oracle** that decides by the true noise, is not built. It would show how much better decisions could help at most.

## Segment length and overlap

Development records, SNR improvement in dB with 95 % confidence interval, n = 29. This is **not** an evaluation, because the limits come from the same records.

| Segments | Changing noise, 6 dB | Changing noise, 0 dB | Time for 120 s |
|---|---|---|---|
| 4 s, overlap 0.5 s | 3.7 [3.2, 4.3] | 8.2 [7.6, 8.9] | 41 ms |
| 4 s, overlap 2 s | 4.1 [3.6, 4.6] | 8.4 [7.9, 8.9] | 65 ms |
| 8 s, overlap 0.5 s | 3.6 [3.1, 4.2] | 7.3 [6.7, 8.0] | 28 ms |
| 8 s, overlap 2 s (default) | 3.7 [3.1, 4.3] | 8.1 [7.6, 8.7] | 33 ms |
| 8 s, overlap 4 s | 3.8 [3.2, 4.3] | 8.0 [7.5, 8.5] | 44 ms |
| 16 s, overlap 2 s | 3.6 [3.0, 4.2] | 6.8 [6.5, 7.1] | 23 ms |
| 30 s, overlap 2 s | 3.8 [3.2, 4.4] | 7.6 [6.6, 8.5] | 19 ms |

The differences are small compared with those between noise types. Short segments follow changes faster, but 4 s holds only a few beats and two periods of a 0.5 Hz drift. The length of 8 s was set beforehand and kept. The overlap of 2 s was chosen on these records. Most of the time goes into measuring the indicators, not into filtering. Design: `quality_aware_segments.json`.

## Measured results

### Held-out MIT-BIH recordings

Design `quality_aware_mitdb.json`: 14 records that were not used before (121, 200, 210, 212, 213, 214, 219, 221, 222, 228, 231, 232, 233, 234), 300 to 420 s, two seeds, 1680 runs, none failed. The settings were fixed first and the design was run once. *Changing noise* is baseline wander from 10 to 35 s, mains from 45 to 70 s and muscle noise from 80 to 105 s, with nothing in between.

Mean SNR improvement in dB with 95 % confidence interval, n = 14 recordings:

| Condition | Fixed band-pass and notch | Wavelet sym8, SURE | RLS mains canceller | Quality-aware | Same steps everywhere |
|---|---|---|---|---|---|
| Baseline wander, 12 dB | −3.7 [−6.4, −1.1] | −4.3 [−6.8, −1.7] | 0.0 [−0.1, 0.0] | −2.2 [−4.3, 0.0] | −3.7 [−6.2, −1.1] |
| Baseline wander, 0 dB | 7.8 [5.4, 10.2] | 7.7 [5.2, 10.2] | 0.0 [0.0, 0.0] | 3.4 [2.9, 3.9] | 7.2 [5.1, 9.2] |
| Mains, 12 dB | −3.6 [−6.3, −1.0] | −6.0 [−7.7, −4.2] | 33.0 [24.9, 41.1] | 16.7 [6.4, 26.9] | −3.5 [−6.1, −0.9] |
| Mains, 0 dB | 8.4 [5.7, 11.0] | −0.8 [−1.3, −0.4] | 45.0 [36.9, 53.1] | 29.0 [19.0, 39.0] | 8.5 [5.9, 11.1] |
| Muscle noise, 12 dB | −3.9 [−6.4, −1.3] | −4.5 [−6.9, −2.0] | 0.0 [−0.1, 0.0] | 4.8 [0.6, 9.0] | −3.7 [−6.2, −1.2] |
| Muscle noise, 0 dB | 5.8 [4.2, 7.4] | 6.1 [4.3, 8.0] | 0.0 [0.0, 0.0] | 8.9 [7.2, 10.5] | 5.9 [4.3, 7.4] |
| Electrode motion, 12 dB | −4.5 [−6.7, −2.3] | −4.8 [−7.0, −2.6] | 0.0 [−0.1, 0.0] | −2.0 [−4.2, 0.1] | −4.4 [−6.6, −2.1] |
| Electrode motion, 0 dB | 2.3 [1.6, 3.1] | 2.8 [1.9, 3.8] | 0.0 [0.0, 0.0] | 0.5 [0.2, 0.9] | 2.7 [1.9, 3.5] |
| Changing noise, 6 dB | 2.3 [−0.1, 4.7] | −1.4 [−2.7, −0.2] | 1.3 [1.3, 1.3] | 2.8 [1.2, 4.4] | 2.3 [0.0, 4.7] |
| Changing noise, 0 dB | 7.3 [5.3, 9.2] | 0.6 [0.1, 1.1] | 1.3 [1.3, 1.3] | 7.0 [5.9, 8.0] | 7.1 [5.3, 9.0] |

Strategy minus control, in dB. The confidence intervals are not corrected for the ten conditions:

| Condition | Strategy minus control | Strategy higher in |
|---|---|---|
| Baseline wander, 12 dB | 1.5 [−0.3, 3.2] | 10 of 14 |
| Baseline wander, 0 dB | −3.8 [−5.6, −1.9] | 1 of 14 |
| Mains, 12 dB | 20.1 [11.5, 28.8] | 14 of 14 |
| Mains, 0 dB | 20.5 [12.1, 28.9] | 14 of 14 |
| Muscle noise, 12 dB | 8.5 [5.7, 11.3] | 14 of 14 |
| Muscle noise, 0 dB | 3.0 [1.9, 4.2] | 14 of 14 |
| Electrode motion, 12 dB | 2.3 [0.7, 3.9] | 13 of 14 |
| Electrode motion, 0 dB | −2.1 [−2.9, −1.4] | 0 of 14 |
| Changing noise, 6 dB | 0.5 [−1.2, 2.1] | 8 of 14 |
| Changing noise, 0 dB | −0.1 [−1.5, 1.2] | 7 of 14 |

Error in the time with and without added noise, as mean RMSE in mV:

| | No processing | Fixed band-pass and notch | Quality-aware | Same steps everywhere |
|---|---|---|---|---|
| Noise present, 6 dB | 0.231 | 0.160 | 0.168 | 0.160 |
| Noise present, 0 dB | 0.461 | 0.181 | 0.202 | 0.185 |
| No noise present, 6 dB | 0 | 0.135 | 0.060 | 0.134 |
| No noise present, 0 dB | 0 | 0.137 | 0.074 | 0.135 |

**What this shows**

- **Changing noise, the case the strategy is meant for: no clear difference in SNR improvement** to the control or to the fixed filter. The strategy changed the noise-free parts about half as much, in all 14 recordings. In the noisy parts its mean error was slightly larger, without a clear difference.
- **One constant noise that the rules recognise** (mains, muscle noise): higher than the control in all 14 recordings.
- **Strong baseline wander and strong electrode motion: worse than the control.** Drift was recognised in 60 % of the segments at 0 dB, and electrode motion is not processed at all.
- **For mains alone, the RLS canceller with a generated sinusoid was better** than the strategy, but it does nothing against other noise.
- The limits transferred only in part. Without broadband noise, the low-pass ran in up to 15 % of the held-out segments, not in 5 %.

**What it does not show**

- That the advantage at mains and muscle noise is better preservation of the ECG. The original recording is the reference, *including its own drift*. The control removes that drift, and this counts as error. On synthetic signals, which have no drift of their own, the advantage at muscle noise disappears.
- Anything about patients in general. Thirteen of the 14 records are from the 200 series, which was selected for less common arrhythmias. The noise is a mathematical model.
- That the hypothesis is confirmed or refuted. This is one simple strategy with one set of rules.

### Synthetic signals

Design `quality_aware_synthetic.json`, 6 signals of 120 s, SNR improvement in dB. All beats have the same shape, so this checks the method only.

| Condition | Fixed band-pass and notch | Wavelet sym8, SURE | RLS mains canceller | Quality-aware | Same steps everywhere |
|---|---|---|---|---|---|
| Baseline wander, 6 dB | 19.0 [18.9, 19.2] | 24.8 [23.7, 26.0] | 0.0 [0.0, 0.0] | 0.0 [0.0, 0.0] | 14.4 [14.4, 14.5] |
| Mains, 6 dB | 27.5 [26.9, 28.1] | 0.1 [0.1, 0.1] | 58.8 [58.8, 58.9] | 62.7 [62.5, 62.8] | 26.6 [25.9, 27.3] |
| Muscle noise, 6 dB | 10.3 [10.3, 10.4] | 11.0 [10.6, 11.4] | 0.0 [0.0, 0.0] | 10.4 [10.4, 10.4] | 10.4 [10.3, 10.4] |
| Electrode motion, 6 dB | 4.1 [4.1, 4.1] | 5.1 [5.1, 5.1] | 0.0 [0.0, 0.0] | 0.0 [0.0, 0.0] | 4.5 [4.5, 4.5] |
| Changing noise, 6 dB | 13.9 [13.9, 13.9] | 1.7 [1.7, 1.7] | 1.3 [1.3, 1.3] | 4.3 [4.3, 4.3] | 13.0 [13.0, 13.1] |

Baseline wander at 6 dB stays below the limit, so the strategy does nothing and the fixed filter is far better. The same missed drift explains the result for changing noise.

### Processing time

Median for 120 s at 360 Hz on the development computer: fixed filters 1.2 ms, wavelet 1.8 ms, strategy 26 ms, RLS canceller 158 ms. The adaptive filters are loops in Python, so this compares implementations, not algorithms.

## Running the designs

```
.venv/bin/python experiments/scripts/run_experiment.py experiments/configurations/quality_aware_mitdb.json --data ~/data
```

It takes about two minutes and does not store signals. In the interface, the method is on *Adaptive Processing* and in every list of methods. The view *Decisions* shows each segment. A package contains them in `decisions.csv`.

## Limitations

- A limit makes the decision abrupt. A segment slightly below it is not processed at all.
- The rules know four kinds of noise. Others are not recognised.
- Strong noise of one kind can hide another, because the indicators are ratios.
- The mains frequency must be stated. It is not guessed.
- A segment and its surroundings are needed, so this is an offline method.
- The held-out records are now used. Changing the strategy in response to the results above requires new recordings for the next evaluation.

## Before drawing conclusions

1. Build the oracle control. If correct decisions do not help either, better indicators cannot.
2. Find a better indicator of drift, or a graded response in place of a limit.
3. Reproduce a published result with the fixed filters, so that the baselines are trusted.
4. Choose the noise and the two metrics of the trade-off beforehand, and use recordings from another database.
