# Signal quality

A quality indicator measures a property of the *recording*. It says nothing about the health of a person, and a good value does not make a recording suitable for medical use.

## Proxies and the true SNR

On a real recording the true SNR cannot be computed, because the clean signal is unknown. What remains are **proxies**: properties that tend to change when noise is present. Each also reacts to things that are not noise.

| Indicator | Reacts to | Misleading when |
|---|---|---|
| Standard deviation, peak-to-peak | Overall amplitude | The ECG itself is large or small |
| Flat fraction | Lead-off, disconnected input | Noise covers the flat line |
| Clipped fraction | Amplifier saturation | The file was filtered or resampled earlier |
| Baseline SD | Drift below 0.5 Hz | The heart rate is very low |
| Relative power above baseline (basSQI) | Drift below 1 Hz | The window is short |
| QRS band power ratio (pSQI) | Noise outside 5 to 15 Hz | Motion artifacts lie in the same band |
| Power above 40 Hz | Muscle and mains | The recorder already removed that band |
| Mains power ratio | Mains interference | The stated mains frequency is wrong |
| Wavelet noise estimate | White noise near the Nyquist frequency | Noise is coloured |
| Kurtosis (kSQI) | Gaussian-like noise lowers it | Isolated spikes raise it |
| Skewness (sSQI) | Change of distribution | Leads differ in sign |

Formulas are on the *Reference* page. An indicator that needs a longer window than the chosen one is not computed.

## No built-in thresholds

No universal threshold separates good from bad recordings. Suitable values depend on the lead, the electrodes, the sampling frequency and the purpose. CardioSignal therefore presets none. You define rules, and a window is flagged if any rule applies. If a rule needs an indicator that is unavailable for a window and no other rule applies, the window is *undecided*, not good.

## Testing whether an indicator works

In a controlled experiment the true SNR of each window is known. The page *Signal Quality* uses it as follows:

1. Choose the SNR below which a window counts as low quality for your purpose.
2. For each indicator, read the **AUC**: the probability that a random low-SNR window ranks above a random high-SNR window. 0.5 is chance. The direction says whether high or low values indicate noise. An indicator without any separation has no direction.
3. **Spearman's correlation** with the SNR shows whether the relation is monotonic.
4. The table of flagged and missed windows gives sensitivity and specificity of your rules.

Three cautions:

- Windows of one recording are not independent, and overlapping windows share samples.
- An indicator chosen on some data looks better on the same data than elsewhere. Confirm it on recordings that played no part in the choice.
- If the noise level is constant over the segment, all windows have a similar SNR and there is little to separate. Give the noise components different onsets and durations, or use the noisy and clean intervals of the Noise Stress Test Database.

## Towards classification

The label "true SNR below a limit" can later serve for training a classifier. The engine contains none yet. Before adding one, define the task and the source of the labels, split by *person*, and compare with a single-indicator rule as the baseline. The [Research roadmap](research_roadmap.md) lists the requirements.
