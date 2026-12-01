# Evaluating the agent

The evaluation suite runs the agent on a set of test cases, several times each, and measures how
well it did. Use it to compare models, prompts and settings with numbers instead of impressions.

## Run it

```bash
export REPODIAGRAM_MODEL=<bedrock-model-id>
python -m repodiagram eval-suite evals/cases --runs 3 --price-in 3 --price-out 15
```

- `--runs`: runs per case. The model gives different answers each time, so one run says little; 3 is the minimum, 5 is better.
- `--price-in` / `--price-out`: your model's price per million input and output tokens, to report cost. Optional.
- `--only NAME`: run one case, e.g. `--only shop` as a cheap smoke test.
- `--out`: results folder. Default: `evals/results/<date and time>/`.

Cases that point to a GitHub repository are cloned into `evals/repos/` the first time, at the pinned commit.
Before any model call, the suite checks that every checkout is at its commit and that every answer key
matches the code, so a typo in a key can't quietly lower the scores.

## What you get

```
evals/results/<date and time>/
  report.md              summary tables: overall, per case, most-missed components, failed runs
  results.json           every number in the report, plus one row per run
  <case>/run-<n>/
    diagram.json         the verified diagram
    trace.jsonl          every model reply and tool call, for debugging a bad run
    stats.json           turns, tokens, time and each submit attempt
    score.json           which expected components were found or missed
```

## Metrics

| Metric | Question it answers |
| --- | --- |
| Success | Did the run produce a verified diagram at all? |
| Recall | Did the diagram include the code a person would expect? (found ÷ expected components) |
| First-try pass | Did the first submission pass every check, with no feedback needed? |
| Grounding (first try) | Of the boxes in the first submission, how many cited a real file, line and symbol? This measures how often the model invents code locations before verification catches it. |
| Submit attempts, turns, tokens, seconds, cost | What did the result cost? |

Every metric is reported as a mean with its standard deviation across runs.

Recall does not measure precision: a diagram with extra boxes is not penalised. Judge that by reading a few
`diagram.json` files, or add a second model as a judge later.

## Add a test case

Create `evals/cases/<name>.json`:

```json
{
  "name": "requests",
  "question": "What happens when you call requests.get(url)?",
  "repo": {"url": "https://github.com/psf/requests", "commit": "<full 40-character commit id>"},
  "components": [
    {"name": "Public get function", "file": "src/requests/api.py", "symbol": "def get("}
  ]
}
```

- `repo`: either `{"path": "..."}`, a folder relative to the case file, or a `url` plus a pinned `commit`. Always pin
  a commit so that results stay comparable over time.
- `components`: the 5–10 pieces of code a good answer must include. `symbol` is text from the line that defines
  it, such as `def send` or `class Session`. Leave `symbol` out to accept any box in that file.
- Write the answer key by reading the code yourself, before you look at what the agent produces; otherwise the
  key drifts towards whatever the agent happens to find.
