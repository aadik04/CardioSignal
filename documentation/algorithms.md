# Fixed and wavelet filters

What each method does, what it assumes and where it fails. Current parameters, defaults and references are on the *Reference* page. Adaptive filters have [their own page](adaptive_algorithms.md).

## Why filtering an ECG is a compromise

| Component | Approximate band |
|---|---|
| Baseline wander | below 0.5 Hz |
| ST segment and T wave | from well below 1 Hz to 10 Hz |
| QRS complex | mostly 5 to 40 Hz, with detail above 100 Hz |
| Mains interference | 50 or 60 Hz and harmonics |
| Muscle noise | 20 Hz to several hundred Hz |

The bands overlap. A high-pass that removes drift also touches the ST segment, and a low-pass that removes muscle noise also flattens the R peak. Presets such as 0.5 to 40 Hz are common in monitoring. They are too narrow for diagnostic ECG, where recommendations ask for a wider band.

## Butterworth filters

$$
|H(j\Omega)|^2 = \frac{1}{1+(\Omega/\Omega_c)^{2N}}
$$

No ripple in the passband and a moderate slope of about $6N$ dB per octave for order $N$. For band-pass and band-stop designs the order applies to each edge, so the filter has $2N$ poles.

- The cutoff is the −3 dB point of one pass. In zero-phase mode it becomes the −6 dB point.
- A 0.5 Hz high-pass at 360 Hz settles in about 3 s for order 2 and about 6 s for order 4. Short segments consist largely of transients. The interface warns about this.
- Causal mode shifts frequencies by different amounts. On an ECG this can lower the SNR far more than the noise it removes, although the waveform looks clean. Compare *RMSE* with *RMSE after alignment*.

Implementation: `scipy.signal.butter`, second-order sections, `sosfiltfilt` or `sosfilt`.

## Chebyshev, elliptic and Bessel filters

| Design | Ripple | The cutoff means |
|---|---|---|
| Chebyshev I | passband | end of the passband, at the ripple level |
| Chebyshev II | stopband | start of the stopband, at the stated attenuation |
| Elliptic | both | end of the passband, at the ripple level |
| Bessel | none | phase-normalised cutoff |

Equal cutoffs therefore do not mean equal filters. Compare the plotted responses. Steeper designs ring longer after each QRS complex.

## Windowed FIR filters

$$
y[n] = \sum_{k=0}^{M} h[k]\,x[n-k], \qquad h[k] = w[k]\,h_{\text{ideal}}[k-M/2]
$$

The symmetric impulse response delays all frequencies by exactly $M/2$ samples, so there is no phase distortion even in causal mode, only delay. The cutoff is the −6 dB point.

The transition band is about $3.3 f_s/M$ wide for a Hamming window. At 360 Hz an order of 600 gives 2 Hz. That is fine for a 40 Hz low-pass and useless for a 0.5 Hz high-pass, which needs an order in the thousands. The engine warns when the transition is much wider than the lowest cutoff.

| Mode | Delay | Magnitude |
|---|---|---|
| Delay compensated (default) | removed afterwards, offline | applied once |
| Causal | $M/2$ samples | applied once |
| Zero phase | none, offline | applied twice |

## Notch filter

$$
H(z) = b\,\frac{1-2\cos\omega_0 z^{-1}+z^{-2}}{1-2b\cos\omega_0 z^{-1}+(2b-1)z^{-2}}, \qquad b = \frac{1}{1+\tan(\Delta\omega/2)},\quad \Delta\omega = \frac{\omega_0}{Q}
$$

Removes a narrow band around a known frequency. The quality factor $Q$ is the frequency divided by the −3 dB bandwidth. A high $Q$ spares more of the ECG but rings longer after each QRS complex and fails when the mains frequency drifts. Optional notches at harmonics must lie below the Nyquist frequency.

## Wavelet denoising

The discrete wavelet transform splits the signal into octave bands. The QRS complex produces few large coefficients, white noise many small ones. Shrinking small coefficients towards zero removes mostly noise:

$$
\hat s = W^{-1}\,\eta_\lambda(Wx), \qquad \eta^{\text{soft}}_\lambda(d) = \operatorname{sgn}(d)\max(|d|-\lambda, 0)
$$

| Choice | Options | Remarks |
|---|---|---|
| Wavelet | db, sym, coif, bior families | sym8 and db4 resemble the QRS shape |
| Level $L$ | 1 to the longest that the segment allows | The approximation covers 0 to $f_s/2^{L+1}$ |
| Threshold | universal, minimax, SURE, BayesShrink, manual | Universal is smooth and removes most ECG detail |
| Shrinkage | soft, hard, garrote | Soft lowers peaks, hard can leave spikes |
| Noise estimate | global or per level | See below |
| Remove approximation | off by default | Removes baseline wander, and ECG content in that band |

The noise level is estimated as $\hat\sigma = \operatorname{median}|d_1|/0.6745$ from the finest level.

**Global or per level.** The global estimate assumes white noise. Per-level estimates adapt to coloured noise, but they assume that noise dominates in *every* level. Below about 15 Hz the ECG itself dominates. The estimate then measures the ECG and the threshold removes it, even from a noise-free signal. The engine warns when this combination is chosen.

The transform is not shift-invariant, so small oscillations can appear near the QRS complex. It works on the whole segment and is not a real-time method.

Implementation: PyWavelets for the transform and shrinkage. The threshold rules are implemented here and tested against direct minimisation and published formulas.

## No processing

The control. A method that does not beat it on a metric has made the signal worse in that respect. Include it in every experiment.
