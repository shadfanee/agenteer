# Connector ⇄ server protocol

Version 1. A connector runs on the computer an agent is on. It opens the agent and carries its messages to the server.

```
server  ⇄  encrypted WebSocket  ⇄  connector  ⇄  stdin and stdout  ⇄  agent
```

The agent speaks the [Agent Client Protocol](https://agentclientprotocol.com) (ACP). Only Claude Code
speaks its own language instead, and has a process for each chat. The connector doesn't look into the messages.

## Linking a computer

The console makes a code: this JSON, encoded as base64url.

```json
{"version": 1, "addresses": ["localhost:8443", "home.example.net:8443"], "secret": "<32 random bytes>", "fingerprint": "<SHA-256 of the server's certificate>"}
```

It links one computer and expires after 10 minutes. The server keeps only the secret's SHA-256 hash. The connector makes its
own P-256 key. The server keeps the public key, and the private one stays in a file that only the user can read.

## Installing

While a code is waiting to be used, the same port also gives out these files over HTTPS. Otherwise they don't exist.

| Path | What it is |
| --- | --- |
| `/_connector/install.sh`, `/_connector/install.ps1` | The script that the console's line runs, for Linux and Mac, and for Windows |
| `/_connector/connector.whl` | The connector |
| `/_connector/requirements.txt` | The packages it needs, with their checksums |

The console's line has the SHA-256 of the server's public key, which `curl` checks with `--pinnedpubkey`. The scripts do the same.

## Connecting

The connector tries each address in turn, at the path `/_connector` of the port that devices use. It accepts the certificate
only if it matches the fingerprint, and otherwise disconnects before sending anything. Trying an address is therefore safe,
whoever answers there. The limits for strangers are the same as for devices, and described in [protocol.md](protocol.md).

1. Server: `{"type": "challenge", "nonce": "<32 random bytes>"}`
2. Connector: `{"type": "login", "public_key": "<key>", "signature": "<signature>", "invite": "<secret>"}`. The signature is over
   the text `connector-login-v1`, the nonce and the fingerprint. A device signs another text, so neither can be used as the
   other. `invite` is only sent when linking.
3. Connector: `{"type": "hello", "version": 1, "name": "my-pc", "agents": [...]}`
4. Server: `{"type": "hello", "version": 1, "addresses": [...]}`, or `{"type": "error", "code": "login_failed"}` or
   `"unsupported_version"`, and closes.

## Messages

| From | Message | Meaning |
| --- | --- | --- |
| Connector | `agents`: `agents` | The agents on the computer have changed. Each has an `id`, a `name` and a `language`: `acp`, or `claude` for Claude Code's own. |
| Server | `addresses`: `addresses` | Where the server can be found from now on. |
| Server | `removed` | The user removed this computer. The connector uninstalls itself. It does the same if a login without a code fails, because then the computer was removed while it was away. |
| Server | `open`: `channel`, `agent`, `folder`, `session` | Open the agent with this `id`. `session` is only sent to continue an earlier session of Claude Code, and has to be a UUID. The server makes the channel's number, and never uses one twice. |
| Connector | `opened`: `channel`, `folder`, `asking_mode` | It's open. `asking_mode` is the ACP mode in which it asks before it changes something, or empty. The server switches every session to it. |
| Both | `message`: `channel`, `text`, `more` | One message from or to the agent. A long one is sent in parts of up to 200,000 characters, and `more` is `true` for all but the last. |
| Server | `close`: `channel` | End the agent and everything it started. |
| Connector | `closed`: `channel`, `reason` | It ended or couldn't be opened. The reason is for the user. |

One connector serves a whole computer, with a channel for each open agent. They work at the same time.

All agents are closed when the connection ends. The server opens them again once the connector is back.

**The server can only name an agent, never a command.** Which command belongs to it is decided on the computer: by the
connector's own list, and by the agents the user added there.
