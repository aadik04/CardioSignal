# Mathematical foundations

Conventions shared by the whole engine. Symbols: $x[n]$ is a uniformly sampled signal of $N$ samples, $f_s$ the sampling frequency in Hz, $s$ the clean reference, $\hat s$ a processed signal.

## Sampling

A frequency can only be represented below the **Nyquist frequency** $f_s/2$. Content above it is folded to lower frequencies (aliasing) and cannot be separated afterwards. Consequences in the engine:

- Every cutoff, mains frequency and harmonic is checked against $f_s/2$ of the actual recording. Values at or above it are rejected, not clipped.
- The sampling frequency is never assumed. CSV files need a time column or an explicit value. WFDB headers without a frequency are rejected, although the format defines a default of 250 Hz.
- Downsampling uses an anti-aliasing filter (`scipy.signal.resample_poly`).
- All algorithms assume uniform sampling. A time column that deviates from a uniform grid by more than its own rounding plus 1 % of the interval is rejected.

Missing samples stay missing (NaN). By default a segment with gaps is refused. On request, gaps up to 50 ms are filled linearly. Longer gaps are never filled, because that would invent waveform.

## Spectra

**Amplitude spectrum** of a whole segment, with a Hann window $w$ after mean removal:

$$
A_k = \frac{2\,|X_k|}{\sum_n w[n]}
$$

The factor 2 is omitted at 0 Hz and at the Nyquist frequency. A sinusoid of amplitude $A$ whose frequency falls on a bin reads $A$. Between bins it reads up to 1.4 dB less.

**Power spectral density** by Welch's method in units²/Hz: Hann windows of 4 s by default, 50 % overlap, mean removed per segment. The integral over frequency approximates the variance. Longer segments resolve finer detail, with fewer averages and hence more scatter. The resolution $1/T$ of a segment of length $T$ is shown below the chart.

**Spectrogram**: the same density in short windows, 0.5 s by default. Time and frequency resolution trade against each other: $\Delta f = 1/T$.

## Linear filters

A linear time-invariant filter is described by its frequency response $H(f)$: magnitude $|H|$ and phase.

**Causal filtering** passes the signal once in the forward direction, as a real-time system must. IIR filters then delay different frequencies differently, which changes the shape of the QRS complex and the ST segment even where the magnitude is flat.

**Zero-phase filtering** passes the signal forward and backward. The phase cancels, but

$$
H_{\text{eff}}(f) = |H(f)|^2 .
$$

The attenuation in dB doubles, and a cutoff defined at −3 dB becomes the −6 dB point. The method needs the future of the signal, so it says nothing about real-time performance. The interface always labels the two modes and plots the effective response. [Fixed and wavelet filters](algorithms.md) treats both modes and the assumptions at the ends in detail.

**Stability.** IIR filters are designed and run as second-order sections. A design whose largest pole magnitude $r$ reaches 1 is rejected.

**Transients.** The slowest mode of a stable filter decays as $r^n$. The engine calls the time until $r^n = 10^{-3}$ the settling time:

$$
n_{\text{settle}} = \left\lceil \frac{\ln 10^{-3}}{\ln r} \right\rceil
$$

A 0.5 Hz high-pass needs seconds. Zero-phase filtering therefore pads the ends over the settling time where the segment is long enough, and a warning appears if the settling time exceeds the part of the segment that is excluded from evaluation.

## Signal-to-noise ratio

Two definitions are in use, and they give different numbers for the same mixture.

**Power definition** (default):

$$
\mathrm{SNR} = 10\log_{10}\frac{\operatorname{var}(s)}{\operatorname{var}(n)}
$$

Variance is used instead of mean square, since a constant electrode offset carries no waveform information but would dominate the power.

**QRS-amplitude definition**, after the WFDB program `nst` that was used to build the Noise Stress Test Database:

$$
\mathrm{SNR} = 10\log_{10}\frac{\bar A_{pp}^2/8}{\bar N}
$$

$\bar A_{pp}$ is the trimmed mean of the QRS peak-to-peak amplitudes within 50 ms of the beats. As in `nst`, only the first 300 normal beats count; ventricular and fusion beats do not. $\bar N$ is the square of the trimmed mean of the RMS noise in one-second blocks.

An ECG is flat most of the time, so its variance is small compared with its QRS amplitude. For the default synthetic ECG the second definition reads about 10 dB more than the first, and for MIT-BIH record 118 about 15 dB more. **Always state which definition a reported SNR uses.** CardioSignal shows both.

This implementation was checked against the Noise Stress Test Database. Applied to the originals and the scaled noise, it reproduces the stated SNR of all 12 records in both channels within 0.2 dB.

## Synthetic ECG

Each beat is a sum of five Gaussian waves placed relative to its R peak time $r_k$:

$$
s(t) = \sum_k \sum_{w\in\{P,Q,R,S,T\}} a_w \exp\left(-\frac{(t-r_k-\delta_{w,k})^2}{2\sigma_{w,k}^2}\right)
$$

| Wave | $a_w$ (mV) | $\delta_w$ (s) | $\sigma_w$ (s) |
|---|---|---|---|
| P | 0.12 | −0.170 | 0.022 |
| Q | −0.10 | −0.028 | 0.008 |
| R | 1.10 | 0 | 0.010 |
| S | −0.25 | 0.030 | 0.009 |
| T | 0.30 | $0.270\sqrt{RR}$ | $0.045\sqrt{RR}$ |

These are the defaults. Under *Waveform shape*, the amplitudes of all five waves can be set, as well as the offsets and widths of the P and T waves and a factor that stretches the QRS complex. Negative amplitudes invert a wave. For the T wave, $RR$ is the preceding interval in seconds.

RR intervals vary with a respiratory sinusoid and independent Gaussian variation:

$$
RR_k = \frac{60}{HR} + A\sin(2\pi f_r r_{k-1}) + \sigma_{RR}\,z_k, \qquad RR_k \ge 0.3\ \text{s}
$$

Only the $z_k$ are random. They come from the seed.

Beats just before and after the recording are included, since their waves can reach into it. The intervals between earlier beats are set to the mean.

**Refused shapes.** The spectrum of a Gaussian falls as $\exp(-2\pi^2\sigma^2f^2)$. It must have fallen to 1/1000 at the Nyquist frequency for the narrowest wave, or the generator asks for a higher rate. P and T waves that overlap their own QRS complex, taken as two standard deviations to either side, are refused as well.

**Fast rhythms.** The model shortens the T wave with the rate but not the PR interval. With the defaults, T and the next P wave merge above about 130 beats per minute. The recording then carries a note.

The amplitudes are plausible teaching values, not population estimates. The use of Gaussian waves follows McSharry et al. (IEEE Trans Biomed Eng 2003; 50(3):289-294), but this is not their system of differential equations: the closed form gives an exact reference.

A synthetic ECG is not clinically validated and does not represent a person. What the model lacks: arrhythmias, beat-to-beat changes of shape, axis changes with respiration, pacing, and every kind of pathology. A method that works on it has passed a first check only.
