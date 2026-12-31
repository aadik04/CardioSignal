# Evaluation metrics

$s$ is the clean reference, $\hat s$ the signal under test, $e = s-\hat s$. All sums run over the evaluation window.

## Conventions

**Constant offset.** By default the mean of each signal over the window is removed before comparison, since most ECG filters remove the electrode offset. The alternative *raw* compares the values as they are.

**Edges.** One second at each end is excluded by default, equally for all methods. If a method needs longer to settle, a warning says so. For fair comparisons choose a value above the longest settling time and correspondingly long segments.

**Input values.** Every metric is also computed for the unprocessed input. The improvement is the difference.

**Undefined values** are shown as *n/a* with the reason. For example, the SNR of an error-free signal is infinite.

## With a clean reference

| Metric | Definition | Blind spot |
|---|---|---|
| SNR | $10\log_{10}\frac{\sum s^2}{\sum e^2}$ | Does not say which part of the beat is damaged |
| RMSE | $\sqrt{\frac1N\sum e^2}$ | Dominated by the QRS complex |
| MAE | $\frac1N\sum\lvert e\rvert$ | Dominated by the long quiet intervals |
| Pearson correlation | normalised covariance | Ignores gain and offset: half the amplitude still scores 1 |
| PRD | $100\sqrt{\sum e^2/\sum s_{\text{raw}}^2}$ | An offset in the reference makes it look better |
| PRDN | $100\sqrt{\sum e^2/\sum(s-\bar s)^2}$ | Restates the SNR, see below |
| Estimated lag | shift with the largest cross-correlation | One number for a frequency-dependent delay |
| RMSE after alignment | RMSE after removing that lag | Separates delay from distortion only roughly |
| Log-spectral distance | RMS difference of the spectra in dB, 0.5 to 40 Hz | Ignores phase, stresses weak bands |
| Mean coherence | $\lvert P_{s\hat s}\rvert^2/(P_sP_{\hat s})$, 0.5 to 40 Hz | Not affected by any linear time-invariant filter |

With the mean removed,

$$
\mathrm{PRDN} = 100\cdot 10^{-\mathrm{SNR}/20}.
$$

SNR, PRDN and RMSE on one recording are the same information in different units. Reporting all three as agreement between metrics would be misleading.

**"SNR" of an output includes distortion.** A filter that removes all noise and flattens the R peak has a limited SNR, because the lost peak counts as error. This is intended.

## With a clean reference and beat annotations

| Metric | Definition | Blind spot |
|---|---|---|
| QRS-region RMSE | RMSE within 50 ms of the beats | Wide beats extend further |
| RMSE outside QRS | RMSE elsewhere: P, ST, T | Does not separate these waves |
| QRS amplitude change | median relative change of the peak-to-peak amplitude | Residual noise raises the amplitude and can hide flattening |

A denoiser that is good outside and bad inside the QRS region has traded one for the other. Always look at both.

## With beat annotations only

Beats are detected with the XQRS detector of the WFDB package and compared with the annotations:

$$
Se = \frac{TP}{TP+FN}, \qquad PPV = \frac{TP}{TP+FP}, \qquad F_1 = \frac{2TP}{2TP+FP+FN}
$$

A detection counts if it lies within 150 ms of a beat (the convention of ANSI/AAMI EC57). Each beat and detection is used once, and the pairing with the most matches and then the smallest total distance is chosen. Timing error and timing bias refer to matched beats.

These metrics need no clean signal, so they also work on real noisy recordings with annotations. But they evaluate *detector and denoiser together*, and they saturate: on easy signals every method reaches 1. Perfect detection is compatible with a badly distorted waveform.

## What may serve as reference

| Kind | Meaning |
|---|---|
| Synthetic clean | Known exactly |
| Original before added noise | A real recording. Its own noise counts as signal, so removing it counts as error. |
| Paired recording | A second recording that *you* declare to be the clean original, for example MIT-BIH record 118 for NSTDB record 118e06 |
| None | Reconstruction metrics are not computed |

The output of an algorithm is never used as ground truth.

## Statistics

**Unit of analysis.** Ten noise seeds on one recording are ten measurements of the same heart. Treating them as ten subjects (pseudo-replication) gives p-values that are far too small. Runs are therefore averaged within each recording first, and $n$ counts recordings. With a single recording, seeds become the unit, and a note says that the result does not generalise. Several segments of one recording also count as one recording. If a dataset has several recordings of one person, such as MIT-BIH 201 and 202, include only one of them.

**Summary.** Mean, sample standard deviation, Student $t$ confidence interval of the mean, median and range.

**Paired comparison** with a chosen baseline: mean difference with confidence interval, effect size $d_z$ (mean difference divided by the standard deviation of the differences), paired $t$-test, Wilcoxon signed-rank test, and a Shapiro-Wilk check of the differences. The Holm correction covers the methods within one noise condition. It does *not* cover several metrics, conditions or repeated looks at the data.

Notes point out broken or uncheckable assumptions. With fewer than six units, the two-sided Wilcoxon test cannot reach $p < 0.05$ at all.

On synthetic recordings the variance between "subjects" is only the variation of the generator. Tiny p-values are then easy to obtain and mean little.
