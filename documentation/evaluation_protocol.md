# Evaluation protocol

A protocol for comparing denoising methods with CardioSignal so that the conclusions hold. Fix the decisions below **before** looking at results, and write them into `research/methodology/`.

## 1. State one question

Name the methods, the noise, the range of SNR and **one primary metric**. Everything else is secondary or exploratory. With 30 metrics, several noise levels and several methods, some comparison will look favourable by chance. Set the primary metric in the *Experiment Center*. It is stored with the experiment, so everyone can see that it was chosen before the results.

A suitable form: *"For recorded electrode motion between 0 and 12 dB (QRS-amplitude definition), does method A give a lower QRS-region RMSE than method B, averaged over recordings?"*

## 2. Choose the evidence level

| Data | Supports | Does not support |
|---|---|---|
| Synthetic ECG, synthetic noise | The method works as derived. Exact error analysis. | Anything about real ECGs |
| Real ECG, added synthetic noise | Behaviour on real waveforms | Behaviour under real noise |
| Real ECG, added recorded noise | Behaviour close to real conditions | Noise that depends on the ECG or on movement |
| Real noisy ECG with annotations | Effect on beat detection | Waveform fidelity |

Go through the levels in this order. A method that fails on one level need not be tried on the next.

## 3. Separate development and test data

Tune parameters on one set of recordings and report on another, split by **person**. `experiments/mitdb_split.json` holds the division used for the [quality-aware strategy](quality_aware_strategy.md). Its evaluation records have been used once. MIT-BIH records 201 and 202 come from one person. Parameters that were tuned on the test recordings make every method look better than it is, and the most adjustable method the most.

Tune every method with equal effort. A tuned new method against a baseline with default settings is not a fair comparison.

## 4. Choose the segment and the edge exclusion

- Take the longest settling time of all methods (shown under *Processing* in the laboratories), including the convergence of adaptive filters. Set the edge exclusion above it.
- Make the segment much longer than twice the exclusion. One to two minutes is a reasonable start.
- Use the same segment and exclusion for all methods. The engine enforces this within an experiment.

## 5. Choose the noise conditions

- State the SNR definition. The two definitions differ by several dB to about 15 dB on the same signal.
- Cover the range in which methods fail, not only the range in which they work.
- Include the condition without added noise. It shows the pure distortion of each method.
- Include every noise type alone as well as the mixture. A mixture alone does not show which type a nonlinear method handles poorly.
- Use several seeds per recording. They reduce the random variation within a recording, but they do **not** increase the sample size.

## 6. Always include the controls

- *No processing*, since a filter can be worse than nothing.
- One conventional method with sensible settings.
- For adaptive methods with a simulated sensor: say in every table that the reference is privileged.
- Do not put causal and offline methods into one ranking. They answer different questions.

## 7. Decide on the sample size

The independent recording is the unit. With fewer than 6 recordings, the two-sided Wilcoxon test cannot reach $p<0.05$, whatever the effect. For a paired $t$-test with 80 % power at the two-sided 5 % level, the approximate number of recordings is

| Expected effect $d_z$ | Recordings |
|---|---|
| 0.5 | 34 |
| 0.8 | 15 |
| 1.0 | 10 |
| 1.5 | 6 |

Estimate $d_z$ from a pilot on the *development* recordings.

## 8. Run and check

1. Run the experiment. Look at failed runs first; a method that fails on difficult recordings otherwise appears better than it is.
2. Look at the signals of the best, the median and the worst run of each method. The error signal reveals damage that no single number shows.
3. Repeat the experiment with *Repeat*. All runs should be identical.
4. Export the package and archive it with the manuscript.

## 9. Report

- Number of recordings and people, segments, seeds, excluded data with reasons.
- SNR definition and scope, noise source, edge exclusion, offset convention.
- For each method: parameters, processing class, reference input.
- Mean difference with confidence interval first, then the test and its assumption checks.
- The correction for multiple comparisons. The built-in Holm correction covers the methods within one condition, or all comparisons shown for one metric. State which. Correct for several metrics separately.
- Conditions in which the proposed method is worse. They belong in the main text.
- Experiment identifiers, configuration digests and software versions.

A result that is not significant does not show that two methods are equal. Judge that from the confidence interval.

[Example experiment](example_experiment.md) shows a complete run with its output and what may be concluded from it.

## What the platform does not decide

It never names a best method, since metrics measure different things. Whether an improvement of 1 dB matters is a scientific judgement that needs an argument, ideally one written down before the experiment.
