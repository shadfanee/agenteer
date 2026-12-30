# App ⇄ adapter protocol

Version 1. The app talks only to the adapter. The adapter talks to the agent.

```
iPhone / Mac app  ⇄  encrypted WebSocket  ⇄  adapter  ⇄  agent
```

**The adapter is the source of truth.** It stores every chat until the user deletes it. A device keeps a copy of some of it, and the adapter's version always wins.

## Setting up the adapter

This happens once, on the computer. The first time it starts, the adapter:

1. makes its own certificate, valid for 20 years. If it's lost, every device has to be set up again.
2. asks for the address devices will use, such as `home.example.net:8443`.
3. asks for a password, and suggests a strong random one. Skipping this turns password login off.

## Adding a device

This happens once per device, in one of two ways. Both end the same: the adapter knows the device's key, and the app knows the adapter's fingerprint. The invite or password isn't needed again.

The **fingerprint** is the SHA-256 hash of the adapter's certificate (DER).

### With an invite

1. On the computer, the user asks the adapter to add a device. It shows a token, as a QR code and as text.
2. In the app, the user scans the code or pastes the text. There is nothing else to enter.

The token is this JSON, encoded as base64url:

```json
{"version": 1, "agent": "Atlas", "address": "home.example.net:8443", "invite": "<32 random bytes>", "fingerprint": "<fingerprint>"}
```

An invite adds one device and expires after 10 minutes. The adapter stores only its SHA-256 hash.

### With the password

1. In the app, the user enters the address and the password.
2. The app connects, reads the certificate, disconnects, and shows a code: the first 80 bits of the fingerprint in base32, such as `7KQ2-M5XF-4TRB-W3HN`.
3. The user compares it with the code the adapter shows on the computer, and confirms. Only then does the app connect again and send the password.

The password:

- has at least 12 characters, and isn't a common password or the agent's name. Symbols and capitals aren't required, because length matters more.
- is stored only as a salted scrypt hash.
- is never stored by the app.
- can be changed or turned off on the computer. Devices already added stay added.

After 50 wrong passwords in a day, from anywhere, password login turns off until the user turns it on again on the computer. Devices already added aren't affected.

### Device keys

Each device makes its own P-256 key pair. The private key is made in the Secure Enclave and can't leave it. The adapter stores the public key, which is of no use to a thief. Hardware IDs aren't used, because anyone can claim to have one.

The adapter lists each device's name, when it was added and when it last connected. Removing a device deletes its public key and disconnects it at once.

## Connecting

1. The app opens a `wss://` connection. It accepts the certificate only if it matches the fingerprint. If not, it disconnects before sending anything.
2. The adapter sends `challenge`, and the app answers with `login`.
3. Each side sends `hello`.

Until the login succeeds, the adapter sends nothing but the challenge or a `login_failed` error, and closes the connection after 10 seconds. After 10 failed logins from one address, it refuses that address for 10 minutes.

This is the same over port forwarding, Tailscale, WireGuard and a home network. Every connection uses TLS 1.3. Older versions and unencrypted connections are refused. In the app this needs Apple's Network framework: URLSession refuses the adapter's certificate when the address is a public name.

### `challenge` (adapter → app)

```json
{"type": "challenge", "nonce": "<32 random bytes>"}
```

A new random value for every connection, so an old login can't be replayed.

### `login` (app → adapter)

```json
{"type": "login", "public_key": "<key>", "signature": "<signature>", "invite": "<from the token>"}
```

- `signature` is an ECDSA signature (SHA-256, DER) of the text `agent-login-v1`, then the nonce, then the fingerprint, as raw bytes. Including the fingerprint stops an impostor from passing the login on.
- `public_key` is in X9.63 form. Binary values are base64url without padding.
- `invite` or `password` is sent only when adding the device. If the adapter already knows the key, it ignores them, so the app can safely try again if the connection drops while it's being added.

## Messages

- JSON objects sent as WebSocket text frames, one object per frame, up to 1 MB.
- Every message has a `type`.
- IDs are random UUID strings. The app makes `conversation_id` and the ID of the user's messages. The adapter makes the ID of replies.
- Dates are ISO 8601 in UTC, set by the adapter.

### `hello` (both ways, first after the login)

App:

```json
{"type": "hello", "version": 1, "device": "iPhone", "store_id": "<uuid>", "last_change": 42, "features": {"cancel": true}}
```

Adapter:

```json
{"type": "hello", "version": 1, "agent": "Atlas", "store_id": "<uuid>", "features": {"cancel": true}}
```

- `store_id` identifies the adapter's database. `last_change` is the last change the device knows about. A new device leaves both out.
- An optional feature is used only if both sides list it as `true`.
- If the adapter can't work with the app's version, it answers with the `unsupported_version` error and closes the connection.

After its `hello`, the adapter sends `chats`, then `status`.

## Chats

### `chats` (adapter → app)

```json
{"type": "chats", "change": 45, "complete": false, "changed": [{"conversation_id": "<uuid>", "title": "Dinner ideas", "created": "2026-12-29T18:00:00Z", "last_used": "2026-12-29T18:05:00Z", "change": 45}], "deleted": ["<uuid>"]}
```

The adapter numbers every change to a chat: a new message, a finished reply, a new title or a deletion. This message brings the device's list up to date. It's sent:

- after `hello`, with everything after the device's `last_change`
- to every connected device, whenever something changes

`complete` is `true` when it holds the whole list. The device then replaces its own list and drops its copies of chats that aren't in it. That happens for a new device, or when the `store_id` is different.

If a chat's `change` is newer than the device's copy of its messages, the device loads them again the next time the chat is opened, or at once if it's on screen.

### `history_request` (app → adapter)

