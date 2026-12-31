# Example experiment

One complete experiment from question to export, with its actual output. Use it to learn the workflow and to check your installation.

> **This is a demonstration of the platform, not a research finding.** The methods were not tuned, the recordings were chosen by hand, and only one short segment of each was used. The numbers must not be cited as evidence for or against a method.

## Question

Which type of noise does each fixed method reduce, at which input SNR, and what does it do to a signal without added noise?

The same design runs on two kinds of data, which are never averaged together:

| | Model signals | Real recordings |
|---|---|---|
| File in `experiments/configurations/` | `example_synthetic.json` | `example_mitdb.json` |
| Recordings | 6 synthetic ECGs, 58 to 92 beats per minute | MITDB 100, 103, 105, 111, 113, 115, 117, 119, 122, 123, first channel |
| Segment | 0 to 30 s | 300 to 330 s |
| Reference | Known exactly | The recording before noise was added. It is **not** free of noise. |
| Runs | 684, none failed | 1140, none failed |

## Design

| Setting | Value |
|---|---|
| Noise | Baseline wander, 60 Hz mains or muscle noise, one type at a time, default settings |
| Target SNR | 12, 6 and 0 dB, definition *signal power* |
| Without added noise | Included |
| Seeds | 1 and 2 |
| Methods | No processing and the five in the tables. The band-pass filters are of order 4, and all five work offline. |
| Primary metric | SNR improvement |
| Edge exclusion | 5 s at each end |

## Running it

In the interface: *Experiment Center*, *Open file*, choose the design, then *Run experiment*. Synthetic recordings are generated if they are missing. The MIT-BIH recordings must be in the project already. The command line adds both kinds by itself:

```
.venv/bin/python experiments/scripts/run_experiment.py experiments/configurations/example_synthetic.json
```
```
.venv/bin/python experiments/scripts/run_experiment.py experiments/configurations/example_mitdb.json --data ~/data
```

The second needs the MIT-BIH Arrhythmia Database in `~/data/mitdb`. See [Datasets](datasets.md).

## Output on the model signals

Mean SNR improvement in dB with 95 % confidence interval, n = 6 signals. Positive means less error than the unprocessed signal.

| Condition | Butterworth 0.5 to 40 Hz | Butterworth 0.5 to 100 Hz | Chebyshev I 0.5 to 40 Hz | Notch 60 Hz | Wavelet sym8, SURE, soft |
|---|---|---|---|---|---|
| Baseline wander, 12 dB | 16.9 [16.3, 17.6] | 18.1 [17.3, 18.9] | 10.0 [9.8, 10.2] | 0.0 [0.0, 0.0] | 20.8 [18.6, 23.0] |
| Baseline wander, 6 dB | 18.2 [17.8, 18.6] | 18.5 [18.1, 18.9] | 10.1 [10.1, 10.2] | 0.0 [0.0, 0.0] | 24.5 [23.2, 25.9] |
| Baseline wander, 0 dB | 18.6 [18.4, 18.8] | 18.6 [18.4, 18.8] | 10.2 [10.1, 10.2] | 0.0 [0.0, 0.0] | 26.5 [26.0, 27.1] |
| Mains, 12 dB | 21.3 [20.6, 22.1] | 0.0 [0.0, 0.0] | 21.3 [20.7, 22.0] | 56.7 [56.5, 56.9] | 0.1 [0.0, 0.1] |
| Mains, 6 dB | 26.5 [25.8, 27.1] | 0.0 [0.0, 0.0] | 25.3 [24.9, 25.7] | 62.7 [62.5, 62.9] | 0.1 [0.1, 0.1] |
| Mains, 0 dB | 30.2 [29.8, 30.5] | 0.0 [0.0, 0.0] | 27.3 [27.1, 27.4] | 68.7 [68.5, 68.9] | 0.1 [0.1, 0.1] |
| Muscle noise, 12 dB | 10.1 [10.0, 10.1] | 3.3 [3.3, 3.3] | 8.1 [8.0, 8.1] | 0.1 [0.1, 0.1] | 10.1 [9.8, 10.3] |
| Muscle noise, 6 dB | 10.3 [10.3, 10.3] | 3.3 [3.3, 3.3] | 8.2 [8.2, 8.2] | 0.1 [0.1, 0.1] | 11.0 [10.5, 11.4] |
| Muscle noise, 0 dB | 10.4 [10.4, 10.4] | 3.3 [3.3, 3.3] | 8.2 [8.2, 8.2] | 0.1 [0.1, 0.1] | 11.7 [11.0, 12.3] |

