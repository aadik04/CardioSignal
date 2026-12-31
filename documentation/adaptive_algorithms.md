# Adaptive filters

## Principle

An adaptive noise canceller has two inputs: the noisy ECG $d[n]$ and a **reference** $u[n]$ that is related to the interference but not to the heartbeat. A filter with $L$ weights shapes the reference into an estimate of the interference, and the remainder is the output:

$$
y[n] = \mathbf w_n^{\mathsf T}\mathbf u_n, \qquad e[n] = d[n]-y[n], \qquad \mathbf u_n = (u[n],\dots,u[n-L+1])^{\mathsf T}
$$

Whatever in $d$ is correlated with the reference is cancelled. Two consequences:

- If the reference contains the ECG, the ECG is cancelled too.
- Without a reference there is no error signal to learn from. CardioSignal then refuses to run the filter and explains what is missing.

## Reference inputs

| Reference | What it is | Realistic? |
|---|---|---|
| Mains sinusoid | Generated at the assumed mains frequency | Yes. Two weights suffice for amplitude and phase. |
| Second channel | Another channel of the recording | Only if it contains noise but little ECG. Another ECG lead contains the heartbeat. |
| Simulated sensor | Observes the *injected* noise, with sensor noise and optional ECG leakage | **Privileged.** Exists only in controlled experiments. |
| Delayed input | The signal itself, delayed (adaptive line enhancer) | Yes, but the ECG is quasi-periodic and partly predictable from its past. |

Results with a simulated sensor are marked as using privileged information everywhere, including the exports. They show what would be possible *with* such a sensor. Never compare them with single-channel methods as if both had the same information. With zero sensor noise and leakage the result is an upper bound.

Each run stores the kind of reference, its source, whether it is generated, simulated or recorded, its assumptions, and the examination below. The clean ECG itself is never offered as a reference. Only the simulated sensor can contain part of it, as *ECG leakage*, to study the damage.

A second channel of a recording does not contain noise that is *added* to the first one. The interface says so. Such a design tests only whether the channel damages the ECG.

## Examination of a reference

Neither condition can be proved from two noisy signals, but common faults can be measured. Every reference is examined, and the findings appear with the result.

**Relation.** If the coherence of reference and input exceeds at no frequency what chance allows, there is nothing to cancel. With $K$ independent segments, two unrelated signals exceed the coherence $c$ at one frequency with probability $(1-c)^{K-1}$. The limit is set so that this happens at *any* frequency in 1 % of cases.

**Heartbeats.** The reference between 5 and 25 Hz is averaged in step with the beats of the input. The share of its power that survives is locked to the heartbeat. After subtracting the $1/B$ that random content leaves after $B$ beats, a share above 0.2 is reported as ECG in the reference.

The second test errs in one direction. Strong noise hides both the beats and the ECG. Measured on 29 MIT-BIH records (300 to 360 s) with coloured random noise, where the reference held the noise and the complete ECG:

| Input SNR | ECG recognised in the reference | False alarm without ECG |
|---|---|---|
| 12 dB | 29 of 29 | 0 of 29 |
| 6 dB | 24 of 29 | 0 of 29 |
| 0 dB | 16 of 29 | 0 of 29 |
| −6 dB | 0 of 29 | 0 of 29 |

**"No heartbeat found" is therefore no proof in strong noise.** The filters LMS, NLMS and RLS run in any case and show the findings. The [quality-aware strategy](quality_aware_strategy.md) refuses a reference that fails.

## LMS

$$
\mathbf w_{n+1} = (1-\gamma)\,\mathbf w_n + \mu\,e[n]\,\mathbf u_n
$$

Gradient descent on the instantaneous squared error. Some texts write $2\mu$; this implementation does not. The mean weights are stable for

$$
0 < \mu < \frac{2}{\lambda_{\max}},
$$

where $\lambda_{\max}$ is the largest eigenvalue of the reference autocorrelation matrix. A larger step is rejected. A step above the more cautious mean-square bound $2/(3LP)$, with $P$ the reference power, gives a warning. A usable step size depends on the units of the reference.

## Normalised LMS

$$
\mathbf w_{n+1} = \mathbf w_n + \frac{\mu}{\varepsilon+\lVert\mathbf u_n\rVert^2}\,e[n]\,\mathbf u_n, \qquad 0<\mu<2
$$

The step no longer depends on the level of the reference. A small $\mu$ converges slowly and leaves little residual error; a large one follows changes but lets the ECG disturb the weights.

## RLS

$$
\mathbf k_n = \frac{\mathbf P_{n-1}\mathbf u_n}{\lambda+\mathbf u_n^{\mathsf T}\mathbf P_{n-1}\mathbf u_n},\quad
\mathbf w_n = \mathbf w_{n-1}+\mathbf k_n e[n],\quad
\mathbf P_n = \tfrac1\lambda\left(\mathbf P_{n-1}-\mathbf k_n\mathbf u_n^{\mathsf T}\mathbf P_{n-1}\right)
$$

Solves the least-squares problem with exponentially decreasing memory of about $1/(1-\lambda)$ samples. It converges quickly for any reference spectrum, at a cost that grows with $L^2$.

A pure sinusoid excites only two directions. With more than two weights, $\mathbf P$ then grows without bound in the others (covariance wind-up). This is detected and reported as an error. Use two weights for a sinusoid.

## Comparison

