# Getting started

CardioSignal is a local research environment for ECG signal processing. This page leads from an empty project to a first reproducible experiment. Installation is described in the README.

> CardioSignal is for research and education. It has not been clinically validated. It gives no diagnosis, and a processed ECG must not be used for clinical decisions.

## The idea in one paragraph

To measure how much a method damages or repairs an ECG, the undamaged ECG must be known. CardioSignal therefore starts from a clean signal, adds noise of a known type and level, applies one or more methods and compares each result with the clean signal. Everything that determines the numbers is stored, so an experiment can be repeated and checked bit by bit.

## A first experiment

1. **Add a recording.** On *Overview* or *Signal Explorer*, choose *Add recording* and *Synthetic ECG*. Generate at least two recordings with different heart rates and seeds. Synthetic signals are always labelled as such.
2. **Look at it.** *Signal Explorer* shows the waveform, amplitude spectrum, power spectral density and spectrogram. Drag to zoom, double-click to see the whole recording. The segment you choose here is used in all laboratories.
3. **Define noise.** In *Noise Laboratory*, combine noise sources and set the signal-to-noise ratio. The page shows the clean signal, every noise component, the result and the SNR that was achieved. *Save to project* keeps the noisy version together with its clean signal and noise.
4. **Compare methods.** In *Filtering Laboratory*, add up to six methods. Look at the *Error signals* tab as well as the waveforms: a residual shaped like a heartbeat means that the method damages the ECG. *Removed* and *Average beat* show the same from other sides. *Apply and save* stores the filtered signal as a new recording with its complete history.
5. **Run the experiment.** *Experiment Center* takes over the methods. Add your recordings, add noise conditions with *Add one per level*, choose the seeds and the primary metric. Read the review above the button, then run. *Save design* keeps the plan for later.
6. **Read the results.** *Results and Comparisons* shows means with confidence intervals, distributions, courses over the SNR, exact values, paired tests and the signals behind every value. Filters restrict it to some methods, noise types, levels or recordings.
7. **Repeat and export.** *Repeat* runs the same experiment again and compares it bit by bit. *Package* exports everything in one file that explains itself.

[Example experiment](example_experiment.md) shows all of this with real output. [Example workflows](example_workflows.md) describes other tasks, such as working without a clean reference or checking the experiment of someone else.

## Importing your own data

| Source | What is needed |
|---|---|
| CSV | One column per channel, optionally a first time column. The sampling frequency comes from the time column or from you. It is never guessed. |
| WFDB files | The header (`.hea`), the signal file (`.dat`) and, if available, the annotations (`.atr`). |
| WFDB folder | The path of a folder on this computer, for example a downloaded PhysioNet database. |

A CSV time column must state its unit, for example `time (s)` or `time_ms`. Units in brackets, for example `Lead II (mV)`, are stored with the channel. [Signals and file formats](signal_representation.md) lists everything that is read, checked and refused. Empty cells are missing samples. They stay missing until you explicitly allow short gaps to be interpolated.

Imported recordings are labelled *Measured*. If a file contains simulated data, make its first line `# origin: synthetic`, and it will be labelled *Synthetic*. Segments exported by CardioSignal carry this line. Read such files in pandas with `pd.read_csv(path, comment="#")`.

Remove names, dates of birth and other identifiers before importing. See [Datasets](datasets.md) for the PhysioNet databases.

## Which numbers to trust

- A result on synthetic signals describes a method's behaviour on a mathematical model. It is a check of the method, not evidence about patients.
- A result on a real recording with added noise treats the original as clean, although it contains noise of its own.
- On a real recording without a clean reference, reconstruction errors cannot be computed. The interface shows *n/a* and the reason.

[Evaluation metrics](evaluation_metrics.md) defines each number and its blind spots. [Evaluation protocol](evaluation_protocol.md) describes how to design a study whose conclusions hold. [Scientific assumptions](scientific_assumptions.md) lists what every result rests on.

## Running from the command line

A design can also be run from a file. This needs no web interface, and the results appear in it all the same:

```
.venv/bin/python experiments/scripts/run_experiment.py experiments/configurations/synthetic_mixed_noise.json
```
