# Scientific assumptions

Every result of CardioSignal rests on the assumptions below. Each one names what follows if it does not hold. State those that matter in a manuscript.

## Signals and references

| Assumption | If it does not hold |
|---|---|
| Sampling is uniform at the stated frequency | Every frequency and duration is wrong. Irregular time columns are refused, but a wrong number that you enter cannot be noticed. |
| The noise is additive: noisy = clean + noise | Effects such as gain changes, saturation or a lost contact are not described |
| Added noise is independent of the ECG | Real motion artifacts can depend on breathing and movement, and so on the heartbeat |
| The recording before noise was added is the reference | It contains noise of its own. A method that removes this noise is charged with an error. The effect is largest at high SNR. |
| A paired clean recording fits sample for sample | A shift appears as error. The import does not align recordings. |
| The synthetic ECG is a model | Every beat has the same shape and there are no arrhythmias. Methods that rely on repetition look better than on people. Its results check a method and say nothing about physiological variability. |

## Noise level

- SNR is a ratio of variances over the whole segment by default. A constant offset does not count as signal, and slow drift in the recording does.
- One number does not describe noise that comes and goes. In changing noise, the local SNR differs from the stated one.
- The QRS-amplitude definition of NSTDB gives values that are several dB higher. Values of different definitions cannot be compared.

## Methods

- **Fixed filters** assume that signal and noise lie in different frequency bands. The QRS complex and muscle noise overlap, so no linear filter separates them.
- **Forward-backward filtering** uses future samples and applies the magnitude response twice. Its results do not carry over to real-time use.
- **Wavelet thresholding** assumes that the ECG consists of few large coefficients and that the finest level contains mostly noise. A clean, sharp QRS complex violates the second part.
- **Adaptive filters** assume a reference that is related to the noise and free of ECG. Whatever ECG it contains is removed from the output. The examination of the reference finds strong leakage only while the noise is moderate.
- **The simulated sensor** sees the noise that was added. No real sensor does, so its results are an upper bound.
- **The quality-aware strategy** assumes that its indicators show the noise that is present and that its limits, chosen on 29 recordings of one database, fit elsewhere. Neither is established.

## Metrics

- The mean is removed before comparing, and one second at each end is left out. Both are settings and apply equally to all methods.
- Error metrics weigh all samples equally. The QRS complex takes up a small part of them, so a small RMSE is compatible with a damaged QRS complex.
- Wave shapes are measured on the average beat of the normal beats. Damage to single beats can stay hidden.
- Beat metrics assume that the detector works on the clean signal. [Evaluation metrics](evaluation_metrics.md) shows where it does not.
- The combined quality score is a weighted mean of chosen indicators. Weights and end points are conventions, not measurements.

## Statistics

- Recordings of different people are independent. Files, segments and seeds of one source are averaged first. The program knows the relations within MIT-BIH and NSTDB and among its own copies. All others must be stated.
- The $t$-test and its interval assume that the differences are roughly normal, or that there are many. The program tests this, but with few recordings such a test finds little.
- The Wilcoxon test assumes that the differences are distributed symmetrically.
- The recordings stand for a population. Those of MITDB were partly selected for uncommon arrhythmias, so they do not represent people in general.
- The Holm correction covers the comparisons of one metric. It does not know how many metrics, designs or settings were tried.
