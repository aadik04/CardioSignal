# Noise models

Every model returns a waveform of arbitrary scale. The mixer removes its mean over the active interval, normalises it to unit RMS and then sets the level. "Amplitude" therefore always means RMS in signal units. Current parameters and defaults are listed on the *Reference* page.

## Setting the level

**By SNR.** Components are combined with relative powers (*weights*), then the sum is scaled to the target:

$$
g = 10^{(\mathrm{SNR}_{\text{current}} - \mathrm{SNR}_{\text{target}})/20}
$$

The scope decides over which samples the SNR is defined: the whole segment, or only the interval in which noise is active. For a short burst these differ greatly.

**By amplitude.** Each component gets its own RMS value.

The signal is never changed. Input, noise and every component are kept separately, and *Save to project* stores them. See [Signals and file formats](signal_representation.md).

### Checking the level

The SNR is measured again on the finished signal. The noise is taken as the difference of the noisy and the clean signal, as any observer of the two would compute it:

$$
\mathrm{SNR}_{\text{achieved}} = 10\log_{10}\frac{\operatorname{var}(s)}{\operatorname{var}(x-s)}
$$

*Noise Laboratory* shows the target, the achieved value and their difference. Usually the difference is about $10^{-13}$ dB. If it exceeds 0.001 dB, the result is refused: the noise is then so small that it is lost in the rounding of the signal.

A constant signal has no power, so its SNR is undefined and no target can be reached. Noise can still be added by amplitude, and the SNR is then shown as undefined.

## Baseline wander

$$
b(t) = \sum_{k=1}^{K}\cos(2\pi f_k t + \varphi_k), \qquad f_k \sim U(f_{lo}, f_{hi}),\ \varphi_k \sim U(0, 2\pi)
$$

Default band 0.05 to 0.5 Hz with 20 sinusoids. This is stationary drift. Two other kinds can be chosen:

- **Sinusoid.** $b(t) = \cos(2\pi f t + \varphi)$ with a random phase. At 0.25 Hz it resembles regular breathing, 15 breaths per minute.
- **Random walk.** The running sum of independent normal samples, smoothed by a fourth-order Butterworth low-pass at the highest frequency, forward and backward. Below the cutoff its power falls with the square of the frequency. It wanders without a period, and slow excursions dominate.

Real drift also has abrupt steps and is coupled to breathing. None of the three models that.

## Power-line interference

$$
p(t) = \Bigl(1 + m\sin(2\pi t/T + \psi)\Bigr)\sum_{h=1}^{H}\rho^{h-1}\sin\bigl(h\,\theta(t)+\varphi_h\bigr)
$$

$$
\theta(t) = 2\pi\int_0^t \bigl(f_0 + \Delta f\sin(2\pi\tau/T)\bigr)\,d\tau
$$

The defaults give a pure sinusoid at 60 Hz. Set 50 Hz where that is the local mains frequency. The frequency deviation $\Delta f$ is useful for studying whether adaptive filters track a drifting mains frequency better than a fixed notch.

## Electromyographic interference

White Gaussian noise, band-limited with a fourth-order Butterworth filter, optionally with a slow envelope for contractions. The default band runs from 20 Hz to 450 Hz or 95 % of the Nyquist frequency, whichever is lower. Real EMG spectra are not flat, and they change with fatigue.

Muscle noise overlaps the QRS complex in frequency. No linear filter can separate the two completely, which makes this the most informative noise type for studying distortion.

## Electrode-motion-like artifact

Randomly timed events (Poisson process) with random sign, log-normal size and log-normal duration:

$$
a(t) = \sum_j s_j\,e^{\sigma z_j}\left(e^{-(t-t_j)/(d_j\tau_d)} - e^{-(t-t_j)/(d_j\tau_r)}\right)\mathbb 1_{t\ge t_j}, \qquad d_j = e^{\sigma_d z'_j}
$$

$z_j$ and $z'_j$ are independent standard normal numbers. The factor $d_j$ stretches a whole event, so no two events are alike. With the default $\sigma_d = 0.3$, two thirds of the events last between 0.74 and 1.35 times the nominal duration. At least one event always occurs.

This imitates the overlap of motion artifacts with the QRS band. It is not a physical model of an electrode. For realistic artifacts use recorded noise.

## White Gaussian noise

Independent normal samples $w[n] \sim \mathcal N(0, \sigma^2)$. When the level is set by amplitude, the value is the standard deviation $\sigma$; the variance is its square. As for every model, the level of each realisation is normalised, so the sample standard deviation equals $\sigma$ exactly instead of on average.

For a fixed variance the spectral density depends on the sampling frequency: the noise power below 40 Hz halves when the sampling frequency doubles. Equal SNRs at different sampling frequencies are therefore not equally difficult.

## Recorded noise

Adds a segment of an imported noise recording, for example `bw`, `em` or `ma` of the Noise Stress Test Database. The start position is drawn from the seed unless you fix it. The recording is resampled if necessary and never looped. Segments drawn with different seeds can overlap and are then not independent.

## Randomness

Each component has its own random stream, derived from the seed and its position in the list (`numpy.random.SeedSequence` with a spawn key). Three consequences matter for experiments:

- The same seed gives the same noise to every method, so comparisons are paired.
- The same seed gives the same noise shape at every SNR. A sweep over SNR changes the level only.
- Adding a component at the end leaves the realisation of the earlier ones unchanged.
