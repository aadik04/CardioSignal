# Research readiness report

Result of an audit of the whole platform, version 0.7.0, on 31 December 2026, and of a second search for defects that led to version 0.7.1. It asks whether CardioSignal is reliable enough for serious independent experiments.

**This is a report about the software.** It draws no conclusion about any denoising method. It does not show that the quality-aware strategy is new, effective or clinically useful, and the audit is no substitute for a review by another person: it was carried out by the same AI assistant that wrote the software.

## 1. Overall status

**Ready for controlled comparisons of denoising methods, with limits.** The calculations agree with independent ones, experiments repeat bit by bit, and the exports are complete.

**Not ready for a confirmatory test of the hypothesis.** Three things are missing: a reproduced published result, unused test recordings from enough people, and a control that decides with the true noise (oracle).

| Question | Assessment |
|---|---|
| **Experiments**: can comparisons be controlled reliably? | Yes. All methods receive the identical input, and failures stay visible. |
| **Data**: are datasets and references handled correctly? | Yes for CSV and for the MIT-BIH databases. Other WFDB formats are tested with generated files only. |
| **Algorithms**: are they mathematically sound? | Yes, within the checks listed below. That says nothing about their benefit. |
| **Metrics**: are they appropriate and correct? | Calculated correctly. Beat metrics depend on one detector with known weaknesses, and wave shapes on the average beat. |
| **Reproducibility**: can another researcher repeat an experiment? | Yes with the same versions and type of processor. Not tried on another processor or on Windows and Linux. |
| **Statistics**: can results be analysed without misleading assumptions? | Mostly. Units and pairs are handled correctly. Several metrics are not corrected for, and samples are small. |
| **Documentation**: can an independent researcher use it? | Installation by the README was repeated successfully. No trial by a newcomer is on record. |

## 2. Completed functionality

One study was carried out through the running application with MITDB record 100, and these fifteen steps worked: loading, metadata, segment, noise, inspection of the noise, conventional, wavelet and adaptive processing, quality indicators, quality-aware processing, metrics, comparison, saving, repetition and export. An automated test repeats the same path on a generated record.

## 3. Components

*Verified* means: the results agree with an independent calculation or with real data of known properties. It does not mean clinically validated.

| Component | Class | Basis or reason |
|---|---|---|
| CSV import | Verified | Exact values, 15 kinds of damaged or unusual files |
| WFDB import, format 212 | Verified | All records of MITDB and NSTDB load; three records equal an own decoder bit for bit |
| WFDB import, other formats | Implemented but incompletely validated | Generated files only |
| Noise injection and SNR | Verified | clean + noise = noisy bit for bit; SNR within $10^{-9}$ dB of the target |
| Synthetic noise models | Implemented but incompletely validated | Spectra and statistics are as documented. How closely they resemble real noise is not measured. |
| Synthetic ECG | Implemented but incompletely validated | Does what it documents. All beats are equal, so it cannot represent people. |
| Butterworth, Chebyshev I and II, notch | Verified | Own derivation from the textbook formulas, difference below $10^{-9}$ |
| Elliptic, Bessel, FIR | Verified | Stated response equals the gain measured with sinusoids within $10^{-8}$ |
| Wavelet denoising | Verified | Equals an own transform with soft universal threshold. Other thresholds are tested by their formulas. |
| LMS, NLMS, RLS | Verified | Equal their recursions; RLS equals the least-squares solution at every sample |
| Examination of reference inputs | Scientifically questionable | In strong noise it does not notice ECG in the reference: 0 of 29 cases at −6 dB. A pass is no proof. |
| Simulated sensor as reference | Scientifically questionable | It sees the added noise. Results are upper bounds and are labelled as such. |
| Error metrics, spectra, coherence | Verified | Own calculation on three real records, relative difference below $10^{-14}$ |
| Shape of the average beat | Implemented but incompletely validated | Correct on constructed beats. Not compared with measurements by experts. |
| Beat matching | Verified | Equals an own optimal matching |
| Beat detection | Scientifically questionable for some recordings | F1 of 0.85 on record 208 in segments of 30 s. There is no second detector. |
| Quality indicators | Implemented but incompletely validated | Definitions are verified. Which of them show real noise reliably is an open question. |
| Combined quality score | Scientifically questionable as a measure | A heuristic with chosen weights. Useful for inspection, not as evidence. |
| Quality-aware strategy | Implemented but incompletely validated | Works as documented. Its drift rule misses most moderate drift, and its limits come from one database. |
| Statistics | Verified | $t$, Wilcoxon and Holm agree with own calculations; seeds do not raise the sample size |
| Experiments, storage, repetition, export | Verified | See sections 6 to 8 |
| Interface | Implemented but incompletely validated | Checked in one browser, not with a screen reader |
| Clinical intervals (QRS duration, QT) | Not implemented | Waves are not delineated in single beats |
| Oracle control, second beat detector | Not implemented | |
| Import of EDF, DICOM and multi-segment WFDB | Not implemented | Multi-segment records are refused with an explanation |
| Correction across several metrics | Not implemented | |
| Reproduction of a published result | Not implemented | The stated SNRs of NSTDB are reproduced, but no published comparison of methods |

