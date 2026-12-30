# X288 v2.3.0 local API

Run from the project directory after preparing the model files and GPU runtime described in the project README.

```powershell
python serve.py --model-dir "D:\models\Qwen3-0.6B" --port 8288
```

The default is `--policy nova`. The service keeps eight recent prompt lengths and uses a pinned status transfer. Select a policy when starting the service.

| Policy | Behavior |
| --- | --- |
| `nova` | Draft23, aligned multi-position kernels and a bounded prefill cache |
| `draft` | Draft23 on the v2.2 kernels without the prefill cache |
| `vector` | v2.2 decision rule and fallback. Uses aligned W12 loads or the original W4 verifier |
| `prior` | Same controller and fallback with the original projections |
| `width` | New block size rule with the original draft and projections |
| `adaptive` | v2.1 width controller and draft |
| `v1` | Earlier full-block controller |
| `live` | Rolling acceptance controller |
| `scalar` | One-token reference |

The policy controls decoding. Arithmetic questions use the same [v2.2 prompt and parser](COACH22.md) with any policy. Set `X288_SIZE` before starting each process. Use the matching directory for `0.6B`, `1.7B`, `4B` or `8B`. Use the ID from `/v1/models` for requests. The three smaller models use W12. The 8B service uses W4 linear layers, W8 vocabulary matrices and the K16/V8 cache, including on short inputs. Its ID is `x288-qwen3-8b`.

```powershell
$env:X288_SIZE = '8B'
python serve.py --model-dir "D:\models\Qwen3-8B" --policy nova --port 8288
```

All policies share the request format, stop rule and 48-token minimum for calculator mode. Only `nova` attempts to retain up to 1 GiB of restored prefill weights. It skips whole matrices when there is too little free memory. Choose `draft` to avoid this extra allocation. Keep the archived JSON files used by [Draft23](DRAFT23.md) in place. The service builds the table offline once per process.

Replace the example path with the directory containing the model weights and tokenizer. The defaults are `model` and port `8288`. Open [the dashboard](http://127.0.0.1:8288/) after the startup message appears. Ctrl+C stops the process. Opening `dashboard.html` directly displays the embedded measurements offline and disables generation. The page loads no external scripts or fonts. Its live test submits one independent prompt at a time and shows round-trip time including HTTP overhead. The recorded table stays unchanged.

## Try it in PowerShell

```powershell
$base = 'http://127.0.0.1:8288/v1'
$model = (Invoke-RestMethod "$base/models").data[0].id
$payload = @{
    model = $model
    messages = @(
        @{role='system'; content='Keep answers short.'}
        @{role='user'; content='What is a prime number?'}
        @{role='assistant'; content='An integer greater than one with exactly two positive divisors.'}
        @{role='user'; content='Give three examples.'}
    )
    temperature = 0
    max_completion_tokens = 64
} | ConvertTo-Json -Depth 5
$result = Invoke-RestMethod "$base/chat/completions" -Method Post -ContentType 'application/json' -Body ([Text.Encoding]::UTF8.GetBytes($payload))
$result.choices[0].message.content
$result.choices[0].finish_reason
$result.usage
```

## Calculator assistance

`x288_math` is an optional X288 extension. Omit it or set it to `false` for ordinary chat. Set it to the JSON boolean `true` for a single integer-valued arithmetic question. Send exactly one `user` message, without a system prompt or history. Use either token-limit field with a value from 48 to 256, or omit both for the default of 64. Malformed requests return HTTP 400 before inference.

```powershell
$base = 'http://127.0.0.1:8288/v1'
$payload = @{
    model = (Invoke-RestMethod "$base/models").data[0].id
    messages = @(@{role='user'; content='A shelf has 6 boxes of 8 pencils. How many pencils are there?'})
    x288_math = $true
    max_completion_tokens = 64
} | ConvertTo-Json -Depth 5
$result = Invoke-RestMethod "$base/chat/completions" -Method Post -ContentType 'application/json' -Body ([Text.Encoding]::UTF8.GetBytes($payload))
$result.choices[0].message.content
$result.usage
```

The model selects an expression and a calculator evaluates it with exact arithmetic. A valid expression can still represent the wrong calculation. In this mode only, the backend removes the exact trailing instruction ` Reply with the integer alone.` before asking for the expression.

The assistant returns an integer as text or `[no integer answer]` when the expression is invalid or truncated. Both outcomes use HTTP 200. Check `finish_reason` for `length` if generation exhausted the budget. Usage counts the formatted prompt and generated expression tokens. The final displayed answer can be shorter or longer than the generated expression.

## Supported subset

The wire format follows the OpenAI API references for [list models](https://developers.openai.com/api/reference/resources/models/methods/list) and [create chat completion](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create). Requests stay on this computer.

- `GET /v1/models` lists one local model. The default ID is `x288-qwen3-0.6b`. Its `created` value of zero represents an unspecified model creation date.
- `POST /v1/chat/completions` requires `model` and `messages`. Supply 1 to 64 messages with only `role` and nonblank string `content`. An optional initial `system` message precedes alternating `user` and `assistant` messages ending in `user`. Send the full history for every request. NUL and reserved `<|` sequences are rejected.
- The formatted prompt may contain up to 2,048 tokens, including chat delimiters. Use either `max_completion_tokens` or `max_tokens` for 1 to 256 output tokens in ordinary chat or 48 to 256 in calculator mode. Both default to 64.
- Only greedy decoding with `temperature: 0`, `n: 1` and `stream: false` is supported. These fields are optional. Unknown fields, sampling controls, custom stop sequences, tools, images and streaming are rejected.
- The single choice contains an assistant message and `finish_reason`. A detected end marker yields `stop`. Exhausting the token budget yields `length`. The backend reports prompt and completion token counts. The server sums them in `usage.total_tokens`.
- Use a UTF-8 JSON object with `Content-Type: application/json` and one decimal `Content-Length` up to 131,072 bytes. No compression or chunked transfer. The socket timeout is 10 seconds for idle reads. Generation may take longer.
- Chat errors include `error.message`. Expect 400 for invalid parameters or rejected input, 403 for host or origin mismatch, 404 for an unknown model or path, 408 for a body timeout, 411 for a missing or invalid length, 413 for an oversized body, 415 for unsupported media and 500 for an internal failure.

## Local access

The server binds only to IPv4 `127.0.0.1`. Host must match `127.0.0.1` or `localhost` with the listening port (omit default port 80). Browser requests must originate from that same HTTP address. There is no CORS grant, authentication or request logging. Any local process can use the API. If a client requires an API key, supply a dummy value such as `local`. Keep the service off proxies and tunnels and use it only on a trusted machine.

The server holds one model instance and processes requests serially on its owning thread. A slow client or long generation can delay other requests. Disconnecting does not cancel inference. This is a local demonstration service.

## CPU-only HTTP tests

```powershell
python -m unittest -v test_serve
```

Tests use an ephemeral loopback port and an in-memory engine. They exercise validation, response formatting, calculator request handling, failures and serialization. A mocked startup test checks all nine policy choices. These tests do not run the calculator, model or GPU.
