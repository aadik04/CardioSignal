r"""Mathematical noise models.

Every generator returns a waveform of arbitrary scale. The mixer removes its mean over the
active window and normalises it to unit RMS, so "amplitude" has the same meaning for every
model: RMS in signal units.
"""

from __future__ import annotations

import math
from abc import ABC, abstractmethod
from collections.abc import Callable, Mapping
from typing import Any, ClassVar

import numpy as np
from scipy import signal as sps

from ..core import (
    AlgorithmDoc,
    FloatArray,
    InvalidParameterError,
    ParameterSpec,
    Recording,
    UnknownComponentError,
    resolve_parameters,
)
from ..preprocessing import handle_missing, resample

RecordingResolver = Callable[[str], Recording]


class NoiseModel(ABC):
    """Base class for noise generators."""

    id: ClassVar[str]
    name: ClassVar[str]
    version: ClassVar[str] = "1.0.0"
    parameters: ClassVar[tuple[ParameterSpec, ...]] = ()
    doc: ClassVar[AlgorithmDoc]

    def resolve(self, params: Mapping[str, Any] | None) -> dict[str, Any]:
        return resolve_parameters(self.parameters, params)

    @abstractmethod
    def generate(
        self,
        n: int,
        fs: float,
        params: dict[str, Any],
        rng: np.random.Generator,
        resolver: RecordingResolver | None = None,
    ) -> tuple[FloatArray, dict[str, Any]]:
        """Return ``n`` samples and the effective settings that were used."""

    def describe(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "version": self.version,
            "parameters": [spec.to_dict() for spec in self.parameters],
            "documentation": self.doc.to_dict(),
        }


NOISE_MODELS: dict[str, NoiseModel] = {}


def register_noise_model(model: type[NoiseModel]) -> type[NoiseModel]:
    """Class decorator adding a noise model to the registry."""
    instance = model()
    if instance.id in NOISE_MODELS:
        raise ValueError(f"Noise model id '{instance.id}' is already registered.")
    NOISE_MODELS[instance.id] = instance
    return model


def get_noise_model(model_id: str) -> NoiseModel:
    try:
        return NOISE_MODELS[model_id]
    except KeyError:
        known = ", ".join(sorted(NOISE_MODELS))
        raise UnknownComponentError(
            f"Unknown noise model '{model_id}'. Registered: {known}."
        ) from None


def _below_nyquist(value: float, fs: float, label: str) -> None:
    if value >= fs / 2:
        raise InvalidParameterError(
            f"{label} of {value:g} Hz is not below the Nyquist frequency ({fs / 2:g} Hz) and "
            "would alias."
        )


