# App ⇄ adapter protocol

Version 1. The app talks only to the adapter. The adapter talks to the agent.

```
iPhone / Mac app  ⇄  encrypted WebSocket  ⇄  adapter  ⇄  agent
```

**The adapter is the source of truth.** It stores every chat until the user deletes it. A device keeps a copy of some of it, and the adapter's version always wins.

**An adapter can have several agents.** To a device each one is separate: it's added by itself, has its own key and its own connection, and that connection reaches only that agent. In the rest of this document, "the agent" is the one the connection is for.

## Who decides what

| Set in the adapter, the same on every device | Set on each device, and never sent |
| --- | --- |
| The agent's `id`, name, address and photo | Its color, and whether it's the default agent |
| | Its picture: the adapter's photo, or the device's own photo or icon, which always wins |

The `id` and the address never change when the agent is renamed.

## Setting up the adapter

This happens once, on the computer. The first time it starts, the adapter:

1. makes its own certificate, valid for 20 years. If it's lost, every device has to be set up again.
2. asks for the address devices will use, such as `home.example.net:8443`.

Agents are added in the adapter's web console. That's also where an agent gets its photo and its password. Without a password, it can only be added with an invite.

## Adding a device

This happens once per agent and device, in one of two ways. Both end the same: the adapter knows the device's key, and the app knows the adapter's fingerprint. The invite or password isn't needed again.

The **fingerprint** is the SHA-256 hash of the adapter's certificate (DER).

### With an invite

1. On the computer, the user opens the agent and asks for a QR code. The adapter shows a token, as a code and as text.
2. In the app, the user scans the code or pastes the text. The app asks for a `preview` and opens the form with the name, address and photo filled in. The name and address can't be edited.
3. The user can choose their own photo or an icon instead, the color, and whether it's the default agent, then taps Save. Only then is the device added. The app keeps the agent only if that works.

The token is this JSON, encoded as base64url:

```json
{"version": 1, "id": "<agent uuid>", "metadata": {"name": "Atlas", "address": "home.example.net:8443/atlas"}, "invite": "<32 random bytes>", "fingerprint": "<fingerprint>"}
```

The address ends with the agent's own path. If the app already has an agent with this `id`, it updates that one and keeps its picture and color.

An invite adds one device to one agent and expires after 10 minutes. If it expires while the user is still choosing a picture, the app asks for a new code and keeps their choices. The adapter stores only its SHA-256 hash.

### With the password