```json
{"type": "history_request", "conversation_id": "<uuid>", "before": "<message uuid>", "limit": 100}
```

Asks for the messages before the given one, or the newest ones if `before` is left out. `limit` is at most 100.

### `history` (adapter → app)

```json
{"type": "history", "conversation_id": "<uuid>", "before": "<message uuid>", "change": 45, "has_more": true, "messages": [{"message_id": "<uuid>", "sender": "user", "text": "Hi", "date": "2026-12-29T18:00:00Z", "state": "done"}]}
```

The answer, oldest message first. `before` is repeated from the request. Fewer messages than asked for may be sent to keep the frame under 1 MB. A reply still being written is included with its text so far, and its next `token` continues from there.

### `rename` (app → adapter)

```json
{"type": "rename", "conversation_id": "<uuid>", "title": "Dinner this week"}
```

Answered with `chats`. If two devices rename the same chat, the last one wins.

### `delete` (app → adapter)

```json
{"type": "delete", "conversation_id": "<uuid>"}
```

Deletes the chat for good and stops a reply in progress. Answered with `chats`. Deleting a chat twice isn't an error. The adapter remembers the IDs of deleted chats so they can't come back. The agent's own memory of the chat isn't deleted.

## Talking

### `user_message` (app → adapter)

```json
{"type": "user_message", "conversation_id": "<uuid>", "message_id": "<uuid>", "text": "Hi"}
```

- If the adapter doesn't know the `conversation_id`, it creates the chat. The title is the first line of the message, up to 60 characters.
- The adapter saves the message, then sends it to every device as `message`. Only then does the app treat it as sent.
- If the app can't tell whether a message arrived, it sends it again with the same `message_id`. The adapter then answers with the saved one and starts no second reply.
- `text` can't be empty. A chat has one reply at a time.

### `message` (adapter → app)

```json
{"type": "message", "conversation_id": "<uuid>", "message": {"message_id": "<uuid>", "sender": "agent", "reply_to": "<message uuid>", "text": "", "date": "2026-12-29T18:00:01Z", "state": "writing"}}
```

A new message in a chat, from any device or from the agent. A reply starts as an empty `message` with the state `writing`.

| State | Meaning |
| --- | --- |
| `writing` | The reply is still being written |
| `done` | Complete |
| `stopped` | The user stopped it |
| `interrupted` | The adapter or the agent went away while writing |
| `failed` | Something else went wrong |

A reply that ends early keeps the text it already has.

### `token` (adapter → app)

```json
{"type": "token", "conversation_id": "<uuid>", "message_id": "<uuid>", "text": "Hello"}
```

The next piece of a reply, in order. A device ignores tokens for a message it doesn't have.

### `message_done` (adapter → app)

```json
{"type": "message_done", "conversation_id": "<uuid>", "message_id": "<uuid>", "state": "done", "reason": "Atlas took too long."}
```

The reply has ended. `reason` is present only if it didn't end with `done`, and can be shown to the user.

### `cancel` (app → adapter, optional feature: `cancel`)

```json
{"type": "cancel", "conversation_id": "<uuid>", "message_id": "<uuid>"}
```

Stops a reply. Does nothing if it has already ended.

## Status and problems

### `status` (adapter → app)

```json
{"type": "status", "agent_state": "ready"}
```

`agent_state` is `ready`, `waking`, `asleep`, `offline` or `unknown`. Sent after `hello` and whenever it changes. The app doesn't send messages while the agent is `offline`. Sending to an agent that is `asleep` wakes it.

### `error` (adapter → app)

```json
{"type": "error", "code": "busy", "message": "Atlas is still answering.", "conversation_id": "<uuid>", "message_id": "<uuid>"}
```

A request was refused, and nothing was saved or changed. `message` can be shown to the user. The IDs are present if the request had them.

| Code | Meaning |
| --- | --- |
| `login_failed` | The device isn't known, or the invite or password is wrong. The connection is closed |
| `bad_request` | The message was malformed |
| `unsupported` | The feature or message type isn't supported |
| `unsupported_version` | The two sides can't work together |
| `busy` | This chat already has a reply in progress |
| `not_found` | There is no such chat or message |
| `chat_deleted` | The chat was deleted |
| `agent_unavailable` | The agent can't be reached |
| `failed` | Anything else |

The app treats a code it doesn't know as `failed`.

### `notice` (adapter → app)

```json
{"type": "notice", "text": "Atlas asked for something this app doesn't support yet.", "conversation_id": "<uuid>"}
```

Plain text to show the user, for anything the app has no screen for. `conversation_id` is present only if it's about one chat.

## When the connection breaks

- Both sides send a WebSocket ping every 20 seconds. If nothing comes back within 10 seconds, the connection counts as broken.
- The app tries again after 1, 2, 4, 8 and 16 seconds, then every 30. It tries at once when it's opened or the network returns. After `login_failed` or a wrong fingerprint, it stops and tells the user instead.
- A reply continues on the computer while no device is connected.
- While disconnected, chats on the device can be read. Sending, renaming and deleting aren't possible, and nothing is queued for later.
- If the adapter restarts, replies that were being written become `interrupted`.

## What a device keeps

- The whole list of chats.
- The newest 100 messages of the 50 most recently opened chats. Older messages load as the user scrolls up, and aren't kept.

## Rules

1. Every saved `user_message` gets exactly one reply, and every reply ends with exactly one `message_done`.
2. Both sides ignore fields they don't know. The app ignores message types it doesn't know.
3. The adapter answers a request it doesn't support with the `unsupported` error. It never drops one silently.
4. Nothing is approved automatically. If the app can't show an approval, the action doesn't run.

## Planned

As optional features, in this order: approvals, images and files, notifications while the app is closed.
