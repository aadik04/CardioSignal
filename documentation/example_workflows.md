# Example workflows

Four complete ways through the platform. The [example experiment](example_experiment.md) shows a finished one with its numbers.

## 1. Controlled noise on a real recording

*Question: what does a method remove, and what does it damage?*

1. *Signal Explorer*, *Add recording*, *WFDB folder*: enter the folder of MITDB and choose a record. Check channel, unit, sampling frequency and the number of annotated beats.
2. Choose a segment of one to two minutes that contains the beats you are interested in.
3. *Noise Laboratory*: add one type of noise and set the target SNR. Compare the achieved SNR with it, and look at the spectrum of the noise.
4. *Filtering Laboratory*: add *No processing*, one or two fixed filters and a wavelet method. Look at *Error signals* and *Average beat* before you look at the metrics.
5. *Adaptive Processing*: add an adaptive filter only if a reference input exists. For mains noise, a generated sinusoid is enough. Read what the examination of the reference says.
6. *Signal Quality*: check which indicators react to this noise.
7. *Experiment Center*: take over the methods. Add several independent recordings, each noise type alone and the mixture, three or more seeds, and one primary metric. Read the review, save the design, run.
8. *Results and Comparisons*: compare with *No processing*. Look at failed runs first, then at means with confidence intervals, then at the signals of the best and the worst run.
9. *Repeat*, check that all runs are identical, and export the *Package*.

What it can show: how methods behave on real waveforms with noise you know. The original recording contains noise of its own, and removing that counts as error.

## 2. A recording without a clean reference

*Question: is this recording usable, and what does a filter change?*

1. Import the file as CSV or WFDB. State the sampling frequency if the file has no time column.
2. Read the remarks on missing samples, flat channels or an unusual sampling frequency.
3. *Signal Quality*: look at the indicators over time and define rules that mark doubtful windows.
4. *Filtering Laboratory* with *Add controlled noise* switched off: *Removed* shows what the filter takes out. Heartbeats in it mean damage.
5. If the file has beat annotations, sensitivity and positive predictive value are available.

What it cannot show: SNR, RMSE, PRD or correlation. They need the clean signal, so the platform gives a reason instead of a number. Do not use the output of a filter as the reference.

## 3. Checking an experiment of someone else

1. Ask for the package (*Package*) and for the recordings, or for the names of the public records.
2. Install the versions listed under *environment* in `results.json`.
3. Import the recordings. Then load `design.json` in the *Experiment Center*. Recordings are recognised by their content, and missing ones are named.
4. Run it. Compare `output_digest` in both files `runs.csv`: equal digests mean bit-identical output.
5. With another processor or other library versions, expect relative differences around $10^{-12}$. Larger ones need an explanation.

`columns.csv` in the package explains every column.

## 4. From a Python script

The engine needs neither the backend nor the interface. Run this from the project folder:

```python
import research_engine.components  # registers all algorithms and noise models
from research_engine.data import generate_ecg
from research_engine.experiments import ExperimentConfig, run_experiment

recording = generate_ecg({"duration_s": 60.0, "seed": 1})
design = ExperimentConfig.model_validate({
    "name": "Script",
    "recordings": [{"recording_id": "synthetic"}],
    "noise_conditions": [
        {"label": "Muscle 6 dB", "target_snr_db": 6, "components": [{"type": "emg"}]}],
    "seeds": [1, 2, 3],
    "methods": [
        {"label": "No processing", "steps": [{"algorithm": "identity"}]},
        {"label": "Low-pass 40 Hz", "steps": [
            {"algorithm": "butterworth", "parameters": {"band": "lowpass", "high_hz": 40}}]}],
})
for run in run_experiment(design, lambda recording_id: recording):
    print(run.spec.method.label, run.spec.seed, run.output_metrics["snr_improvement_db"])
```

A script stores nothing. To keep the results with their configuration, use the command line described in [Getting started](getting_started.md#running-from-the-command-line).
