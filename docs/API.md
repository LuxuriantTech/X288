# X288 v2.0.0 local API

Run from the project directory after preparing the model files and GPU runtime described in the project README.

```powershell
python serve.py --model-dir "D:\models\Qwen3-0.6B" --port 8288
```

The default uses the v1 width rule with end-token handling. Set `--policy live` to try the rolling acceptance rule or `--policy scalar` for the one-token control. Set `X288_SIZE` to `1.7B` or `4B` before starting a process with the corresponding model directory. Use the ID from `/v1/models` for requests. The W4 8B study requires a longer prefix and is excluded from chat serving.

Replace the example path with the directory containing the model weights and tokenizer. The defaults are `model` and port `8288`. Open [the dashboard](http://127.0.0.1:8288/) after the startup message appears. Ctrl+C stops the process. Opening `dashboard.html` directly displays the embedded measurements offline and disables generation. The page loads no external scripts or fonts. Its live test submits one independent prompt at a time and shows round-trip time including HTTP overhead. The recorded table stays unchanged.

## Try it in PowerShell

```powershell
$base = 'http://127.0.0.1:8288/v1'
Invoke-RestMethod "$base/models"
$payload = @{
    model = 'x288-qwen3-0.6b'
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

## Supported subset

The wire format follows the OpenAI API references for [list models](https://developers.openai.com/api/reference/resources/models/methods/list) and [create chat completion](https://developers.openai.com/api/reference/resources/chat/subresources/completions/methods/create). Requests stay on this computer.

- `GET /v1/models` lists one local model. The default ID is `x288-qwen3-0.6b`. Its `created` value of zero represents an unspecified model creation date.
- `POST /v1/chat/completions` requires `model` and `messages`. Supply 1 to 64 messages with only `role` and nonblank string `content`. An optional initial `system` message precedes alternating `user` and `assistant` messages ending in `user`. Send the full history for every request. NUL and reserved `<|` sequences are rejected.
- The formatted prompt may contain up to 2,048 tokens, including chat delimiters. Use either `max_completion_tokens` or `max_tokens` for 1 to 256 output tokens, default 64.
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

Tests use an ephemeral loopback port and an in-memory engine. They exercise validation, response formatting, failures and serialization. They do not measure model quality, GPU execution or energy.
