# Research roadmap

The platform provides the instruments. The research is still to be done: **no hypothesis has been tested, and there are no findings yet.**

## The working hypothesis

> A signal-quality-aware adaptive ECG denoising framework may improve the trade-off between noise reduction and preservation of important ECG waveform characteristics under varying noise conditions.

This is a conjecture. It may be wrong, and the experiments must be able to show that. The text can be edited on *Overview*, where earlier versions are kept.

To become testable it needs answers to four questions:

| Term | Must be specified |
|---|---|
| Signal-quality-aware | Which indicator, computed on which window, from past samples only or offline? |
| Adaptive | What changes: filter strength, choice of filter, step size? |
| Trade-off | Which two metrics, for example RMSE outside QRS against QRS amplitude change? |
| Varying conditions | Which noise, which SNR range, constant or changing within a recording? |

## Deliberately not included

A quality-aware adaptive algorithm is **not** built in. It would be the contribution of the paper, and its design is a scientific decision. The platform offers everything around it: quality indicators, adaptive filters, a plugin interface, baselines and evaluation.

## Suggested stages

**1. Understand the baselines.** Begin with the [example experiment](example_experiment.md). Then run the example designs of [Fixed and wavelet filters](algorithms.md#example-designs), first without noise. What does each filter do to a clean ECG? Then explain with the theory which method fails at which noise, and why.

**2. Validate the platform on real data.** Import and pairing of NSTDB and MITDB are checked, and the stated SNRs are reproduced (see [Datasets](datasets.md)). What remains is to reproduce at least one result from the literature. Until then the software is tested, but not validated for this purpose.

**3. Test the indicators.** Which quality indicators follow the true SNR on real recordings, and for which noise types? An adaptive method cannot be better than the indicator that controls it. If none works, that is a finding.

**4. Design the method.** Begin simply, for example with a choice between two filters controlled by one indicator. Implement it as a plugin. Two comparisons are essential:

- An **oracle** that is controlled by the true SNR. If even the oracle does not beat the best fixed method, quality awareness cannot help here.
- The **same method with fixed strength**. Only the difference to it is due to the adaptation.

**5. Confirm.** Fix the method and protocol, then run once on recordings that were not used so far. See [Evaluation protocol](evaluation_protocol.md).

**6. Write.** Report conditions in which the method is worse.

## Risks to the argument

- **Leakage.** An indicator computed with the clean reference is not available in practice.
- **Tuning.** An adaptive method has more parameters than a fixed one and gains more from tuning on test data.
- **Artifacts of switching.** Changing filters within a signal creates transients. Evaluate them as part of the method.
- **Narrow evidence.** The ECG records of NSTDB come from two recordings.

## Machine learning

None is included. The conventional methods are the baseline that a model would have to beat. Before introducing one:

1. Define the task and the source of the labels.
2. Split by person into training, validation and test data.
3. Store architecture, hyperparameters, seeds and learning curves.
4. Evaluate on held-out recordings, ideally from another database.
5. Compare with the best conventional method, tuned with equal effort.
6. Document failures.

A trained model can be a plugin like any other algorithm, with the digest of its weights as part of its version. PyTorch is not a dependency until then.

## Possible extensions of the software

- Multi-segment and multi-frequency WFDB records, EDF import
- Delineation of waves in single beats, and with it clinical intervals. So far only the average beat is measured
- A second beat detector, to separate effects of detector and denoiser
- Mixed-effects models for designs with several factors
- Correction for multiple comparisons across metrics. Methods and conditions are covered
