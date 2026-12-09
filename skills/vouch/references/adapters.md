# Adapters: `providers.json` format

```json
{
  "category": "web-search",
  "defaults": {"timeout_s": 30, "retries": 2, "k": 10},
  "providers": [
    {
      "id": "example",
      "name": "Example Search",
      "type": "http",
      "verified": false,
      "settings_note": "default depth, no date filter",
      "pricing": {"per_request_usd": 0.005},
      "request": {
        "method": "POST",
        "url": "https://api.example.com/search",
        "headers": {"Authorization": "Bearer ${EXAMPLE_API_KEY}", "Content-Type": "application/json"},
        "params": {},
        "json": {"query": "{{query}}", "max_results": "{{k}}"}
      },
      "response": {
        "results_path": "results",
        "fields": {"url": "url", "title": "title", "snippet": "content", "date": "published_date"},
        "answer_path": "answer"
      }
    }
  ]
}
```

## Rules

- `${ENV_VAR}` is replaced from the environment. If any variable is missing, the provider is **skipped** and
  the reason is logged. The run does not fail.
- `{{query}}` and `{{k}}` are replaced in `url`, `params`, `json` and `headers`. A value that is exactly
  `"{{k}}"` becomes an integer.
- `results_path` and `fields` use dotted paths with list indexes (`data.web.results`, `organic.0.link`).
- `answer_path` (optional) captures a generated answer, for answer-engine style APIs.
- `pricing`: use `per_request_usd`, or `per_1k_usd`, or `usd_from_response` (a dotted path to a cost the API reports).
- `type: "python"`: `{"module": "my_adapters.py", "function": "search"}`. The function is called as
  `search(query: str, k: int, **opts) -> {"results": [{"url","title","snippet"}], "answer": str|None, "cost_usd": float|None}`.
  Use it for SDK-only APIs, async/polling APIs, or two-step search+fetch flows.
- `type: "mock"`: deterministic fake results, for testing the pipeline without keys.

## MCP servers as providers

Local stdio server (launched and owned by the harness; the response it records is the raw `tools/call` result):
```json
{"id": "my-mcp-search", "name": "Vendor X (MCP)", "type": "mcp", "verified": false,
 "command": ["npx", "-y", "vendor-x-mcp"], "env": {"VENDOR_X_API_KEY": "${VENDOR_X_API_KEY}"},
 "tool": "web_search", "arguments": {"query": "{{query}}", "num_results": "{{k}}"},
 "response": {"results_path": "results", "fields": {"url": "url", "title": "title", "snippet": "text"}}}
```
Remote (streamable HTTP):
```json
{"id": "vendor-y-mcp", "type": "mcp_http", "url": "https://mcp.vendor-y.com/mcp",
 "headers": {"Authorization": "Bearer ${VENDOR_Y_KEY}"}, "tool": "search", "arguments": {"q": "{{query}}"},
 "response": {"results_path": "items", "fields": {"url": "link", "title": "title", "snippet": "snippet"}}}
```
The tool result is decoded as `structuredContent` if present, otherwise as the JSON inside the text content,
otherwise as `{"text": ...}`. Point `results_path` and `fields` at that payload.
To find the tool name and argument names, read the server's `tools/list` (or ask the agent, which already sees the user's MCPs).

## Evidence levels (shown in the report)
`raw-http` and `raw-mcp`: the exact response body is stored, and verifiers re-parse it. `adapter-output`: only what a custom
Python adapter returned (weaker: the adapter could transform the data). Prefer raw levels for anything you publish.
- Benchmark the tier that a typical customer would use; if a provider has "fast/deep" modes, either pick
  comparable ones or add each mode as a separate provider entry (e.g. `tavily-basic`, `tavily-advanced`).
