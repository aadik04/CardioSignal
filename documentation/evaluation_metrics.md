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
| SNR improvement | SNR of the output minus SNR of the input | A smoothed ECG can gain SNR and lose its P waves |
| SNR | $10\log_{10}\frac{\sum s^2}{\sum e^2}$ | Does not say which part of the beat is damaged |
| RMSE | $\sqrt{\frac1N\sum e^2}$ | Dominated by the QRS complex |
| MAE | $\frac1N\sum\lvert e\rvert$ | Dominated by the long quiet intervals |
| Pearson correlation | normalised covariance | Ignores gain and offset: half the amplitude still scores 1 |
| PRD | $100\sqrt{\sum e^2/\sum s_{\text{raw}}^2}$ | An offset in the reference makes it look better |
| PRDN | $100\sqrt{\sum e^2/\sum(s-\bar s)^2}$ | Restates the SNR, see below |
| Estimated lag | shift with the largest cross-correlation | One number for a frequency-dependent delay |
| RMSE after alignment | RMSE after removing that lag | Separates delay from distortion only roughly |
| RMSE at the ends | RMSE of the parts that the edge exclusion leaves out | Mixes boundary effects with noise that was there anyway |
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
| RMSE while noise is present | RMSE in the time to which noise was added | Exists only if the noise fills a part of the window |
| RMSE while no noise is present | RMSE in the rest of the time. Caused by the method alone | On real recordings, removing their own noise counts as error |
| QRS amplitude change | median relative change of the peak-to-peak amplitude | Residual noise raises the amplitude and can hide flattening |

A denoiser that is good outside and bad inside the QRS region has traded one for the other. Always look at both.

## Shape of the average beat

Single beats are too noisy to measure a P wave. Therefore all **normal** beats in the window are aligned, and their median is taken sample by sample, at the same positions in reference and output. Random noise falls roughly with the square root of the number of beats. What stays is the change that the method makes to *every* beat.

| Metric | Definition |
|---|---|
| R peak shift | Position of the R peak, including a delay of the whole output |
| R amplitude change | Relative change of its height |
| QRS width change | Change of the full width at half the R amplitude |
| P and T amplitude change | Relative change of the height of the wave |
| P-R and R-T interval change | Shift of the P and T peak against the R peak *of the same signal* |
| ST level change | Change of the median from 80 to 100 ms after the R peak |

Heights count from the isoelectric level, the median from 80 to 50 ms before the R peak. P and T waves are measured on curves smoothed over 40 ms, because the highest sample would otherwise be a noise peak and noise would look like a growing wave.

**Limits**

- QRS width at half height is not the clinical QRS duration, and the ST level at a fixed time is not a clinical ST measurement. The waves are not delineated.
- The average hides what differs from beat to beat. A method that damages one beat in ten looks harmless here.
- At least three complete normal beats are needed. Records with abnormal beats only have no average beat.
- Nothing is reported for a wave that the reference does not show clearly, for example the P wave in atrial fibrillation. Above 100 beats per minute the T wave runs into the next P wave, and neither is measured. The reason appears in place of the value.
- In the **synthetic ECG all beats are equal**, so its average is unrealistically clean. Real beats vary, and the average of real beats is less certain than these numbers suggest.

## Origin of the remaining error

For added noise $v = \sum_i v_i$ and a linear method $L$, the error splits exactly:

$$
L(s+v)-s = \underbrace{Ls-s}_{\text{distortion}} + \sum_i\underbrace{Lv_i}_{\text{residue of noise type }i}
$$

*Filtering Laboratory* shows the RMS of each part, and the CSV export contains them. This tells whether a method fails because it damages the ECG or because it lets a certain noise pass, and which.

- The parts add up as waveforms. Their RMS values do not add up, since the parts can be correlated.
- For wavelet and adaptive methods **no split exists**. What they do to one component depends on the others. The program then gives the reason and the input levels only. Run one condition per noise type instead, as `mitdb_noise_types.json` does.
- On measured recordings, *distortion* includes the removal of noise that the recording already contained.

## With beat annotations only

Beats are detected with the XQRS detector of the WFDB package and compared with the annotations:

$$
Se = \frac{TP}{TP+FN}, \qquad PPV = \frac{TP}{TP+FP}, \qquad F_1 = \frac{2TP}{2TP+FP+FN}
$$

A detection counts if it lies within 150 ms of a beat (the convention of ANSI/AAMI EC57). Each beat and detection is used once, and the pairing with the most matches and then the smallest total distance is chosen. Timing error and timing bias refer to matched beats.

