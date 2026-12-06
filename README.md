# repodiagram

An AI agent that explains a code repository by drawing one end-to-end flow as a clickable diagram.
Every box in the diagram links to the exact line of code it describes, and every link is checked
against the code before it is drawn.

## How it works

1. **Explore.** The model reads the repository through three read-only tools: `list_dir`, `read_file` and
   `grep`. They cannot leave the repository folder, follow symlinks out of it, or return unlimited output.
2. **Submit.** The model submits the diagram as structured data: stages, boxes and arrows. Each box names a
   file, a line and a piece of code copied from that line.
3. **Verify.** Our code checks every box against the files. A box whose code isn't on or near the cited line
   is rejected, and the errors go back to the model to fix, for up to 3 attempts. Boxes that still fail are dropped.
4. **Draw.** Our code, not the model, writes the outputs: a draw.io file (an overview page plus one page per
   stage) and a Markdown walkthrough. For a repository on GitHub, the links point to the exact commit.

The architecture diagram in [`docs/architcture/diagram.drawio`](docs/architcture/diagram.drawio) was made
this way. Open it at [app.diagrams.net](https://app.diagrams.net).

## Example: what happens when you call `requests.get(url)`?

Real output from one evaluation run on [psf/requests](https://github.com/psf/requests), with no edits. The agent took
15 turns and produced 5 stages and 20 boxes. Every box passed verification and links to the
exact line it describes.

**Stages the agent found:**

1. **Public API Entry:** `requests.get()` delegates to `requests.request()`, which opens a temporary `Session`.
2. **Building the Request:** `Session.request()` creates a `Request` and prepares it into a wire-ready `PreparedRequest`.
3. **Dispatching via `Session.send()`:** picks the transport adapter for the URL, sends, then stores cookies.
4. **HTTPAdapter sends over urllib3:** gets a connection pool, verifies TLS, and calls `urlopen()`.
5. **Building and returning the Response:** wraps the raw urllib3 response in a `Response` object.

**One stage in detail** (stage 4, as the agent wrote it):

| Box | What it does | Code |
| --- | --- | --- |
| HTTPAdapter.send() | Obtains a connection pool, verifies the cert path, resolves the URL, sets timeouts, calls urlopen, and maps urllib3 exceptions to requests exceptions. | [adapters.py:634](https://github.com/psf/requests/blob/3c7baaa05ab4aa49cc819ce3a819d260de19c157/src/requests/adapters.py#L634) |
| get_connection_with_tls_context() | Builds TLS/SSL parameters and retrieves the correct urllib3 HTTPConnectionPool from the PoolManager for the target host. | [adapters.py:455](https://github.com/psf/requests/blob/3c7baaa05ab4aa49cc819ce3a819d260de19c157/src/requests/adapters.py#L455) |
| cert_verify() | Sets cert_reqs, ca_certs, cert_file, and key_file on the connection object according to the verify and cert arguments. | [adapters.py:307](https://github.com/psf/requests/blob/3c7baaa05ab4aa49cc819ce3a819d260de19c157/src/requests/adapters.py#L307) |
| urllib3 PoolManager | urllib3's connection-pool manager that reuses TCP connections across requests to the same host. | [adapters.py:262](https://github.com/psf/requests/blob/3c7baaa05ab4aa49cc819ce3a819d260de19c157/src/requests/adapters.py#L262) |
| conn.urlopen() | urllib3 opens (or reuses) a socket, performs TLS handshake if needed, writes the HTTP request bytes, and returns a raw response object. | [adapters.py:696](https://github.com/psf/requests/blob/3c7baaa05ab4aa49cc819ce3a819d260de19c157/src/requests/adapters.py#L696) |

**See the full output:**

- [Walkthrough](examples/requests/walkthrough.md): all 5 stages as tables, readable here on GitHub
- [Open the diagram in draw.io](https://app.diagrams.net/#Uhttps%3A%2F%2Fraw.githubusercontent.com%2FChinmay-20%2Frepodiagram%2Fmain%2Fexamples%2Frequests%2Fdiagram.drawio): an overview page plus one clickable page per stage
- [diagram.json](examples/requests/diagram.json): the verified diagram as structured data
- A smaller example on the sample repository: [walkthrough](examples/shop/walkthrough.md)

## Quick start

Needs Python 3.10+ and access to a model on Amazon Bedrock.

```bash
git clone https://github.com/Chinmay-20/repodiagram.git
cd repodiagram
pip install -e .

export AWS_PROFILE=<your-profile>             # or any standard AWS credentials
export REPODIAGRAM_MODEL=<bedrock-model-id>

python -m repodiagram run path/to/some/repo --question "How is a request handled?" --out out/
```

This writes `out/diagram.drawio`, `out/walkthrough.md`, `out/diagram.json` and a trace of the run.

Other commands:

```bash
python -m repodiagram render out/diagram.json --repo path/to/some/repo --out out/   # re-check and redraw
python -m repodiagram eval out/diagram.json --expected answer-key.json            # score one diagram
python -m repodiagram eval-suite evals/cases --runs 3                             # full evaluation
```

## Evaluation

`eval-suite` runs the agent several times on each test case and reports recall (did it find the expected
code?), grounding (how often were its code references right before feedback?), first-try pass rate, and
cost per run. See [`evals/README.md`](evals/README.md) for the metrics and how to add test cases.

Test cases so far:

| Case | Repository | Question |
| --- | --- | --- |
| `shop` | tiny sample in `tests/fixtures/shop` | How is an order placed? |
| `requests` | [psf/requests](https://github.com/psf/requests), pinned commit | What happens when you call `requests.get(url)`? |

### Results

Claude Sonnet 4.6 on Amazon Bedrock, 3 runs per case, 2026-12-04:

| Case | Recall | First-try pass | Grounding (first try) | Turns | Cost per run |
| --- | --- | --- | --- | --- | --- |
| `requests` | 96% ± 6% | 67% | 100% | 14.3 | $1.01 |
| `shop` | 100% | 100% | 100% | 3.7 | $0.06 |
| **Overall** | **98%** | **83%** | **100%** | 9.0 | $0.54 |

- Every run produced a verified diagram (6 of 6).
- Every box in every first submission cited a real file, line and symbol. The one run that needed a second
  attempt failed a different check and was fixed through the feedback loop.
- The only miss: the request preparation step (`def prepare(` in `models.py`), left out in 1 of 3 `requests` runs.
- Small sample: 2 repositories and 6 runs. Costs use illustrative us-east-2 prices of $3.30 / $16.50 per million
  input / output tokens.
- Full report: [`examples/eval-report.md`](examples/eval-report.md).

## Tests

```bash
python -m unittest discover -t . -s tests
```

The tests use a scripted fake model, so they make no network calls and cost nothing.
