# repodiagram evaluation

- Model: `us.anthropic.claude-sonnet-4-6`
- Cases: 2, runs per case: 3, total runs: 6
- Limits: 30 turns and 3 submit attempts per run
- Date: 2026-12-04 23:27

Each number is the mean over runs, with the standard deviation (SD) showing how much runs varied. Runs that crashed count as 0 for success and recall and are left out of the other metrics.

## Overall

| Metric | Mean | SD | What it measures |
| --- | --- | --- | --- |
| Success | 100% | 0% | Runs that produced a verified diagram |
| Recall | 98% | 5% | Expected components that appear in the diagram |
| First-try pass | 83% | 41% | Runs whose first submission passed every check |
| Grounding (first try) | 100% | 0% | Boxes in the first submission whose file, line and symbol matched the code, before any feedback |
| Boxes | 15.8 | 6.3 | Verified boxes in the final diagram |
| Submit attempts | 1.2 | 0.4 | Submissions needed, including the one that was kept |
| Turns | 9.0 | 5.9 | Model calls in the run |
| Tokens | 145,868 | 152,215 | Input plus output tokens |
| Seconds | 30.7 | 19.5 | Wall-clock time of the run |
| Cost | $0.537 | $0.531 | From the token prices given with --price-in and --price-out |

## By case

| Case | Success | Recall | First-try pass | Grounding (first try) | Turns | Tokens | Cost |
| --- | --- | --- | --- | --- | --- | --- | --- |
| requests | 100% ± 0% | 96% ± 6% | 67% ± 58% | 100% ± 0% | 14.3 ± 1.2 | 281,231 ± 54,336 | $1.011 ± $0.172 |
| shop | 100% ± 0% | 100% ± 0% | 100% ± 0% | 100% ± 0% | 3.7 ± 0.6 | 10,505 ± 1,347 | $0.062 ± $0.003 |

## Most often missed

- requests: Prepare the request (missed in 1 of 3 runs)