@register_noise_model
class BaselineWander(NoiseModel):
    id = "baseline_wander"
    name = "Baseline wander"
    version = "1.1.0"
    parameters = (
        ParameterSpec("shape", "Kind of drift", "choice", "band",
                      "band: sum of random sinusoids. sinusoid: one frequency, as from regular "
                      "breathing. random_walk: irregular drift without a period.",
                      choices=("band", "sinusoid", "random_walk")),
        ParameterSpec("low_hz", "Lowest frequency", "float", 0.05,
                      "Lower edge of the drift band.", "Hz", minimum=0.0, exclusive_minimum=True,
                      maximum=2.0, visible_when={"shape": ("band",)}),
        ParameterSpec("high_hz", "Highest frequency", "float", 0.5,
                      "Upper edge of the drift band, or cutoff of the random walk.", "Hz",
                      minimum=0.0, exclusive_minimum=True, maximum=2.0,
                      visible_when={"shape": ("band", "random_walk")}),
        ParameterSpec("n_sinusoids", "Number of sinusoids", "int", 20,
                      "Number of random sinusoids that are summed.", "", minimum=1, maximum=500,
                      visible_when={"shape": ("band",)}),
        ParameterSpec("frequency_hz", "Drift frequency", "float", 0.25,
                      "Frequency of the single sinusoid. 0.25 Hz equals 15 breaths per minute.",
                      "Hz", minimum=0.0, exclusive_minimum=True, maximum=2.0,
                      visible_when={"shape": ("sinusoid",)}),
    )
    doc = AlgorithmDoc(
        principle="Slow drift from respiration and electrode impedance. By default it is a sum of "
                  "sinusoids with random frequencies and phases inside a low-frequency band. "
                  "Alternatives are one sinusoid with a random phase, and a random walk (the "
                  "running sum of normal samples) smoothed by a low-pass filter.",
        formula=r"b(t) = \sum_{k=1}^{K} \cos(2\pi f_k t + \varphi_k),\quad "
                r"f_k \sim U(f_{lo}, f_{hi}),\ \varphi_k \sim U(0, 2\pi)",
        inputs="Kind of drift and its frequency limits in Hz.",
        assumptions=("Drift is additive.",
                     "band: power is spread evenly over the band and the process is stationary.",
                     "random_walk: power falls with the square of frequency up to the cutoff."),
        limitations=("Real drift contains abrupt steps and is coupled to respiration.",
                     "A segment shorter than 1/f_lo sees only part of a cycle, which looks like "
                     "a trend."),
        implementation="Direct evaluation with NumPy. The random walk uses a 4th-order "
                       "Butterworth low-pass, forward and backward (scipy.signal.sosfiltfilt).",
    )

    def generate(self, n, fs, params, rng, resolver=None):
        low, high = params["low_hz"], params["high_hz"]
        t = np.arange(n) / fs
        if params["shape"] == "sinusoid":
            _below_nyquist(params["frequency_hz"], fs, "The drift frequency")
            phase = rng.uniform(0.0, 2.0 * math.pi)
            return np.cos(2.0 * math.pi * params["frequency_hz"] * t + phase), {}
        _below_nyquist(high, fs, "A drift frequency")
        if params["shape"] == "random_walk":
            # A margin on both sides absorbs the filter transients. Ten minutes are enough for
            # any cutoff whose period could be seen in a recording.
            margin = math.ceil(min(5.0 / high, 600.0) * fs)
            walk = np.cumsum(rng.standard_normal(n + 2 * margin))
            sos = sps.butter(4, high, btype="lowpass", fs=fs, output="sos")
            try:
                smooth = sps.sosfiltfilt(sos, walk)
            except ValueError as error:
                raise InvalidParameterError(
                    f"A cutoff of {high:g} Hz is too close to 0 Hz for a random walk at "
                    f"{fs:g} Hz. Raise the highest frequency."
                ) from error
            return smooth[margin : margin + n], {}
        if low > high:
            raise InvalidParameterError("The lowest frequency exceeds the highest frequency.")
        frequencies = rng.uniform(low, high, params["n_sinusoids"])
        phases = rng.uniform(0.0, 2.0 * math.pi, params["n_sinusoids"])
        out = np.zeros(n)
        for f, phi in zip(frequencies, phases, strict=True):
            out += np.cos(2.0 * math.pi * f * t + phi)
        return out, {}