| | LMS | NLMS | RLS |
|---|---|---|---|
| Initial state | $\mathbf w=0$ | $\mathbf w=0$ | $\mathbf w=0$, $\mathbf P=\mathbf I/\delta$ |
| Time constant of the mean weights, in samples | about $1/(\mu\lambda_i)$ for each eigenvalue | about $L/\mu$ for a white reference | a few times $L$, for any spectrum |
| Excess error, relative to the undisturbed output | about $\mu L P/2$ | about $\mu/(2-\mu)$ | about $L(1-\lambda)/(1+\lambda)$ |
| Stable in the mean for | $0<\mu<2/\lambda_{\max}$ | $0<\mu<2$ | $0<\lambda\le1$, if every weight is excited |
| Multiplications per sample | about $2L$ | about $3L$ | proportional to $L^2$ |

With all weights at zero, the first output equals the input. The samples before the segment are taken as zero.

The excess error is the price of adapting all the time. The formulas are theory for a white reference and small steps. Measured with 60 000 samples:

| Filter | Theory | Measured |
|---|---|---|
| LMS, $L=8$, $\mu=0.01$ | 0.040 | 0.041 |
| LMS, $L=8$, $\mu=0.03$ | 0.120 | 0.139 |
| NLMS, $L=32$, $\mu=0.2$ | 0.111 | 0.116 |
| NLMS, $L=32$, $\mu=0.6$ | 0.429 | 0.448 |
| RLS, $L=8$, $\lambda=0.99$ | 0.0402 | 0.0402 |
| RLS, $L=8$, $\lambda=0.98$ | 0.0808 | 0.0823 |

If the filter is shorter than the path from the noise source, the missing part stays. For a path of 8 coefficients and a white reference of power 1, the remaining power measured with RLS was 0.0719, 0.0228 and 0.0103 for 2, 4 and 6 weights. Theory gives 0.0729, 0.0229 and 0.0104, the sum of the squares of the missing coefficients. From 8 weights on it is zero to rounding.

**The LMS limit uses the mean power of the reference over the segment.** If the noise gets much stronger within it, the local power can exceed what the step allows, and the filter diverges although the step was accepted. NLMS does not have this problem.

**A filter can be unstable for a while and recover.** NLMS with very few weights divides by the present energy of the reference, which can be close to zero. If the estimate exceeds the largest input value more than 10 times, the result carries a warning. The numbers are kept, because the experiment should show the failure.

## The ECG disturbs the adaptation

For the filter, the ECG is the disturbance. Each QRS complex pushes the weights away from the correct values, and the error this leaves scales with the *ECG*, not with the noise. Two effects follow:

- At a high input SNR an adaptive filter can add more error than it removes.
- A smaller step size or longer memory reduces the disturbance but slows tracking.

## Example: noise that changes

Design `adaptive_changing_noise.json`: 6 synthetic signals of 120 s, 6 dB, two seeds. The adaptive filters have 16 weights and use a **simulated sensor**, so their results are optimistic. The low-pass needs no sensor. Mean SNR improvement in dB with 95 % confidence interval:

| Noise | Fixed low-pass 40 Hz | LMS, step 0.05 | NLMS, step 0.01 | NLMS, step 0.1 | RLS, forgetting 0.999 | RLS, forgetting 1 | NLMS, step 0.1, sensor sees 30 % ECG |
|---|---|---|---|---|---|---|---|
| Muscle noise throughout | 10.4 [10.4, 10.4] | 16.9 [16.3, 17.6] | 18.3 [18.2, 18.5] | 13.0 [12.8, 13.2] | 16.6 [16.4, 16.9] | 19.4 [19.2, 19.5] | −4.6 [−4.7, −4.6] |
| Muscle noise from 40 to 80 s | 10.3 [10.3, 10.3] | 14.2 [13.7, 14.7] | 8.6 [7.5, 9.8] | 5.4 [4.2, 6.5] | 15.7 [15.3, 16.0] | 17.9 [17.1, 18.7] | −4.7 [−4.8, −4.6] |
| Muscle noise, then electrode motion | 2.6 [2.6, 2.6] | 8.8 [8.4, 9.1] | −4.2 [−4.7, −3.6] | −0.4 [−1.6, 0.8] | 11.1 [10.7, 11.5] | 14.4 [13.6, 15.2] | −4.5 [−4.6, −4.4] |

- The best setting depends on the noise. NLMS with a step of 0.01 was close to the best for constant muscle noise. When the noise paused, it was worse than the fixed low-pass, and with electrode motion it added error.
- For NLMS, the pauses are the problem. The reference then consists of sensor noise only, and the normalised step stays as large as before.
- 30 % of the ECG in the sensor made the result worse than no processing.
- The signals differ only in heart rate and seed, so the narrow intervals say nothing about people.

## Diagnostics

The *Adaptation* tab shows the interference estimate and the norm of the weights over time. **Convergence time** is a heuristic: the norm is reduced to medians over 0.25 s blocks, the last quarter of the segment defines the steady level, and the result is the first block from which at least 90 % of the blocks stay near that level. If the weights still drift at the end, no number describes convergence, so look at the curve. The time is compared with the excluded edge of the segment, and a warning appears if the metrics include the adaptation phase.

With a sinusoidal reference and two weights, the correlation matrix has two different eigenvalues, so there are two time constants. The slower one determines the end of convergence.

## Implementation and tests

The recursions are written in NumPy, since SciPy has no adaptive filters. The tests compare them with analytical results: convergence to the least-squares solution, the decay predicted by the mean-weight recursion, exact cancellation of a sinusoid, the LMS stability limit, the detection of wind-up, the excess error, the effect of the filter length, tracking of a changed path, and independence of the unit.

The recursions loop over samples in Python. A half-hour channel at 360 Hz with two weights took about 1 s (LMS, NLMS) to 2 s (RLS) on the development computer. The reported processing time measures this implementation, not the algorithm's cost on a device.