## 4. Verified datasets and formats

NSTDB and MITDB, version 1.0.0. All records load, the stated SNRs of NSTDB are reproduced, and the 803 source files had the same checksums before and after the audit. Details are in [Datasets](datasets.md).

## 5. Findings and corrections

### Audit of version 0.7.0

No error was found in a formula, and **no correction changed the number of a completed run**. These defects were found and corrected. The defects of calculation, import and error handling have tests that fail with version 0.6.0. The changes of appearance were checked in the browser.

| Finding | Consequence | Correction |
|---|---|---|
| Importing a file again with a corrected unit, channel name or annotations returned the old recording | **Wrong unit or annotations without notice** | The import compares these too |
| A FIR band-stop filter whose order is too low for the lower edge amplified the signal, from 2 times to many thousand times | **Misleading results** with an insufficient warning | Warning above 1.1 times, refusal above 10 times |
| Adaptive filters could exceed the input several hundred times without a warning | A failure could pass as a result | Warning above 10 times |
| Cutoffs extremely close to 0 Hz, and beat metrics at 40 Hz sampling or less, caused an internal error, which stops an experiment | Lost runs | Refused or unavailable, with the reason |
| Values such as $10^{308}$ in a file caused an internal error | Import failed without a reason | Refused with an explanation |
| Internal errors appeared as *The backend cannot be reached* | Search in the wrong place | A message of its own, details in the log |
| Implausibly high sampling frequencies and repeated channel names passed without a remark | Easily overlooked | Remark with the recording |
| Kurtosis and skewness were given for windows that vary by rounding only | Meaningless number | Unavailable |
| Small texts on inset panels of the light theme had a contrast of 4.4 to 1; all pages had the same title; headings skipped a level | Harder to read and navigate | Corrected |

### Second search, version 0.7.1

It used random settings, damaged files, every route of the backend and every page of the interface. **One correction changes numbers**: wavelet denoising with *hard* shrinkage and the rule *SURE* or *BayesShrink*. All example designs give the same bits as before.

| Finding | Consequence | Correction |
|---|---|---|
| Recursive band-stop filters of high order with a wide stopband can consist largely of rounding errors | **Wrong waveform without notice** | Measured for every design: warning above $10^{-6}$ of the output, refusal above $10^{-3}$ |
| Hard thresholding kept a coefficient that equals the threshold | One coefficient per level remained that the rule removes | Follows the formula, algorithm version 1.0.1 |
| CSV files lost rows at an empty line or an open quotation mark | **All later samples shifted without notice** | Refused, with the reason |
| A short gap could disappear from the plot of a long recording | Missing samples overlooked | Every gap stays visible |
| Design files could pick a recording with the same samples but another unit | Wrong unit in a repetition elsewhere | Unit and beats are compared too |
| Different sources stated for one person, or noise added to a noisy recording, passed without a remark | Sample looks larger, or noise counts as reference | Caution in the review of the design |
| The verdict *not related* was given for adaptive references that could not be tested | Misleading | No verdict, with the reason |
| One window with a constant clean signal blocked the comparison of quality indicators | Analysis unavailable | That window is left out |
| Muscle noise of a few samples, spectrograms without overlap, wrong types in design files, very large integers and figure limits that are not finite caused internal errors | No result and no reason | Works or is refused with an explanation |
| Labels with `$` broke exported figures, long names squeezed or cut them, and SVG files differed between exports | Figures missing, hard to read or not repeatable | Corrected |
| Removing a row in a list of methods, steps or noise passed its invalid text to the next row | Wrong field marked | Every row keeps its own state |
| The comparison table lacked the detector's own errors, and only one of several limits was drawn | Beat metrics easily misread | Shown |
| A cancelled experiment that was still waiting ended only when its turn came; a page kept its error after the backend came back | Confusing | Corrected |

Smaller defects of wording and display were corrected as well.

## 6. Test results

Run on 31 December 2026 with Python 3.15.3 on macOS (Apple silicon):

| Suite | Result |
|---|---|
| Engine, including `tests/test_audit.py` | 1094 passed |
| Real MIT-BIH files | 14 passed |
| Backend, including the complete workflow | 241 passed |
| Interface | 178 passed |
| Ruff, TypeScript, production build | no errors |