@register_noise_model
class PowerlineInterference(NoiseModel):
    id = "powerline"
    name = "Power-line interference"
    parameters = (
        ParameterSpec("frequency_hz", "Mains frequency", "float", 60.0,
                      "60 Hz in North America (including the MIT-BIH recordings), 50 Hz in most "
                      "other regions.", "Hz", minimum=1.0, maximum=1000.0),
        ParameterSpec("n_harmonics", "Harmonics", "int", 1,
                      "Number of components including the fundamental.", "", minimum=1,
                      maximum=20),
        ParameterSpec("harmonic_decay", "Harmonic amplitude ratio", "float", 0.3,
                      "Amplitude of each harmonic relative to the previous one.", "",
                      minimum=0.0, maximum=1.0),
        ParameterSpec("frequency_deviation_hz", "Frequency deviation", "float", 0.0,
                      "Peak deviation of a slow sinusoidal frequency drift.", "Hz", minimum=0.0,
                      maximum=2.0),
        ParameterSpec("deviation_period_s", "Deviation period", "float", 20.0,
                      "Period of the frequency drift.", "s", minimum=1.0, maximum=3600.0),
        ParameterSpec("amplitude_modulation", "Amplitude modulation depth", "float", 0.0,
                      "Depth of a slow sinusoidal amplitude modulation with the same period.",
                      "", minimum=0.0, maximum=1.0),
    )
    doc = AlgorithmDoc(
        principle="Capacitive and inductive coupling to the mains adds a sinusoid at the mains "
                  "frequency and its harmonics.",
        formula=r"p(t) = \bigl(1 + m\sin(2\pi t/T + \psi)\bigr)\sum_{h=1}^{H} \rho^{h-1}"
                r"\sin\bigl(h\,\theta(t) + \varphi_h\bigr),\quad "
                r"\theta(t) = 2\pi\!\int_0^t\! \bigl(f_0 + \Delta f \sin(2\pi\tau/T)\bigr)d\tau",
        inputs="Mains frequency, harmonic count and decay, optional slow modulation.",
        assumptions=("Interference is additive.", "Phases are independent and uniform."),
        limitations=("Real mains amplitude can jump when cables or people move.",),
        implementation="The phase integral is evaluated in closed form with NumPy.",
    )

    def generate(self, n, fs, params, rng, resolver=None):
        f0, deviation = params["frequency_hz"], params["frequency_deviation_hz"]
        harmonics, period = params["n_harmonics"], params["deviation_period_s"]
        _below_nyquist(harmonics * (f0 + deviation), fs, f"Harmonic {harmonics}")
        t = np.arange(n) / fs
        theta = 2.0 * math.pi * f0 * t
        theta += deviation * period * (1.0 - np.cos(2.0 * math.pi * t / period))
        phases = rng.uniform(0.0, 2.0 * math.pi, harmonics)
        out = np.zeros(n)
        for h in range(1, harmonics + 1):
            out += params["harmonic_decay"] ** (h - 1) * np.sin(h * theta + phases[h - 1])
        psi = rng.uniform(0.0, 2.0 * math.pi)
        out *= 1.0 + params["amplitude_modulation"] * np.sin(2.0 * math.pi * t / period + psi)
        return out, {}


#: Samples by which sosfiltfilt extends the noise of :class:`MuscleNoise` at both ends.
_EMG_PADDING = 27


@register_noise_model
class MuscleNoise(NoiseModel):
    id = "emg"
    name = "Electromyographic interference"
    parameters = (
        ParameterSpec("low_hz", "Lower band edge", "float", 20.0, "Lower band edge.", "Hz",
                      minimum=1.0, maximum=500.0),
        ParameterSpec("high_hz", "Upper band edge", "float", None,
                      "Upper band edge. Leave empty for 450 Hz or 95 % of the Nyquist "
                      "frequency, whichever is lower.", "Hz", minimum=2.0, maximum=2000.0,
                      nullable=True),
        ParameterSpec("burst_depth", "Burst depth", "float", 0.0,
                      "0 gives stationary activity. 1 gives bursts separated by silence.", "",
                      minimum=0.0, maximum=1.0),
        ParameterSpec("burst_rate_hz", "Burst rate", "float", 0.5,
                      "Mean rate of the contraction envelope.", "Hz", minimum=0.05,
                      maximum=5.0),
    )
    doc = AlgorithmDoc(
        principle="Surface EMG is the superposition of many motor-unit potentials and is "
                  "approximated by band-limited Gaussian noise with an optional slow envelope.",
        formula=r"m(t) = \bigl(1 - d + d\,g(t)\bigr)\,(h_{BP} * w)(t),\quad w \sim "
                r"\mathcal{N}(0, 1),\quad g(t) = \tfrac12\bigl(1 + \sin(2\pi f_b t + \psi)\bigr)",
        inputs="Band edges in Hz, burst depth and burst rate.",
        assumptions=("The interference pattern is Gaussian.",
                     "Its spectrum is flat inside the band."),
        limitations=("Real EMG spectra peak near 50-150 Hz and shift with fatigue.",
                     "Content above the Nyquist frequency is absent, as after an ideal "
                     "anti-aliasing filter."),
        implementation="4th-order Butterworth band-pass applied forward and backward "
                       "(scipy.signal.sosfiltfilt) to numpy Generator noise.",
    )

    def generate(self, n, fs, params, rng, resolver=None):
        low = params["low_hz"]
        high = params["high_hz"]
        if high is None:
            high = min(450.0, 0.95 * fs / 2)
        _below_nyquist(high, fs, "The upper band edge")
        if low >= high:
            raise InvalidParameterError(
                f"The lower band edge ({low:g} Hz) must be below the upper edge ({high:g} Hz)."
            )
        # Generate a margin on both sides and discard it, so filter transients are not used.
        margin = math.ceil(5.0 * fs / low)
        if n + 2 * margin <= _EMG_PADDING:  # too short for the filter below
            margin = _EMG_PADDING
        white = rng.standard_normal(n + 2 * margin)
        sos = sps.butter(4, [low, high], btype="bandpass", fs=fs, output="sos")
        out = sps.sosfiltfilt(sos, white)[margin : margin + n]
        psi = rng.uniform(0.0, 2.0 * math.pi)
        t = np.arange(n) / fs
        envelope = 0.5 * (1.0 + np.sin(2.0 * math.pi * params["burst_rate_hz"] * t + psi))
        depth = params["burst_depth"]
        return out * (1.0 - depth + depth * envelope), {"high_hz": high}