The intervals are narrow because the signals differ only in heart rate and seed. They say nothing about how much people differ.

Change of the average beat **without added noise**, in %. This is pure distortion:

| Wave | Butterworth 0.5 to 40 Hz | Butterworth 0.5 to 100 Hz | Chebyshev I 0.5 to 40 Hz | Notch 60 Hz | Wavelet sym8, SURE, soft |
|---|---|---|---|---|---|
| R amplitude | −1.9 | 0.0 | −1.8 | 0.0 | 0.0 |
| T amplitude | −0.1 | −0.1 | −2.4 | 0.0 | −0.1 |

## Output on the MIT-BIH recordings

Mean SNR improvement in dB with 95 % confidence interval, n = 10 recordings.

| Condition | Butterworth 0.5 to 40 Hz | Butterworth 0.5 to 100 Hz | Chebyshev I 0.5 to 40 Hz | Notch 60 Hz | Wavelet sym8, SURE, soft |
|---|---|---|---|---|---|
| Baseline wander, 12 dB | −1.8 [−5.3, 1.8] | −1.5 [−5.2, 2.2] | −1.9 [−5.3, 1.5] | 0.0 [−0.1, 0.0] | −2.0 [−5.7, 1.7] |
| Baseline wander, 6 dB | 4.0 [0.6, 7.4] | 4.2 [0.7, 7.7] | 3.0 [0.2, 5.8] | 0.0 [0.0, 0.0] | 4.0 [0.3, 7.6] |
| Baseline wander, 0 dB | 9.3 [6.3, 12.3] | 9.4 [6.3, 12.5] | 6.6 [4.7, 8.4] | 0.0 [0.0, 0.0] | 9.9 [6.3, 13.4] |
| Mains, 12 dB | −1.7 [−5.4, 2.0] | −4.4 [−6.7, −2.2] | −1.4 [−5.2, 2.4] | 25.9 [20.5, 31.4] | −4.7 [−6.9, −2.5] |
| Mains, 6 dB | 4.3 [0.6, 8.0] | −1.8 [−3.0, −0.6] | 4.6 [0.8, 8.4] | 31.9 [26.5, 37.4] | −1.9 [−3.1, −0.7] |
| Mains, 0 dB | 10.3 [6.6, 13.9] | −0.6 [−1.0, −0.1] | 10.5 [6.8, 14.3] | 37.9 [32.5, 43.4] | −0.6 [−1.0, −0.1] |
| Muscle noise, 12 dB | −2.1 [−5.5, 1.2] | −3.2 [−6.0, −0.5] | −2.1 [−5.4, 1.2] | 0.1 [0.1, 0.1] | −2.5 [−5.9, 0.8] |
| Muscle noise, 6 dB | 2.9 [0.1, 5.7] | 0.2 [−1.5, 2.0] | 2.5 [−0.1, 5.1] | 0.1 [0.1, 0.1] | 2.8 [−0.1, 5.7] |
| Muscle noise, 0 dB | 6.7 [4.8, 8.6] | 2.2 [1.4, 3.0] | 5.6 [4.1, 7.2] | 0.1 [0.1, 0.1] | 7.3 [5.0, 9.5] |

Change of the R amplitude in %, with 95 % confidence interval:

