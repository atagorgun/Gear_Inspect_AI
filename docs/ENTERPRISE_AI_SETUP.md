# Company AI server: setup and administration

For IT staff and the engineer who sets up the connection. Fields are explained in
`AI_PROVIDER_CONFIGURATION.md`; the list of details to ask for is `IT_BILGI_LISTESI.md` (Turkish).
All values here are invented.

## What is needed
An **HTTP API** that speaks one of these: Anthropic Messages, OpenAI Chat Completions, OpenAI Responses or
Ollama. If the company only offers a web page with a chat, no connection is possible: ask for an API address
and a key. The program does not automate web pages, read browser sessions or search the network for servers.
It contacts only the address that was entered.

| What the company has | Connect as |
|---|---|
| Claude or another model behind a gateway with an Anthropic-style API | Company server, protocol Anthropic Messages |
| LiteLLM, vLLM, LM Studio server, llama.cpp server, many gateways | OpenAI-compatible |
| Ollama on a server | Ollama (company server) |
| Azure deployment with a key | Company server, key in header `api-key`, API version (not tried on a real one) |
| Amazon Bedrock, Microsoft Entra ID | Not directly; only through a gateway that accepts a key |
| A private REST format | Not supported; needs a small adapter (developers) |

## Setting it up
1. Settings → AI → working mode **Company server**.
2. **Add provider → Company server / gateway**. Enter name, base URL, key, model.
3. **Show advanced settings**: protocol, paths, proxy, company certificate.
4. **Test connection**, then **Get a sample answer**. Neither sends measurement data.
5. Choose what may be sent. Save, select the profile, save the page.
6. Run **Test the AI** on a synthetic analysis before real use.

## Trust boundary
An internal address does **not** prove that data stays in the company: a gateway may forward requests to an
outside provider, store them or log them. The program cannot detect this and says so. Whoever approves the
connection should know the final model provider, its region, retention, logging, and use for training.

What the program does on its side:
- sends text only, never a whole PDF, drawing, standard or page picture;
- limits the content to the chosen level; the start value is measured values without names;
- replaces known part, customer, serial, person and file names by labels. Free text can still hold details it
  does not recognise, which is why each text is shown for approval by default;
- refuses unencrypted connections unless allowed for that server, always checks certificates, follows no
  redirect, and never uses another provider instead;
- keeps keys in the Windows Credential Manager of the user, not in files, logs, exports or backups.

## Company policy file
An administrator can restrict the program with `ai_policy.json` in
`C:\ProgramData\GearInspectAI\` or next to `GearInspect.exe`. If both exist, the stricter one applies.
Give users no write permission on the file.

```json
{
  "comment": "Only the company gateway",
  "allow_internal": true,
  "allow_external": false,
  "allowed_hosts": ["ai.example.internal"],
  "max_sharing": "values",
  "require_preview": true,
  "require_anonymize": true
}
```

| Key | Meaning |
|---|---|
| `allow_external` | `false` switches external providers off completely |
| `allow_internal` | `false` switches company servers off as well |
| `allowed_hosts` | Only these hosts; empty means every host the user enters |
| `max_sharing` | Highest level: `summary`, `values`, `passages`, `records` |
| `require_preview`, `require_anonymize` | The user cannot switch these off |

A file that cannot be read, or that holds an unknown key, blocks every server; models on the same computer
keep working. The policy restricts this program. It is no replacement for network rules.

## Network
- Outgoing connection from the user's computer to the host and port of the base URL, or to the proxy.
- Proxy: HTTP CONNECT, without sign-in or with Basic. NTLM and Kerberos proxies are not supported.
- Client certificates (mutual TLS) are not supported.

## Not verified
No real company server was available. Everything above was tested with mock servers, including a mock
gateway, a proxy, a private certificate authority, a wrong key, a dropped connection and a timeout.