@register_noise_model
class ElectrodeMotion(NoiseModel):
    id = "electrode_motion"
    name = "Electrode-motion-like artifact"
    version = "1.1.0"
    parameters = (
        ParameterSpec("events_per_minute", "Events per minute", "float", 12.0,
                      "Mean rate of the Poisson process that places the artifacts.", "1/min",
                      minimum=0.1, maximum=600.0),
        ParameterSpec("rise_ms", "Rise time constant", "float", 40.0,
                      "Time constant of the onset.", "ms", minimum=1.0, maximum=2000.0),
        ParameterSpec("decay_ms", "Decay time constant", "float", 300.0,
                      "Time constant of the recovery. Must exceed the rise time constant.",
                      "ms", minimum=2.0, maximum=20000.0),
        ParameterSpec("amplitude_spread", "Amplitude spread", "float", 0.5,
                      "Standard deviation of the log-amplitude of the events.", "", minimum=0.0,
                      maximum=2.0),
        ParameterSpec("duration_spread", "Duration spread", "float", 0.3,
                      "Standard deviation of the log-duration of the events. It scales both time "
                      "constants of an event. 0 makes all events equally long.", "", minimum=0.0,
                      maximum=1.5),
    )
    doc = AlgorithmDoc(
        principle="Movement changes the skin-electrode half-cell potential abruptly, followed by "
                  "a slow recovery. Events occur at random times with random sign, size and "
                  "duration.",
        formula=r"a(t) = \sum_j s_j e^{\sigma z_j}\bigl(e^{-(t-t_j)/(d_j\tau_d)} - "
                r"e^{-(t-t_j)/(d_j\tau_r)}\bigr)\,\mathbb{1}_{t \ge t_j},\quad "
                r"s_j = \pm 1,\ d_j = e^{\sigma_d z'_j},\ z_j, z'_j \sim \mathcal{N}(0,1)",
        inputs="Event rate, rise and decay time constants, spread of amplitude and duration.",
        assumptions=("Events are independent (Poisson process).",
                     "Every event is a double exponential; events differ in time, sign, size and "
                     "duration."),
        limitations=("This imitates the overlap of motion artifact with the QRS band. It is not "
                     "a physical electrode model. Use the recorded NSTDB 'em' noise for "
                     "realistic artifact.",
                     "At least one event is always generated, so the realised rate is biased "
                     "upwards when the expected count is small."),
        implementation="Direct evaluation with NumPy.",
    )

    def generate(self, n, fs, params, rng, resolver=None):
        rise, decay = params["rise_ms"] * 1e-3, params["decay_ms"] * 1e-3
        if rise >= decay:
            raise InvalidParameterError("The decay time constant must exceed the rise constant.")
        duration = n / fs
        count = max(1, int(rng.poisson(params["events_per_minute"] * duration / 60.0)))
        onsets = np.sort(rng.uniform(0.0, duration, count))
        signs = rng.choice(np.array([-1.0, 1.0]), count)
        sizes = np.exp(params["amplitude_spread"] * rng.standard_normal(count))
        stretch = np.exp(params["duration_spread"] * rng.standard_normal(count))
        t = np.arange(n) / fs
        out = np.zeros(n)
        for onset, sign, size, factor in zip(onsets, signs, sizes, stretch, strict=True):
            start = min(n, math.ceil(onset * fs))
            tau = (t[start:] - onset) / factor
            out[start:] += sign * size * (np.exp(-tau / decay) - np.exp(-tau / rise))
        return out, {"n_events": count,
                     "decay_ms_range": [round(1e3 * decay * float(value), 1)
                                        for value in (stretch.min(), stretch.max())]}


