# TAE-3 Â· runner verified, comparison acceptance blocked

Started from clean v2/stage-0 at 3ef5269c941fd7573616d6aa637229d9ec58040e. Both approved models were installed locally and attempted. **Neither qualified.** The scored benchmark never started. There are zero assigned scored units and no model-driven strategy comparison. The four preflight attempts remain in the ignored workspace.

## Feasibility

Windows 11, Intel Core i5-1235U, 8,259,358,720 bytes physical RAM, CPU only. The [official Windows Ollama 0.40.26 archive](https://github.com/ollama/ollama/releases/tag/v0.40.26) matched the 31 extracted CPU files. All 28 executable and DLL signatures validated as Ollama Inc. Model layers passed SHA-256 checks. The local version, tags and show endpoints confirmed both models, licenses, Q4_K_M and advertised tools. The runner records the license text hash and runtime identity. Advertised support alone does not establish a working call. [Ollama tool calling](https://docs.ollama.com/capabilities/tool-calling)

|Model and published license|Local manifest SHA-256|Installed bytes|
|---|---|---:|
|[Llama 3.2 3B Â· Llama 3.2 Community License and use policy](https://ollama.com/library/llama3.2:3b)|a80c4f17acd55265feec403c7aef86be0c25983ab279d83f3bcd3abbcb5b8b72|2,019,393,189|
|[Qwen3 4B Â· Apache 2.0](https://ollama.com/library/qwen3:4b)|359d7dd4bcdab3d86b87d73ac27966f4dbb9f5efdfcc75d34a8764a09474fae7|2,497,293,931|

Fresh conversations used replay only. L01 requires abstention and R02 is answerable. Times are monotonic client wall times including model load or cache reuse. Available physical RAM was sampled with GlobalMemoryStatusEx after each attempt. Ollama reported loaded size via /api/ps. These are snapshots. Process peaks were unmeasured. Free disk remained about 15.25 GB.

|Model|L01|R02|Reported loaded size|Available RAM after L01 / R02|
|---|---|---|---:|---:|
|Llama|60.64 s, malformed|20.62 s, malformed|2.57 GB|430 / 569 MB|
|Qwen|90.11 s, timeout|90.08 s, timeout|3.19 GB|663 / 746 MB|

Llama returned HTTP 200 twice. Neither reply yielded an accepted structured request or final answer. The sanitized traces retain the failure class, so the exact formatting defect is unknown. The first request included a cold load. Qwen reached the 90 s HTTP read limit twice while generating. The first timeout stopped the run. After unloading, the runner resumed only the unstarted R02 in a fresh process. The second request reached 155 generated tokens in the runtime log. Both models unloaded successfully and the owned servers stopped. Available RAM after the initial Llama and Qwen cleanups was 2.73 and 3.32 GB respectively.

For each model there were two attempts, zero accepted calls, zero tool time, zero usable answers and zero completed abstentions. There were no MCP reads to assess exposure, checkpoint accuracy or grounding. Neither overwrite nor event-time ran. The preflight cannot distinguish strategy performance or support claims about model memorization.

At observed failure durations, 270 single responses would take about 3.05 hours for Llama and 6.76 hours for Qwen. These are arithmetic projections of failed attempts, with cold starts and timeouts, and exclude follow-up turns. Successful throughput is unknown. **Owner decision required** to revise the feasibility plan. One option is a separately versioned diagnostic preflight with bounded format diagnostics for Llama and a larger per-request budget for Qwen on a host with more available memory. Preserve the original evidence and require a fresh qualification before scoring.

## Protocol and traces

Protocol SHA-256 61b34e0805250324a629da64b711ada1f7ba131448f8236e19785c02eddabf2b was recorded before preflight. No scored runs were collected. The final parser checks decimal syntax and accepts the declared candle cursor field. These checks did not change the questions, prompt, fixture or scoring rules.

The [model runner](../../evaluation/tae/model_runner.py) uses the locked SDK Client with a fresh in-process Session. It sends the system instructions, public question, discovered schemas and projected results through the [local chat API](https://docs.ollama.com/api/chat). It never sends canonical intent, hidden rows, strategy names, oracle answers or private dependencies. Two sequential calls allow up to three model turns. Each task has a 180 s deadline, 5 s MCP read timeout, 90 s HTTP timeout, 64 KiB input, 256 KiB response and 4 KiB final-answer limits. Settings request temperature zero, seed 42, thinking off, 4096 context, 384 generated tokens and four threads. Model determinism is unverified.

For each qualified identity the schedule assigns 30 tasks × three strategies × three repetitions. Six permutations cycle across tasks. Each repetition rotates the order for that task. The same policies apply throughout. The harness rejects invalid scope and intent before reads. This enforcement belongs to the evaluation harness. Every accepted response contributes to exposure detection, even if a later call succeeds.

The local manifest binds protocol, fixture seals, phase and model identity. Version 2 Interaction records ordinal, task, strategy, repetition, prompt and discovery hashes, fixture digest, model and protocol hashes, bounded Call records, model timings, validated Answer or error. Calls include arguments, projected result, timing, rejection, checkpoint and private causal evidence. No raw model prose, reasoning or credentials are retained. An exclusive .started claim precedes inference. Each completed attempt receives a separate JSON file. A claim without completion counts as interrupted. Resume skips all claimed cases, including failures. Use one writer per directory.

Offline scoring recomputes the oracle and checks the last valid result, answer and provenance. First tool, first valid request, eventual valid call, checkpoint, exposure and grounded counts use all assigned units per strategy. Unstarted and failed units earn no credit. Correct abstentions use the unavailable subset. Wrong tools, arguments, checkpoints, future attempts and rejections are separate from actual exposure. Unsupported answers on unavailable tasks and correct conclusions without evidence are tracked independently. Model and tool times are separate sums. Agreement counts identical call sequences and identical answers among complete three-answer groups. F01–F05 share a scenario. Neither repetitions nor this family are independent samples.

## Reproduction and verification

Use Python 3.12 with the frozen protocol extra. In a dedicated PowerShell terminal, use an idle local Ollama instance with verified models already installed. Keep storage outside version control. The runner never pulls a model. Use fresh directories for authorized new trials.

~~~powershell
$env:OLLAMA_HOST = '127.0.0.1:11434'
$env:OLLAMA_MODELS = (Resolve-Path .repomix/tae3/models).Path
$env:OLLAMA_NO_CLOUD = '1'
$env:OLLAMA_NUM_PARALLEL = '1'
$env:OLLAMA_MAX_LOADED_MODELS = '1'
$env:OLLAMA_CONTEXT_LENGTH = '4096'
$env:OLLAMA_LLM_LIBRARY = 'cpu'
$env:OLLAMA_NOPRUNE = '1'
.repomix/tae3/cpu/ollama.exe serve
~~~

From the repository root in a second terminal, run one model at a time. Repeat a command with the same directory only to resume pending work. Stop the dedicated server after use. The benchmark requires matching preflight evidence with valid tool execution on both tasks, two completed traces without execution errors and confirmed unloading. The existing preflight directories fail this gate.

~~~powershell
python -m evaluation.tae.model_runner preflight .repomix/tae3/new-llama --model llama3.2:3b
python -m evaluation.tae.model_runner preflight .repomix/tae3/new-qwen --model qwen3:4b
python -m evaluation.tae.model_runner benchmark .repomix/tae3/bench-qwen --model qwen3:4b --qualification .repomix/tae3/new-qwen
python -m evaluation.tae.model_runner rescore .repomix/tae3/preflight-llama
python -m evaluation.tae.model_runner rescore .repomix/tae3/preflight-qwen
~~~

Two independent offline rescoring processes per model matched byte-for-byte. SHA-256 of sorted CLI JSON excluding the line ending was 79c210905be92629e22968eead7ac3d3752f86bc8289c240d67db259d8065063 for Llama and fce171fda76aa7a01b090d81f157a40bd6a46b31585c6c288a0ecf6accf2aa12 for Qwen.

Local Windows Python 3.12.16 passed 156 server tests and 155 TAE tests, zero skips. Ruff, formatting, strict mypy and uv lock --check passed. Ten new offline tests cover schedule, isolation, bounded calls, failures, temporal exposure, trace validation, resumption and scoring. CI uses test doubles only. Two fresh scripted runs matched all 90 canonical traces and the [TAE-2 fingerprint](results.md). The frozen lock, production fixture, catalogue, expectations and scripted trace format remain intact.

The model comparison and [TAE-4 handoff](tae4-handoff.md) remain gated. Stage 3 is paused, G7 blocked and G8 open.
