# AI provider configuration

All of this is done in **Settings → AI**. No code change, rebuild or administrator right is needed.
Every address, name and key below is invented.

## What was tested
| Connection | State |
|---|---|
| Ollama on this computer | Used by the project's user on Windows with a 4B model (builds up to 88). In this round only mock servers |
| Claude API, OpenAI API, compatible servers, company gateway, proxy, certificate | **Mock servers only** (`tests/test_ai_servers.py`). They show that the program sends the documented request form and handles errors; they do not show that a real service accepts it |

## Provider types
| Type | Place | Protocol | Preset address | Key |
|---|---|---|---|---|
| Ollama | this computer | Ollama | `http://127.0.0.1:11434` | none |
| LM Studio | this computer | OpenAI Chat Completions | `http://127.0.0.1:1234/v1` | none |
| llama.cpp server | this computer | OpenAI Chat Completions | `http://127.0.0.1:8080/v1` | none |
| Company server / gateway | company | any of the four | – | Bearer |
| OpenAI-compatible server | company | OpenAI Chat Completions | – | Bearer |
| Anthropic-compatible server | company | Anthropic Messages | – | `x-api-key` |
| Ollama (company server) | company | Ollama | – | none |
| Anthropic Claude API | external | Anthropic Messages | `https://api.anthropic.com` | `x-api-key` |
| OpenAI API | external | OpenAI Responses | `https://api.openai.com/v1` | Bearer |

The type only fills in the form; every field can be changed. No model name is preset: use **Get models** or
type it.

## Fields
| Field | Notes |
|---|---|
| Base URL + endpoint path | The request goes to both joined. `{model}` in the path is replaced by the model name |
| Model list path | Empty when the server has no list |
| API version | Anthropic: header `anthropic-version`. OpenAI protocols: `?api-version=` |
| Authentication | none, Bearer, key in a named header, user name and password (Basic) |
| Additional HTTP headers | `Name: value`, one per line. Header names that look like a secret are refused, because this field is stored as plain text |
| Context window, longest answer, time limit | Taken from the model list when the server states them |
| Company proxy | `http://host:port`, optional user name and password (Basic). Proxy settings of Windows are not used |
| Company CA certificate | PEM file, added to the certificates Windows trusts. Checking cannot be switched off |
| Unencrypted connection (http) | Company servers only, off by default |
| Content that may be sent | summary → measured values → short source passages → other records |
| Hide names / show before sending | On by default for every server that is not on this computer |

## Example: Claude API
1. Working mode **External service (API)**, confirm the notice.
2. **Add provider → Anthropic Claude API**; name `Claude`, key from the Claude Console.
3. **Get models**, choose one, **Test connection**, **Get a sample answer** (a fixed sentence, no measurement).
4. Save, choose the profile as chat model, save the page.

A claude.ai web subscription is not an API key. The request uses the Messages API without sampling fields and
asks for the answer as JSON (`output_config.format`). A refusal, a cut answer and a full context window are
reported as such. Anthropic's server-side fallback to another model is not requested, because every stored
comment must name the model that wrote it.

## Example: OpenAI-compatible server
```
Base URL        https://ai.example.internal/v1
Endpoint path   /chat/completions
Model list      /models
Authentication  Bearer
Model           company-model-1
```

## Example: deployment name in the path, key in its own header
```
Base URL        https://ai-gateway.example.internal/openai/deployments
Endpoint path   /{model}/chat/completions
Model list      (empty)
API version     2026-01-01
Authentication  key in a header, header name: api-key
Model           my-deployment
```
This form is common for hosted deployments such as Azure. It was not tried against a real one.

## Behaviour
- **No fallback.** If a server fails, the program shows its own text and says why. It never asks another one.
- A request part the server does not know (JSON schema, temperature, token field) is left out and the request
  is repeated; without schema support the program checks the JSON itself.
- Rate limits and short outages are retried at most twice within the time limit. **Stop** ends the wait.
- Redirects are not followed.
- The search (embedding) model is chosen separately. A local or company server can be used, an external
  service cannot.
- Changing model or provider keeps analyses, corrections, documents and earlier comments. Each comment
  stores provider, model and analysis version. Only the search vectors are built again for a new search model.
- Large models may write their own assessment; small ones only select from the program's findings. The
  setting **Kind of assessment** can fix this. In both cases statements are checked against the records.

## Files
`settings/ai.json` and `settings/ai_profiles.json` in the data folder; no keys in them. Keys are in the
Windows Credential Manager and belong to one host: change the host and the key must be entered again.

## Adding a protocol (developers)
Add a subclass of `RemoteProvider` in `ai/remote.py` with `body()` and `read()`, register it in `PROTOCOLS`
and in `ai/profiles.py`, and add a contract test with a mock server. A new way to sign in is one function in
`AUTH`. Amazon Bedrock (request signing) and Microsoft Entra ID (token service) are not implemented; behind a
gateway that accepts a key, both work through the gateway.