@register_noise_model
class GaussianNoise(NoiseModel):
    id = "gaussian"
    name = "Additive white Gaussian noise"
    doc = AlgorithmDoc(
        principle="Thermal and quantisation-like measurement noise is modelled as independent "
                  "normal samples.",
        formula=r"w[n] \sim \mathcal{N}(0, \sigma^2)\ \text{i.i.d.}",
        inputs="None besides the level. In amplitude mode the RMS value is the standard "
               "deviation; its square is the variance.",
        assumptions=("Samples are independent.", "The spectrum is flat up to Nyquist."),
        limitations=("For a fixed variance the power spectral density depends on the sampling "
                     "frequency, so equal SNRs at different rates are not equally difficult.",),
        implementation="numpy.random.Generator.standard_normal (PCG64).",
    )

    def generate(self, n, fs, params, rng, resolver=None):
        return rng.standard_normal(n), {}


@register_noise_model
class RecordedNoise(NoiseModel):
    id = "recorded"
    name = "Recorded noise"
    parameters = (
        ParameterSpec("channel", "Noise channel", "int", 0, "Channel of the noise recording.",
                      "", minimum=0, maximum=63),
        ParameterSpec("offset_s", "Start offset", "float", None,
                      "Position in the noise recording. Leave empty to draw it from the random "
                      "seed.", "s", minimum=0.0, nullable=True),
    )
    doc = AlgorithmDoc(
        principle="A segment of a measured noise recording, such as NSTDB bw, em or ma, is added "
                  "to the signal.",
        formula=r"r[n] = v[n + n_0]",
        inputs="An imported recording that contains noise only.",
        assumptions=("The recording contains no ECG.",
                     "Noise is additive and independent of the ECG."),
        limitations=("The variety is limited to what was recorded. Segments drawn with "
                     "different seeds can overlap and are then not independent.",),
        implementation="Sample copy. If the sampling frequencies differ, polyphase resampling "
                       "with anti-aliasing (scipy.signal.resample_poly).",
        references=("Moody GB, Muldrow WE, Mark RG. A noise stress test for arrhythmia "
                    "detectors. Computers in Cardiology 1984; 11:381-384.",),
    )

    def resolve(self, params):
        # The recording id is an identifier, not a numeric parameter, so it is handled apart.
        supplied = dict(params or {})
        recording_id = supplied.pop("recording_id", None)
        if not isinstance(recording_id, str) or not recording_id:
            raise InvalidParameterError("Recorded noise needs the id of a noise recording.")
        return {"recording_id": recording_id, **resolve_parameters(self.parameters, supplied)}

    def generate(self, n, fs, params, rng, resolver=None):
        if resolver is None:
            raise InvalidParameterError("Recorded noise is not available in this context.")
        recording = resolver(params["recording_id"])
        available = recording.duration_s - n / fs
        if available < 0:
            raise InvalidParameterError(
                f"The noise recording lasts {recording.duration_s:g} s, shorter than the "
                f"{n / fs:g} s that are needed. Noise is never looped."
            )
        offset = params["offset_s"]
        if offset is None:
            offset = float(rng.uniform(0.0, available)) if available > 0 else 0.0
        if offset > available:
            raise InvalidParameterError(
                f"The offset {offset:g} s leaves too little noise; the maximum is {available:g} s."
            )
        start = round(offset * recording.fs)
        needed = n if recording.fs == fs else math.ceil(n / fs * recording.fs) + 1
        start = min(start, recording.n_samples - min(needed, recording.n_samples))
        raw = recording.channel(params["channel"])[start : start + needed]
        raw, _filled = handle_missing(raw, recording.fs)
        out = resample(raw, recording.fs, fs)[:n]
        if out.size < n:
            out = np.pad(out, (0, n - out.size), mode="edge")
        return out, {
            "offset_s": start / recording.fs,
            "source_name": recording.name,
            "source_digest": recording.digest(),
            "source_fs": recording.fs,
            "resampled": recording.fs != fs,
        }