| Condition | No processing | Butterworth 0.5 to 40 Hz | Butterworth 0.5 to 100 Hz | Chebyshev I 0.5 to 40 Hz | Notch 60 Hz | Wavelet sym8, SURE, soft |
|---|---|---|---|---|---|---|
| Muscle noise, 12 dB | 0.4 [−1.5, 2.3] | −2.2 [−3.4, −0.9] | −0.5 [−1.5, 0.6] | −1.6 [−2.5, −0.6] | 0.3 [−1.3, 1.8] | −4.8 [−5.8, −3.9] |
| Muscle noise, 6 dB | 1.0 [−1.9, 3.9] | −2.2 [−3.2, −1.2] | 0.2 [−1.0, 1.3] | −1.7 [−2.5, −0.9] | 0.9 [−1.4, 3.2] | −9.9 [−11.9, −7.8] |
| Muscle noise, 0 dB | 3.2 [−1.7, 8.1] | −2.1 [−3.5, −0.7] | 1.5 [−0.7, 3.6] | −2.2 [−3.0, −1.3] | 3.7 [−0.7, 8.2] | −22.4 [−26.7, −18.1] |

Without added noise there is no reference, so none of these metrics exists for that condition. Only beat detection is reported.

## Reading the output

**Measured in this experiment**

- The notch removes mains and leaves the other two types almost unchanged. The mains frequency was exactly the frequency of the notch, which is the best case.
- At 12 dB, every method except the notch has a negative mean on the MIT-BIH recordings, for all three noise types. At 0 dB the 0.5 to 40 Hz filters improve all three.
- The recordings differ widely. For the Butterworth filter 0.5 to 40 Hz and baseline wander at 12 dB:

| Record | 100 | 103 | 105 | 111 | 113 | 115 | 117 | 119 | 122 | 123 |
|---|---|---|---|---|---|---|---|---|---|---|
| dB | 0.9 | 2.1 | 6.5 | −10.0 | −6.9 | −5.3 | −3.5 | 0.3 | −4.0 | 2.3 |

- With strong muscle noise, the wavelet method has the largest mean SNR improvement of the five **and** the largest loss of R amplitude. The primary metric alone would hide this.

**Explained by theory**

- The Butterworth filter 0.5 to 100 Hz passes 60 Hz, so it cannot remove mains.
- A real recording contains drift and noise of its own. Removing them counts as error, because the recording is the reference. The error split for linear methods shows this: at 12 dB, most of the remaining error of the Butterworth filter 0.5 to 40 Hz is its change of the original recording, not added noise. The split cannot tell whether that change removed noise or damaged the ECG.

**Not shown**

- That any method is best. The order depends on noise type, level and metric.
- Anything significant across the whole table. The Holm correction covers the methods within one condition only, and there are nine conditions. At 6 dB, for example, the interval of the Butterworth filter 0.5 to 40 Hz excludes zero for baseline wander, but the corrected p-value is 0.11.
- Behaviour under real noise. The added noise is a mathematical model.
- Any clinical suitability.

**A detector error, not a denoising error.** In record 119, the beat detector makes errors in the recording even before noise is added. *Results and Comparisons* therefore shows the detector's result on the reference in a row of its own.

## Checking your result

1. Compare your table with the one above. The printed digits should agree. The last bits can differ on another processor.
2. *Repeat* in the *Experiment Center*, then look at *Results and Comparisons*. On the same computer all runs should be bit-identical.
3. *Package* exports the design, runs, statistics, figures and an explanation of every column. *Package with signals* adds the waveforms, so that every metric can be recomputed without CardioSignal.

This was done for the experiments shown here: the repetition of the synthetic one was identical in all 684 runs. For the MIT-BIH one, RMSE and SNR improvement were recomputed from the exported waveforms of 282 runs, and means, standard deviations, intervals and t-tests from the exported run table. All agreed.

The signals of the MIT-BIH recordings in a package are subject to the licence of the database.