1. In the app, the user enters the agent's address, such as `home.example.net:8443/atlas`, and its password. The name comes from the adapter.
2. The app connects and asks for a `preview`. It doesn't know the adapter's fingerprint yet, so it takes the one it sees and lets the password confirm it: both sides prove that they know the password, without sending it. See [Password proofs](#password-proofs).
3. If the adapter's proof is wrong, the app stops and warns the user. If it's right, the app keeps the fingerprint. The rest is the same as with an invite.

The password:

- has at least 12 characters, and isn't a common password or the agent's name. Symbols and capitals aren't required, because length matters more.
- is never sent, and never stored by the app.
- is stored by the adapter only as keys made from it, which can check a proof but not make one.
- works for one agent only.
- can be changed or turned off on the computer, for one agent or for all of them. Devices already added stay added.

After 50 wrong passwords for an agent in a day, from anywhere, its password login turns off until the user turns it on again on the computer. Devices already added aren't affected.

### Device keys

Each device makes a P-256 key pair for each agent. The private key is made in the Secure Enclave and can't leave it. The adapter stores the public key, which is of no use to a thief. Hardware IDs aren't used, because anyone can claim to have one.

The adapter lists each agent's devices, with their name, when it was added and when it last connected. Removing a device deletes its public key and disconnects it at once. The device isn't told why: it finds out when its next login is refused, whether that's a second later or when the app is opened the next time.

## Connecting

1. The app opens a `wss://` connection to the agent's address, including its path. It accepts the certificate only if it matches the fingerprint. If not, it disconnects before sending anything. The one exception is a `preview` with a password, where the fingerprint isn't known yet.
2. The adapter sends `challenge`, and the app answers with `login`, or with `preview` if it only wants to see the agent.
3. Each side sends `hello`.

Until the login succeeds, the adapter sends nothing but the challenge, a `preview` or a `login_failed` error, and closes the connection 10 seconds after it was opened. After 10 failed logins or previews from one address, it answers every invite and password from there with `login_failed` for 10 minutes, without checking them. Devices it already knows still get in.

To keep strangers from using it up, the adapter lets only 100 connections wait for a login at once, 10 of them from one address, and accepts 60 new ones a minute from one address. It closes any others at once. An IPv6 address counts together with the rest of its /64 network.

This is the same over port forwarding, Tailscale, WireGuard and a home network. Every connection uses TLS 1.3. Older versions and unencrypted connections are refused. In the app this needs Apple's Network framework: URLSession refuses the adapter's certificate when the address is a public name.

### `challenge` (adapter → app)

```json
{"type": "challenge", "nonce": "<32 random bytes>", "salt": "<16 bytes>"}
```

The `nonce` is new for every connection, so an old login can't be replayed. The `salt` is only for passwords. The adapter sends a made-up one if there is no such agent or it has no password, always the same for the same path.

### `login` (app → adapter)

```json
{"type": "login", "public_key": "<key>", "signature": "<signature>", "invite": "<from the token>"}
```

- `signature` is an ECDSA signature (SHA-256, DER) of the text `agent-login-v1`, then the nonce, then the fingerprint, as raw bytes. Including the fingerprint stops an impostor from passing the login on.
- `public_key` is in X9.63 form. Binary values are base64url without padding.
- `invite` or `password` is sent only when adding the device. The key, invite or password has to belong to the agent in the address. If the adapter already knows the key, it ignores them, so the app can safely try again if the connection drops while it's being added.

### `preview` (both ways, instead of `login`)

App:

```json
{"type": "preview", "invite": "<from the token>"}
```

Adapter:

```json
{"type": "preview", "agent": {"id": "<uuid>", "metadata": {"name": "Atlas", "address": "home.example.net:8443/atlas", "photo_id": "<id>"}}, "photo": "<JPEG>"}
```

- Shows the agent before the device is added. It adds nothing and doesn't use up the invite.
- The app sends an `invite` or a `password`. If it's wrong or expired, the answer is `login_failed`. A wrong password counts toward the same limits as in a login.
- `agent` is the same as in `hello`. `photo` is left out if there is none.
- With a password, the answer also has the adapter's `proof`. The app checks it before it uses anything else in the answer.
- A `login` with a password comes after a `preview`, so the app knows the fingerprint by then and needs no `proof` in return.
- The adapter closes the connection after its answer.

### Password proofs

In `preview` and `login`, `password` is this object instead of the password itself:

```json
{"nonce": "<32 random bytes from the app>", "proof": "<32 bytes>"}
```

This follows SCRAM-SHA-256 (RFC 5802 and 7677), with the certificate's fingerprint as the channel binding. `+` joins bytes.

```
slow       = PBKDF2-HMAC-SHA256(password as UTF-8 in form NFC, salt, 600000 rounds, 32 bytes)
text       = "agent-password-v1" + salt + adapter's nonce + app's nonce + fingerprint
client key = HMAC-SHA256(slow, "Client Key")
stored key = SHA256(client key)
server key = HMAC-SHA256(slow, "Server Key")

app's proof     = client key XOR HMAC-SHA256(stored key, text)
adapter's proof = HMAC-SHA256(server key, text)
```

- The app uses the fingerprint it sees on this connection, and the adapter uses its own. A proof passed on by an impostor is wrong, because the impostor has another certificate.
- The adapter keeps only the salt, the stored key and the server key. It gets the client key back from the proof, and compares its hash with the stored key.
- The number of rounds is fixed, so nobody can talk the app into a faster hash.
- An impostor can keep a proof and try passwords against it, so a password has to be hard to guess.

## Messages

- JSON objects sent as WebSocket text frames, one object per frame, up to 1 MB.
- Every message has a `type`.
- IDs are random UUID strings. The adapter accepts capitals and always sends lowercase. The app makes `conversation_id` and the ID of the user's messages. The adapter makes the ID of replies.
- Dates are ISO 8601 in UTC, in whole seconds, set by the adapter. The order of messages is the order they're sent in, not their dates.

### `hello` (both ways, first after the login)

App:

```json
{"type": "hello", "version": 1, "device": "iPhone", "store_id": "<uuid>", "last_change": 42, "features": {"cancel": true, "retry": true, "pin": true}}
```

Adapter:

```json
{"type": "hello", "version": 1, "agent": {"id": "<uuid>", "metadata": {"name": "Atlas", "address": "home.example.net:8443/atlas", "photo_id": "<id>"}}, "store_id": "<uuid>", "features": {"cancel": true, "retry": true, "pin": true}}
```

- `agent` is the agent's profile, in the same shape as in the token. `photo_id` is left out if it has no photo, and is different for every photo.

- `store_id` identifies the adapter's database. `last_change` is the last change the device knows about. A new device leaves both out.
- An optional feature is used only if both sides list it as `true`.
- If the adapter can't work with the app's version, it answers with the `unsupported_version` error and closes the connection.

After its `hello`, the adapter sends `chats`, then `status`.

## The agent's profile

### `agent` (adapter → app)

```json
{"type": "agent", "agent": {"id": "<uuid>", "metadata": {"name": "Atlas", "address": "home.example.net:8443/atlas", "photo_id": "<id>"}}}
```

The profile has changed. It's the same object as in `hello`. Its `metadata` replaces the device's completely, and nothing the user chose on the device is in it.

### `photo_request` (app → adapter)

```json
{"type": "photo_request", "photo_id": "<id>"}
```

Sent when the device doesn't have the photo with this `photo_id`.

### `photo` (adapter → app)

```json
{"type": "photo", "photo_id": "<id>", "data": "<JPEG>"}
```

The answer, or a `not_found` error if the photo has been replaced. `data` is at most 300 KB before encoding.

## Chats

### `chats` (adapter → app)

```json
{"type": "chats", "change": 45, "complete": false, "changed": [{"conversation_id": "<uuid>", "title": "Dinner ideas", "created": "2026-12-29T18:00:00Z", "last_used": "2026-12-29T18:05:00Z", "is_pinned": false, "change": 45}], "deleted": ["<uuid>"]}
```

The adapter numbers every change to a chat: a new message, a finished reply, a new title, pinning or a deletion. This message brings the device's list up to date. It's sent:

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

### `pin` (app → adapter, optional feature: `pin`)

```json
{"type": "pin", "conversation_id": "<uuid>", "is_pinned": true}
```

Keeps a chat at the top of the list on every device, or stops that. Answered with `chats`.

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
- If the app can't tell whether a message arrived, it sends it again with the same `message_id`. The adapter then answers with the saved one and starts no second reply. That answer has no `change`, so the app loads the chat again and gets the reply too.
- `text` can't be empty, and has at most 100,000 characters. A chat has one reply at a time.

### `message` (adapter → app)

```json
{"type": "message", "conversation_id": "<uuid>", "change": 46, "message": {"message_id": "<uuid>", "sender": "agent", "reply_to": "<message uuid>", "text": "", "date": "2026-12-29T18:00:01Z", "state": "writing"}}
```

A new message in a chat, from any device or from the agent. `change` is the chat's new number: a device whose copy was up to date still is, and doesn't load the chat again. A reply starts as an empty `message` with the state `writing`.

| State | Meaning |
| --- | --- |
| `writing` | The reply is still being written |
| `done` | Complete |
| `stopped` | The user stopped it |
| `interrupted` | The adapter or the agent went away while writing |
| `failed` | Something else went wrong |

A reply that ends early keeps the text it already has.

An agent's `text` is Markdown (CommonMark, plus tables). The adapter passes it on as it is, and the app shows the formatting. If an agent writes in another format, its connection to the adapter converts it. A user's `text` is plain, and shown exactly as typed.

### `token` (adapter → app)

```json
{"type": "token", "conversation_id": "<uuid>", "message_id": "<uuid>", "text": "Hello"}
```

The next piece of a reply, in order. A device ignores tokens for a message it doesn't have.

### `message_done` (adapter → app)

```json
{"type": "message_done", "conversation_id": "<uuid>", "message_id": "<uuid>", "change": 47, "state": "done", "reason": "Atlas took too long."}
```

The reply has ended. `reason` is present only if it didn't end with `done`, and can be shown to the user.

### `cancel` (app → adapter, optional feature: `cancel`)

```json
{"type": "cancel", "conversation_id": "<uuid>", "message_id": "<uuid>"}
```

Stops a reply. Does nothing if it has already ended.

### `retry` (app → adapter, optional feature: `retry`)

```json
{"type": "retry", "conversation_id": "<uuid>", "message_id": "<uuid>"}
```

Has the agent answer the same question again. `message_id` is the reply to replace, which must be the chat's last message. The adapter empties it and sends it to every device as `message`, with the same `message_id` and the state `writing`. The new reply then follows as usual. The old text is gone. A device that gets a `message` it already has replaces its copy.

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
- The app tries again after 1, 2, 4, 8 and 16 seconds, then every 30. It tries at once when it's opened or the network returns. After a wrong fingerprint, it stops and tells the user instead. After `login_failed`, this device was removed: the app deletes the agent and its chats from the device, and tells the user.
- A reply continues on the computer while no device is connected.
- While disconnected, chats on the device can be read. Sending, renaming and deleting aren't possible, and nothing is queued for later.
- If the adapter restarts, replies that were being written become `interrupted`.

## What a device keeps

- The agent's profile and photo.
- The whole list of chats.
- The newest 100 messages of the 50 most recently opened chats. Older messages load as the user scrolls up, and aren't kept.

## Rules

1. Every saved `user_message` gets exactly one reply, and every reply ends with exactly one `message_done`.
2. Both sides ignore fields they don't know. The app ignores message types it doesn't know.
3. The adapter answers a request it doesn't support with the `unsupported` error. It never drops one silently.
4. Nothing is approved automatically. If the app can't show an approval, the action doesn't run.

## Planned

As optional features, in this order: approvals, images and files, notifications while the app is closed.