`tests/test_audit.py` calculates expected values from definitions with plain NumPy. In addition, three programs called the algorithms with random settings and signals for 50 seconds each, and about 15,000 random requests went to the running backend. Most of these were refused as invalid, which was their purpose. After the corrections, new random calls and another 8,100 requests found no further defect. The second search repeated this with other random settings and found the defects listed for version 0.7.1. **This shows that random testing does not find everything**, and further defects must be expected.

**Passing tests show that the software computes what it documents. They are no scientific validation.**

## 7. Reproducibility

- A fresh installation by the README passed the complete test suite of version 0.6.0. An experiment with eight methods and five noise types gave the same bits there as here, and with one or several threads.
- 1,089 runs made with versions 0.1.0 and 0.5.0 were repeated with versions 0.7.0 and 0.7.1. All are bit-identical.
- The 7,268 runs of the 16 example designs give identical signals and metrics in versions 0.7.0 and 0.7.1.
- [Reproducibility](reproducibility.md#sources-of-nondeterminism) lists the sources of nondeterminism.

## 8. Performance and reliability

Measured once on one computer (Apple silicon, 10 cores), as an orientation:

| Task | Time |
|---|---|
| One fixed or wavelet filter, 30 minutes at 360 Hz | about 0.01 s |
| LMS or NLMS / RLS, 30 minutes | 1 s / 2.7 s |
| Quality-aware strategy, 30 minutes | 0.4 s |
| All metrics, 30 minutes | 0.2 s |
| Wavelet or Butterworth, 24 hours of one channel | below 1 s, about 2.3 GB of memory |
| Import of a CSV file with 12 channels and 650,000 rows (56 MB) | 2.6 s, about 1.1 GB of memory |
| Experiment of 5,000 runs of 10 s (the maximum) | 28 s |
| Its statistics / package without signals | below 0.2 s / 2.2 s |

The bottlenecks are the adaptive filters, which run sample by sample in Python, and memory when large CSV files are read. Neither prevents typical studies.

When the backend was killed during an experiment, the database stayed intact, all finished runs and signals remained readable, and the experiment was marked as interrupted. It must be repeated from the beginning.

## 9. Known limitations

- **Real references contain noise.** At high SNR, removing it dominates the error of a good filter. The data cannot separate the two.
- **Statistical power is low.** In the comparison of the strategy with its control at 6 dB, the 95 % interval was [−1.2, 2.1] dB with 14 recordings. From its width, only a true difference of about 2.3 dB would have been found with 80 % probability. Finding 1 dB would need roughly 65 recordings, and MITDB has only 47 people. This is an estimate from the measured spread.
- **The 14 evaluation recordings have been used once**, and 13 of them come from the part of MITDB that was selected for uncommon arrhythmias.
- **Noise in a real ECG can depend on the ECG and on movement.** Added noise does not.
- **One detector, one database, one computer.**
- **Exported figures lack characters that their font does not contain,** such as Chinese and Japanese ones. They appear as empty boxes. Data files are not affected.

[Scientific assumptions](scientific_assumptions.md) lists what follows from each assumption.

## 10. Unresolved issues

1. No published result is reproduced, so the baselines are not checked against the literature.
2. The oracle control is missing. Without it, a failure of the strategy cannot be traced to its indicators or to its processing steps.
3. New, unused recordings are needed for a confirmatory test.
4. Results on another type of processor, on Windows and on Linux are unknown.
5. No review of the code and the documentation by a second person is on record.

## 11. Recommended next steps

In this order:

1. Reproduce one published comparison of filters on NSTDB or MITDB.
2. Ask a person with experience in signal processing to review methods and assumptions.
3. Build the oracle control. If it does not beat the best fixed method, quality awareness cannot help in this form.
4. Obtain a second database with enough people, and keep part of it unused.
5. Add a second beat detector before drawing conclusions from beat metrics.
6. Write the protocol, with one primary metric and the sample size, before the confirmatory experiment.

## 12. What can be studied now

- How fixed, wavelet and adaptive filters behave under noise of known type and level, on synthetic and MIT-BIH recordings.
- How much a filter distorts an ECG without added noise, on the synthetic ECG.
- Which types of noise a linear filter leaves, exactly, and a nonlinear one, by separate conditions.
- Which quality indicators follow the true SNR.
- Pilot studies that estimate effect and spread for a later confirmatory study.

## 13. Not ready for research use

- Any statement about diagnosis, patients or clinical benefit
- Clinical intervals and the shape of single beats
- Beat metrics on recordings where the detector fails on the clean signal
- The combined score as an outcome
- Results with the simulated sensor as evidence for practical use
- A claim that the quality-aware strategy is better or worse than its control
