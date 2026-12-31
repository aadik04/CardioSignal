# Fixed and wavelet filters

What each method does, what it assumes and where it fails. Current parameters and defaults are on the *Reference* page. Adaptive filters have [their own page](adaptive_algorithms.md).

> A smoother waveform is not a more accurate one. Judge a filter by its error against a reference, by the shape of the average beat and by what it removes, not by how clean the output looks.

## Why filtering an ECG is a compromise

| Component | Approximate band |
|---|---|
| Baseline wander | below 0.5 Hz |
| ST segment and T wave | from well below 1 Hz to 10 Hz |
| QRS complex | mostly 5 to 40 Hz, with detail above 100 Hz |
| Mains interference | 50 or 60 Hz and harmonics |
| Muscle noise | 20 Hz to several hundred Hz |

The bands overlap. A high-pass that removes drift also touches the ST segment, and a low-pass that removes muscle noise also flattens the R peak. The preset of 0.5 to 40 Hz is common in monitoring and too narrow for diagnostic ECG. The recommendations of Kligfield et al. (2007) ask for a low-frequency cutoff of 0.05 Hz, relaxed to 0.67 Hz for filters without phase distortion, and for an upper cutoff of at least 150 Hz in adults.

## Which method for which noise

| Noise | Reasonable | Unsuitable, and why |
|---|---|---|
| Baseline wander | High-pass, zero phase; long FIR; removing the wavelet approximation | Low-pass and notch: they pass low frequencies unchanged. Causal 0.5 Hz high-pass: it deforms ST and T. |
| Mains | Notch; narrow band-stop if the frequency drifts | High-pass: passes 60 Hz. Wavelet thresholding: its bands are an octave wide and 60 Hz shares one with the QRS complex. |
| Muscle noise | Low-pass; wavelet shrinkage | Notch and high-pass: they remove a small part of a broad spectrum. |
| Electrode motion | No fixed filter works well | It overlaps the ECG in the whole band. |
| White noise | Low-pass; wavelet shrinkage with the global estimate | Notch, high-pass |