These metrics need no clean signal, so they also work on real noisy recordings with annotations. But they evaluate *detector and denoiser together*, and they saturate: on easy signals every method reaches 1. Perfect detection is compatible with a badly distorted waveform.

**The detector's own errors.** For every run with a reference, the detector also runs on the clean reference. *Results and Comparisons* shows this as a row of its own. If it already misses beats there, a missed beat in the output is no evidence against the method. Compare methods with that row, not with a perfect score.

**Limits of the detector.** XQRS looks for energy in the usual QRS band, learns its thresholds from the first beats and adapts them. Unusually wide, low or irregular beats and very short segments are difficult for it. There is only this one detector, so results cannot be checked with a second one.

Its performance on the first channel of all 48 MITDB records, without added noise, measured with version 0.7.0:

| Evaluation | Sensitivity | Positive predictive value |
|---|---|---|
| Whole records of 30 minutes | 99.2 % | 99.3 % |
| Separate segments of 30 s | 98.7 % | 99.4 % |

The average hides differences between records. In segments of 30 s, F1 is 0.85 for record 208, 0.88 for 108 and 0.94 for 207, and at least 0.97 for the others. In 4 % of the segments it is below 0.95. **Check the row of the detector for each recording before drawing conclusions from beat metrics, and prefer longer segments.** The detector does not react to the unit or a constant offset. It needs a sampling frequency above 40 Hz. In record 119, F1 fell from 1.00 to 0.96 at 100 Hz and to 0.91 at 60 Hz.

## Processing time

The time that the steps of a method took, in ms, and the same per minute of signal. Only the computation inside the algorithms counts. Reading data, making noise, building reference inputs, metrics, storage and display are left out. Each method runs once without being timed before its first measurement.

It is a single measurement per run on a computer that also does other things. Compare values within one experiment only. It says nothing about real-time use.

## What may serve as reference

| Kind | Meaning |
|---|---|
| Synthetic clean | Known exactly |
| Original before added noise | A real recording. Its own noise counts as signal, so removing it counts as error. |
| Paired recording | A second recording that *you* declare to be the clean original, for example MIT-BIH record 118 for NSTDB record 118e06 |
| None | Reconstruction metrics are not computed |

The output of an algorithm is never used as ground truth.

### Categories of evidence

| Category | Data | Metrics |
|---|---|---|
| 1 | Synthetic signal with a known clean reference | All |
| 2 | Real recording with controlled added noise, or with a declared pair | All. The reference is a *computational* one. It is not free of noise. |
| 3 | Recording without a verified clean reference | Beat detection against annotations only |

Every run states its category. Statistics of different categories are never combined. A primary metric that needs a reference is reported as a problem before the run if there is none.

In category 3, the indicators of *Signal Quality* describe the signal. They are not measures of error.

## Statistics

**Unit of analysis.** Ten noise seeds on one recording are ten measurements of the same heart. Treating them as ten subjects (pseudo-replication) gives p-values that are far too small. Runs are therefore averaged within each recording first, and $n$ counts recordings. With a single recording, seeds become the unit, and a note says that the result does not generalise.

A recording here means an **independent source**, not a file. These count as one:

- several segments or channels of one recording,
- noisy and filtered copies and the recording they were made from,
- NSTDB records made from the same MIT-BIH record, and that record itself,
- MIT-BIH records 201 and 202, which come from one person,
- files with identical data.

CardioSignal cannot know that two other files come from one person. State it under *Independent source* in the *Experiment Center*. Use a code, not a name.

**Summary.** Mean, sample standard deviation, Student $t$ confidence interval of the mean, median, quartiles and range. The quartiles use linear interpolation. The interval assumes roughly normal values, which a few units cannot confirm.

**Paired comparison** with a chosen baseline: mean difference with confidence interval, effect size $d_z$ (mean difference divided by the standard deviation of the differences), paired $t$-test, Wilcoxon signed-rank test, and a Shapiro-Wilk check of the differences. Pairs are formed between runs with the identical input. A run without a partner is left out, and a note gives the number. The Holm correction covers the methods within one noise condition, or on request all comparisons shown for the chosen metric. With filters set, that is fewer than the experiment contains. It does *not* cover several metrics or repeated looks at the data.

Notes point out broken or uncheckable assumptions. With fewer than six units, the two-sided Wilcoxon test cannot reach $p < 0.05$ at all.

On synthetic recordings the variance between "subjects" is only the variation of the generator. Tiny p-values are then easy to obtain and mean little.
