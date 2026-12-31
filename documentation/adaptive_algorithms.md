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

## The ECG disturbs the adaptation

For the filter, the ECG is the disturbance. Each QRS complex pushes the weights away from the correct values, and the error this leaves scales with the *ECG*, not with the noise. Two effects follow:

- At a high input SNR an adaptive filter can add more error than it removes.
- A smaller step size or longer memory reduces the disturbance but slows tracking.

This trade-off is where signal-quality-aware adaptation could help or fail. It is the subject of the working hypothesis; see the [Research roadmap](research_roadmap.md).

## Diagnostics

The *Adaptation* tab shows the interference estimate and the norm of the weights over time. **Convergence time** is a heuristic: the norm is reduced to medians over 0.25 s blocks, the last quarter of the segment defines the steady level, and the result is the first block from which at least 90 % of the blocks stay near that level. If the weights still drift at the end, no number describes convergence, so look at the curve. The time is compared with the excluded edge of the segment, and a warning appears if the metrics include the adaptation phase.

With a sinusoidal reference and two weights, the correlation matrix has two different eigenvalues, so there are two time constants. The slower one determines the end of convergence.

## Implementation and tests

The recursions are written in NumPy, since SciPy has no adaptive filters. The tests compare them with analytical results: convergence to the least-squares solution, the decay predicted by the mean-weight recursion, exact cancellation of a sinusoid, the LMS stability limit and the detection of wind-up.

The recursions loop over samples in Python. A half-hour channel at 360 Hz with two weights took about 1 s (LMS, NLMS) to 2 s (RLS) on the development computer. The reported processing time measures this implementation, not the algorithm's cost on a device.
