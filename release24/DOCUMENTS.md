# One document, four questions

This experiment asks whether related requests can share work when the source document stays fixed and the question changes. It is an opt-in, single-session control on the original v2.3 inference engine. The independent v2.4 path has no cross-request state.

## Workload

Eight existing X288 implementation files each yield four formatted prompts of 2,048 tokens. The final question concerns correctness, boundary tests, runtime or data flow. [The frozen inputs](documents.json) include the actual source excerpts and chat token IDs. [The builder](prefix24.py) reconstructs the records with the same Qwen tokenizer and checks that every excerpt starts at the beginning of its source file. Each group has a common prefix of at least 1,536 IDs. Only the first 1,536 are reused.

The first request builds one private slot. The next three ask different questions. Eight documents and two rounds give 16 builds and 48 hits in the reuse arm. The baseline independently processes the same 64 requests in the same order. Measurements alternate which path runs first across groups, reversing the sequence in the next round. Every generated sequence must match its one-token-at-a-time control, including its end marker or budget. The main question is the cost of the entire group, including the first build.

## Stored values

At each of 36 layers the first request saves the 6,144 FP16 query, key and value projection components for the first 1,536 positions, before rotary embedding. This costs 36 × 1,536 × 6,144 × 2 bytes, exactly 648 MiB on the device. It is separate from cached weights and compressed decode state. The original weights, quantization and decoder are unchanged.

On a hit, the runner recomputes each matrix product for the final 512 rows. It restores the prefix's projected QKV rows from the slot and executes full-length causal attention. The other skipped projection rows are cleared before the residual and activation kernels read them. Outputs are still generated token by token with verification. No completed answer is saved or copied.

Causal masking makes an earlier row independent of the later question. Changing a matrix shape can still change numerical rounding. Exact output agreement is checked on this finite workload. The server does not silently enable this optimization for arbitrary users.

## Scope and accounting

The slot belongs to one fixed engine, one model, one CUDA stream and one trusted session. Every input ID is range-checked. A hit requires equality of the entire 1,536-ID prefix. A failed operation invalidates the slot. Clearing the slot removes eligibility for reuse. Freeing the engine releases the allocation. Avoid reusing an instance across trust boundaries.

Timing includes the prefix check and cache fill. First-token results separate first positions from the three follow-up positions in each group. End-to-end throughput and board energy include all group members. Loading the model, generating the input set, allocating the empty slot and capturing graphs happen before measurement. The explorer's optional hit-rate slider interpolates observed averages. Only the three-hits-per-build workload was measured.

## Use the private session

The following example runs the four questions from the first source bundle. Use the inference environment in [the reproduction guide](REPRODUCE.md), run from the project root and set the environment variables for the 8B weights directory and the name of the competing Windows process. This example runs a model. It does not write benchmark evidence or open a server.

~~~python
import os
from pathlib import Path
from release24 import prefix24 as session
from campaign24 import resident
from generate import clipped
from idle24 import Guard
from live import complete
from prefix_verify import inputs

records = inputs()
model_dir = Path(os.environ["X288_MODEL_DIR"])
with Guard(os.environ["X288_MONITOR"]) as guard:
    with resident(model_dir, (session.N,)) as (engine, tok, meter, config, graphs, make, stack):
        if session.build(tok) != records:
            raise ValueError("Check the tokenizer revision")
        cache, size = session.capture(engine, make)
        for task in records["cases"][:4]:
            guard.sample()
            ids = records["prefixes"][task["id"]]
            answer = cache.request(ids, complete, 48)
            print(task["id"], "hit" if answer["cache_hit"] else "build")
            print(tok.decode(clipped(answer["ids"]), skip_special_tokens=True))
        cache.clear()
~~~

For your own data, provide exactly 2,048 formatted IDs from the verified tokenizer. A changed token anywhere within the first 1,536 IDs triggers a rebuild. The slot keeps one document at a time. Avoid padding a question to force a hit, since padding changes what the model sees.
