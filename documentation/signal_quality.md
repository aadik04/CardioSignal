# Signal quality

A quality indicator measures a property of the *recording*. It says nothing about the health of a person, and a good value does not make a recording suitable for medical use.

## Proxies and the true SNR

On a real recording the true SNR cannot be computed, because the clean signal is unknown. What remains are **proxies**: properties that tend to change when noise is present. Each also reacts to things that are not noise.

| Indicator | Reacts to | Misleading when |
|---|---|---|
| Standard deviation, peak-to-peak | Overall amplitude | The ECG itself is large or small |
| Missing samples | Marked gaps | The device wrote zeros or repeated values instead |
| Flat fraction | Lead-off, disconnected input | Noise covers the flat line |
| Clipped fraction | Amplifier saturation | The file was filtered or resampled earlier |
| Baseline SD | Drift below 0.5 Hz | The heart rate is very low |
| Relative baseline drift | Drift that is large next to the ECG | Strong other noise hides the drift |
| Abrupt baseline change | Steps from electrode motion | The drift is fast, or wide abnormal beats occur |
| Slope ratio | Steep changes other than the QRS | Electrode motion is smooth: it hardly reacts then |
| Relative power above baseline (basSQI) | Drift below 1 Hz | The window is short |
| QRS band power ratio (pSQI) | Noise outside 5 to 15 Hz | Motion artifacts lie in the same band |
| Power above 40 Hz | Muscle and mains | The recorder already removed that band |
| Power above 40 Hz without mains | Muscle and other broadband noise | The recorder already removed that band |
| Mains peak above surroundings | A narrow line, however weak | Broadband noise covers the line |
| Mains power ratio | Mains interference | The stated mains frequency is wrong |
| Wavelet noise estimate | White noise near the Nyquist frequency | Noise is coloured |
| Kurtosis (kSQI) | Gaussian-like noise lowers it | Isolated spikes raise it |
| Skewness (sSQI) | Change of distribution | Leads differ in sign |

Formulas, fixed settings, and what each indicator can and cannot detect are on the *Reference* page. An indicator that needs a longer window than the chosen one is not computed.

## No built-in thresholds for flagging

No universal threshold separates good from bad recordings. Suitable values depend on the lead, the electrodes, the sampling frequency and the purpose. CardioSignal therefore presets none. You define rules, and a window is flagged if any rule applies. If a rule needs an indicator that is unavailable for a window and no other rule applies, the window is *undecided*, not good.

The [quality-aware strategy](quality_aware_strategy.md) needs limits in order to decide. It has defaults with a stated origin, and they are parameters, not general truths.

## Combined score

A score is optional and off by default. Each component turns an indicator $v_i$ into a quality between 0 and 1. Here $g_i$ is the value that counts as good and $p_i$ the one that counts as poor:

$$
q_i = \min\Bigl(1,\max\Bigl(0,\frac{v_i-p_i}{g_i-p_i}\Bigr)\Bigr),\qquad S=\frac{\sum_i w_i\,q_i}{\sum_i w_i}
$$

Instead of the weighted mean, the lowest $q_i$ can be used. Then one poor property cannot be outweighed.

| Component | Counts as 1 | Counts as 0 | Weight |
|---|---|---|---|
| Relative baseline drift | 0.19 | 1.8 | 1 |
| Abrupt baseline change | 0.51 | 2.4 | 1 |
| Mains power ratio | 0.0004 | 0.007 | 1 |
| Power above 40 Hz without mains | 0.0029 | 0.019 | 1 |
| Flat fraction | 0 | 0.1 | 1 |
| Clipped fraction | 0 | 0.01 | 1 |

- **End points.** 1 is the median and 0 the 99th percentile of 1073 segments of 8 s from 29 MIT-BIH records without added noise. Flat and clipped samples hardly occur there, so their end points are plain choices.
- **Weights** are equal, because nothing is known that would justify others.
- **Missing indicator.** The window gets no score. Leaving the component out would change the meaning.
- **No threshold.** The program does not divide scores into good and bad.

> The score is a heuristic for sorting windows of similar recordings. It is not a validated signal-quality index, and it says nothing about whether a recording is safe, normal or fit for diagnosis.

A sum hides *which* noise is present. The components are therefore always shown, and the quality-aware strategy decides by single indicators, never by the score. With a known SNR, the page also shows the AUC of the score, to be compared with that of the single indicators.

## Testing whether an indicator works

In a controlled experiment the true SNR of each window is known. The page *Signal Quality* uses it as follows:

1. Choose the SNR below which a window counts as low quality for your purpose.
2. For each indicator, read the **AUC**: the probability that a random low-SNR window ranks above a random high-SNR window. 0.5 is chance. The direction says whether high or low values indicate noise. An indicator without any separation has no direction.
3. **Spearman's correlation** with the SNR shows whether the relation is monotonic.
4. The table of flagged and missed windows gives sensitivity and specificity of your rules.

A window without a defined true SNR, because the clean signal is constant there, is left out of the AUC and the correlation. In the table it counts as undecided.

Three cautions:

- Windows of one recording are not independent, and overlapping windows share samples.
- An indicator chosen on some data looks better on the same data than elsewhere. Confirm it on recordings that played no part in the choice.
- If the noise level is constant over the segment, all windows have a similar SNR and there is little to separate. Give the noise components different onsets and durations, or use the noisy and clean intervals of the Noise Stress Test Database.

## Towards classification

The label "true SNR below a limit" can later serve for training a classifier. The engine contains none yet. Before adding one, define the task and the source of the labels, split by *person*, and compare with a single-indicator rule as the baseline. The [Research roadmap](research_roadmap.md) lists the requirements.