A filter for a noise that is not present only distorts. The example designs listed [below](#example-designs) let you check these statements.

## Causal and zero-phase filtering

Every recursive filter offers two modes. The mode is stored with each run, shown with each result and never changed by the program.

| | Causal | Zero phase |
|---|---|---|
| Passes | once, forward | forward, then backward |
| Response | $H(f)$ | $\lvert H(f)\rvert^2$ |
| Phase | delay that depends on frequency | none |
| Attenuation at the cutoff of a Butterworth filter | 3 dB | 6 dB |
| Needs future samples | no | yes, so it is **offline only** |

**Why causal filters delay.** An output that depends only on past samples cannot react before the input does. The delay of a narrow group of frequencies is the group delay

$$
\tau(f) = -\frac{1}{2\pi}\frac{\mathrm d\varphi(f)}{\mathrm d f}.
$$

If $\tau$ is constant, the ECG arrives late but unchanged. If it varies, the P, QRS and T waves are shifted against each other and change shape. For a high-pass near 0.5 Hz this shows as a displaced ST level and a deformed T wave, although the magnitude response looks harmless there.

**Why forward-backward filtering cancels the phase.** The second pass runs on the reversed signal and contributes $H^*(f)$. The product $H H^* = \lvert H\rvert^2$ is real. The price is a squared magnitude: ripple and attenuation in dB double, and the band becomes narrower. The program does not compensate for this by changing the design. It plots the effective response and measures the −3 dB edges on it.

A result in zero-phase mode says nothing about what a monitor could do in real time.

### Boundaries

A filter needs samples from before the segment, and in zero-phase mode also from after it. They do not exist and must be assumed:

| Method | Assumption |
|---|---|
| Recursive, zero phase | The ends are extended by odd reflection, $2x_0 - x_n$, which continues level and slope. The extension covers the settling time or, in short segments, all available samples. The start state is that of a constant input. |
| Recursive, causal | The input has always been equal to its first sample. |
| FIR, delay compensated or zero phase | Odd reflection over half the filter length, or the whole length for two passes. |
| FIR, causal | The input has always been equal to its first sample. |
| Wavelet | Even (symmetric) reflection at every level. |

These are assumptions, so the ends are less reliable. The settling time in the interface, the time in which the slowest mode decays to 0.1 %, tells how far the effect reaches. *RMSE at the ends* reports the error of the excluded parts, and a warning appears if the exclusion is shorter than the settling time. Gustafsson (1996) derives start states that make the order of the two passes irrelevant. That method is not used here.

## Reading the frequency response

The chart shows magnitude, phase and delay **of the chosen mode**, for the whole chain, over frequency in Hz up to the Nyquist frequency.

- **Cutoff marks** come from the design. **−3 dB edges** are measured on the response. They differ for most families and in zero-phase mode.
- The magnitude axis ends at a fixed level, since a notch reaches minus infinity.
- **Phase** is known only up to multiples of 360°. The curve is anchored in the passband. At a frequency that is removed completely, phase is undefined and the line has a gap.
- **Delay variation from 5 to 15 Hz** measures how strongly a causal filter deforms the QRS complex.
- Wavelet and adaptive methods have no frequency response, because what they do depends on the signal. The interface says so instead of drawing one.

## Butterworth filters

$$
|H(j\Omega)|^2 = \frac{1}{1+(\Omega/\Omega_c)^{2N}}
$$

$\Omega$ is the analogue angular frequency, $\Omega_c$ the cutoff and $N$ the order. No ripple anywhere, maximally flat in the passband, and a slope of about $6N$ dB per octave.

- The cutoff is the −3 dB point of one pass. In zero-phase mode it becomes the −6 dB point.
- For a low-pass, the phase at the cutoff is $-45°\cdot N$.
- A 0.5 Hz high-pass at 360 Hz settles in about 3 s for order 2 and about 6 s for order 4. Short segments consist largely of transients. The interface warns about this.

**Use** it as the reference design when nothing speaks for another. **Defaults:** order 4 is a common compromise between slope and ringing. 0.5 and 40 Hz are the monitoring band, chosen because most of the QRS energy lies in it, not because it suits every purpose.

## Chebyshev filters

Type I allows ripple in the **passband**:

$$
|H(j\Omega)|^2 = \frac{1}{1+\varepsilon^2T_N^2(\Omega/\Omega_c)}, \qquad \varepsilon = \sqrt{10^{R_p/10}-1}
$$

Type II allows it in the **stopband**:

$$
|H(j\Omega)|^2 = \frac{1}{1+\left[\varepsilon^2T_N^2(\Omega_s/\Omega)\right]^{-1}}, \qquad \varepsilon = \frac{1}{\sqrt{10^{R_s/10}-1}}
$$

$T_N$ is the Chebyshev polynomial of order $N$, $R_p$ the ripple and $R_s$ the attenuation in dB.

**Passband ripple** changes the ECG itself: waves whose energy lies at different frequencies are scaled by different factors, up to $R_p$. **Stopband ripple** only means that the suppression of unwanted frequencies varies between $R_s$ and complete. For an ECG the second is usually the smaller evil.

**Defaults:** a ripple of 0.1 dB is a loss of 1.1 % per pass and 2.3 % in zero-phase mode, small against the variation of an ECG. An attenuation of 40 dB reduces interference to 1 %. The type II edges of 0.35 and 60 Hz with order 6 place the −3 dB points near 0.5 and 42 Hz, so that the default is comparable with the other families.

## Elliptic filters

$$
|H(j\Omega)|^2 = \frac{1}{1+\varepsilon^2R_N^2(\xi,\Omega/\Omega_c)}
$$

$R_N$ is the elliptic rational function with selectivity $\xi$. Ripple in both bands buys the steepest transition possible for a given order, ripple and attenuation.

**Use** them when noise lies directly beside the band to be kept. **Limits:** the group delay peaks sharply at the band edge, the filter rings for long, and both kinds of ripple apply.

## What the cutoff means in each family

| Design | Ripple | The cutoff is |
|---|---|---|
| Butterworth | none | the −3 dB point |
| Chebyshev I | passband | the end of the passband, at $-R_p$ |
| Chebyshev II | stopband | the start of the stopband, at $-R_s$ |
| Elliptic | both | the end of the passband, at $-R_p$ |
| Bessel | none | the −3 dB point, or the point of half the phase |
| FIR | small, both | the −6 dB point |

All values are for one pass. **Equal cutoffs do not mean equal filters.** To compare families, match the measured edges, as `filter_fir_iir.json` does.

## Bessel filters

$$
H(s) = \frac{\theta_N(0)}{\theta_N(s/\Omega_0)}, \qquad \theta_N(s) = \sum_{k=0}^{N}\frac{(2N-k)!}{2^{N-k}\,k!\,(N-k)!}\,s^k
$$

The group delay is maximally flat at zero frequency. All waves inside the passband are delayed almost equally and a step passes nearly without overshoot. This matters for causal processing, where shape has to survive.

**Limits**

- The least selective family. Noise just above the cutoff is hardly reduced, and the response droops inside the band, which lowers the R peak.
- The property belongs to the analogue low-pass. The bilinear transform keeps it only for cutoffs far below the Nyquist frequency. At 40 Hz and a sampling frequency of 360 Hz, a fourth-order filter overshoots a step by 2.8 % instead of the analogue 0.84 %.
- High-pass, band-pass and band-stop versions do not inherit the flat delay.
- In zero-phase mode every family is free of phase distortion, so this advantage disappears.

**Default:** the cutoff is the −3 dB point, for comparison with Butterworth filters.

## Windowed FIR filters

$$
y[n] = \sum_{k=0}^{M} h[k]\,x[n-k], \qquad h[k] = w[k]\,h_{\text{ideal}}[k-M/2]
$$

The impulse response is symmetric, so all frequencies are delayed by exactly $M/2$ samples. There is no phase distortion even in causal mode, only delay. The filter is always stable.

| Window | Stopband attenuation | Transition width |
|---|---|---|
| Hann | about 44 dB | $3.1 f_s/M$ |
| Hamming | about 53 dB | $3.3 f_s/M$ |
| Blackman | about 74 dB | $5.5 f_s/M$ |
| Kaiser | $A$, set by $\beta$ | $(A-7.95)/(14.36\,M)\cdot f_s$ |

The window fixes the attenuation and the **length** fixes the transition. A longer filter costs computing time, delay in causal mode and longer boundary effects. At 360 Hz, order 600 gives a transition of 2 Hz. That is fine for a 40 Hz low-pass and useless for a 0.5 Hz high-pass, which needs an order in the thousands. The program warns when the transition is much wider than the lowest cutoff.

| Mode | Delay | Magnitude |
|---|---|---|
| Delay compensated (default) | removed afterwards, offline | applied once |
| Causal | $M/2$ samples | applied once |
| Zero phase | none, offline | applied twice |

The order must be even, so that the delay is a whole number of samples. **Defaults:** the Hamming window attenuates below 1 % with a narrow transition.

**Gain of band-stop designs.** The design is scaled so that the gain at 0 Hz is one. If the order is too low to resolve the lower edge, hardly any gain is left at 0 Hz before scaling, and the scaling amplifies all other frequencies. With order 300 at 360 Hz, a stop band from 0.5 to 40 Hz amplifies up to 2.3 times, and one from 0.05 to 40 Hz would amplify 22 times. Gains above 1.1 are reported, gains above 10 are refused. The remedy is a higher order.

## Notch filter

$$
H(z) = b\,\frac{1-2\cos\omega_0 z^{-1}+z^{-2}}{1-2b\cos\omega_0 z^{-1}+(2b-1)z^{-2}}, \qquad b = \frac{1}{1+\tan(\Delta\omega/2)},\quad \Delta\omega = \frac{\omega_0}{Q}
$$

Two zeros on the unit circle remove the frequency $\omega_0 = 2\pi f_0/f_s$ completely. The quality factor $Q$ is the frequency divided by the −3 dB bandwidth of one pass.

| $Q$ | Width at 60 Hz | Consequence |
|---|---|---|
| 5 | 12 Hz | Tolerates drift, takes a piece out of the QRS spectrum |
| 30 (default) | 2 Hz | Suits a mains frequency known within a few tenths of a hertz |
| 100 | 0.6 Hz | Spares the ECG, settles slowly, misses a drifting frequency |

Optional harmonics get notches of the same $Q$ and must lie below the Nyquist frequency. A frequency at or above it is refused.

Removing mains interference does not improve every recording. Without interference, a notch only takes ECG content away and adds ringing after each QRS complex. The power spectral density in *Signal Explorer* shows whether there is a line to remove.

## Wavelet denoising

**Decomposition.** The discrete wavelet transform splits the signal repeatedly with a low-pass $g$ and a high-pass $h$, keeping every second value:

$$
a_{j}[k] = \sum_n g[n-2k]\,a_{j-1}[n], \qquad d_{j}[k] = \sum_n h[n-2k]\,a_{j-1}[n], \qquad a_0 = x
$$

The **detail coefficients** $d_j$ describe the band from $f_s/2^{j+1}$ to $f_s/2^{j}$. The **approximation** $a_L$ of the last level holds what remains, from 0 to $f_s/2^{L+1}$. These bands overlap, since the filters are short.

**Thresholding.** The QRS complex gives a few large coefficients, white noise many small ones. Small ones are shrunk by $\eta_\lambda$:

$$
\eta^{\text{soft}}_\lambda(d) = \operatorname{sgn}(d)\max(|d|-\lambda,0), \qquad
\eta^{\text{hard}}_\lambda(d) = \begin{cases} d & |d|>\lambda\\ 0 & \text{otherwise}\end{cases}
$$

**Reconstruction.** The inverse transform joins approximation and shrunk details, $\hat s = W^{-1}\eta_\lambda(Wx)$. Without thresholding it returns the input within rounding.

| Choice | Options | Remarks |
|---|---|---|
| Wavelet | db, sym, coif, bior families | Short ones localise the QRS complex, long ones separate frequencies better |
| Level $L$ | 1 to the longest that the segment allows | Deeper levels would consist of boundary effects only and are refused |
| Threshold | universal, minimax, SURE, BayesShrink, manual | See below |
| Shrinkage | soft, hard, garrote | Soft lowers peaks, hard can leave spikes |
| Noise estimate | global or per level | See below |
| Remove approximation | off by default | Removes baseline wander, and ECG content in that band |

| Rule | Threshold | Character |
|---|---|---|
| Universal | $\hat\sigma\sqrt{2\ln N}$ | Removes nearly all noise, and small waves with it |
| Minimax | $\hat\sigma(0.3936+0.1829\log_2N)$ | Lower than universal |
| SURE | minimises an unbiased estimate of the error at each level | Derived for soft shrinkage |
| BayesShrink | $\hat\sigma^2/\hat\sigma_s$ at each level | Low where the signal is strong |

The noise level is estimated as $\hat\sigma = \operatorname{median}|d_1|/0.6745$ from the finest level.

**Global or per level.** The global estimate assumes white noise. Per-level estimates adapt to coloured noise, but they assume that noise dominates in *every* level. Below about 15 Hz the ECG itself dominates. The estimate then measures the ECG and the threshold removes it, even from a noise-free signal. The program warns about this combination.

**Defaults.** `sym8` is nearly symmetric, so it shifts waves little, and has eight vanishing moments, so slow waves leave few detail coefficients. Level 5 leaves everything below 5.6 Hz at 360 Hz untouched, which protects most of the T wave. **The level depends on the sampling frequency:** for the same band at 1000 Hz, use level 6 or 7. Universal threshold and soft shrinkage are the classical method of Donoho and Johnstone (1994). They are a starting point, not a recommendation.

**Limits**

- The transform is not shift-invariant. Small oscillations can appear near the QRS complex.
- Whole segments are transformed at once. This is not a real-time method.
- The method is not linear. It has no frequency response, and its error cannot be split by noise type. Test each noise type alone.
- P waves are small and are the first to disappear, in particular with the universal threshold.
- On the noise-free synthetic ECG the estimated noise is almost zero, and so is the threshold. The method then looks lossless. This is a property of the model signal and **does not carry over to real recordings**, which always contain some noise.

Implementation: PyWavelets for the transform and shrinkage. The threshold rules are implemented here and tested against direct minimisation and published formulas.

## Example designs

Each design in `experiments/configurations/` uses the same recordings, noise and seeds for all methods. Its description says which methods were left out as unsuitable.

| Design | Question |
|---|---|
| `filter_baseline_wander.json` | High-pass filters against alternatives, and the damage to ST and T |
| `filter_powerline.json` | Notch width against steady and drifting mains |
| `filter_muscle_noise.json` | Low-pass and wavelet methods at strong and weak noise |
| `filter_fir_iir.json` | Families with matched −3 dB edges |
| `filter_causal_zero_phase.json` | The same designs in both modes |
| `mitdb_noise_types.json` | One noise type at a time on measured recordings (needs MITDB) |
| `example_synthetic.json`, `example_mitdb.json` | One design on model signals and on measured recordings, see [Example experiment](example_experiment.md) |

As a check of the distortion alone, this is what some methods do to the **noise-free synthetic ECG** at 360 Hz (mean of five recordings, version 0.4.0):

| Method | R amplitude | QRS width | T amplitude | ST level |
|---|---|---|---|---|
| Butterworth high-pass 0.5 Hz, order 2, zero phase | −0.1 % | 0.0 ms | −0.5 % | −0.002 mV |
| The same, causal | −3.5 % | −0.5 ms | −22 % | −0.045 mV |
| Butterworth low-pass 40 Hz, order 4, zero phase | −1.9 % | +0.8 ms | 0.0 % | 0.000 mV |
| Butterworth low-pass 25 Hz, order 4, zero phase | −12 % | +3.8 ms | −1.7 % | −0.007 mV |
| Bessel low-pass 40 Hz, order 4, zero phase | −8.8 % | +1.7 ms | −0.6 % | 0.000 mV |
| Notch 60 Hz, Q 30, zero phase | 0.0 % | 0.0 ms | 0.0 % | 0.000 mV |

The values depend on the width of the modelled waves. All beats of the model have the same shape, so they show the direction and rough size of an effect and are **not** estimates for patients.

## No processing

The control. A method that does not beat it on a metric has made the signal worse in that respect. Include it in every experiment.

## Implementation

| Part | Source |
|---|---|
| Recursive designs | `butter`, `cheby1`, `cheby2`, `ellip`, `bessel`, `iirnotch` of `scipy.signal`, as second-order sections |
| Application | `sosfiltfilt` or `sosfilt` |
| FIR | `firwin`, `oaconvolve` |
| Wavelets | PyWavelets `wavedec`, `threshold`, `waverec` |

Digital designs use the bilinear transform with the cutoff corrected for its frequency warping. Cutoffs at or above the Nyquist frequency, unstable designs, odd FIR orders and too deep wavelet levels are refused with an explanation. A stable design can still be impossible to compute: in band-stop filters of high order with a wide stopband, one section amplifies what the next ones remove, and rounding errors remain. This is measured for every design with a noise signal. Rounding errors above $10^{-6}$ of the output give a warning, above $10^{-3}$ the design is refused. The component *Chebyshev, elliptic and Bessel filters (combined)* of earlier versions remains only so that old experiments can be repeated.

## References

- Butterworth S. On the theory of filter amplifiers. *Experimental Wireless and the Wireless Engineer* 1930; 7:536-541.
- Chang SG, Yu B, Vetterli M. Adaptive wavelet thresholding for image denoising and compression. *IEEE Trans Image Process* 2000; 9(9):1532-1546.
- Donoho DL, Johnstone IM. Ideal spatial adaptation by wavelet shrinkage. *Biometrika* 1994; 81(3):425-455.
- Donoho DL, Johnstone IM. Adapting to unknown smoothness via wavelet shrinkage. *J Am Stat Assoc* 1995; 90(432):1200-1224.
- Gustafsson F. Determining the initial states in forward-backward filtering. *IEEE Trans Signal Process* 1996; 44(4):988-992.
- Harris FJ. On the use of windows for harmonic analysis with the discrete Fourier transform. *Proc IEEE* 1978; 66(1):51-83.
- Kligfield P, et al. Recommendations for the standardization and interpretation of the electrocardiogram, part I. *Circulation* 2007; 115(10):1306-1324.
- Oppenheim AV, Schafer RW. *Discrete-Time Signal Processing.*
- Parks TW, Burrus CS. *Digital Filter Design.* Wiley, 1987.
- Thomson WE. Delay networks having maximally flat frequency characteristics. *Proc IEE, Part III* 1949; 96(44):487-490.
