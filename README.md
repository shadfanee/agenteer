# Agenteller

Connects your agent to the Agenteller apps, and gives you a web console to manage it.

This is an early version. It has three kinds of agents:

- **On a computer:** an agent you have installed, such as Claude Code. See [Connect an agent on a computer](#connect-an-agent-on-a-computer).
- **Web address:** a model behind any server that follows OpenAI's API, such as Ollama, llama-swap or a hosted one. It
  only chats, without tools. An API key is saved unencrypted in Agenteller's private data folder, and the console never
  shows it again. Use an `https` address for anything that isn't on your own computer or network.
- **Pretend agent:** made-up answers, for trying the connection from the app.

## Run it with Docker

```sh
cp .env.example .env    # choose the ports and the address in this file
docker compose up -d
```

Then open http://localhost:8420, or the port you chose. Only this computer can open the console.
The first time, you [create the admin account](#create-the-admin-account) there.

After changing the ports or updating the code, run `docker compose up -d --build`.

`docker compose down` stops it and keeps your data. Adding `-v` deletes the data too.

An agent running on this computer is reached at `host.docker.internal` instead of `localhost`.
It also has to accept connections from Docker: one that only listens on `127.0.0.1` can't be reached from there.
Agenteller can't start programs on this computer from inside Docker. [The connector](#connect-an-agent-on-a-computer) does that.

### Use Ollama with Docker

With Docker Desktop, on a Mac or Windows, Ollama works as it is: use the address `http://host.docker.internal:11434`.

On Linux, Ollama only accepts connections from the computer itself, and a container counts as outside. Let it listen on
Docker's own network instead. Other computers can't reach that one, which matters because Ollama has no password.

1. Find the address of Docker's network. It's usually `172.17.0.1`:

   ```sh
   docker network inspect bridge --format '{{(index .IPAM.Config 0).Gateway}}'
   ```

2. Run `sudo systemctl edit ollama`, and add these lines with that address:

   ```ini
   [Unit]
   After=docker.service
   Wants=docker.service

   [Service]
   Environment="OLLAMA_HOST=172.17.0.1:11434"
   ```

3. Run `sudo systemctl restart ollama`.
4. In the console, use the address `http://host.docker.internal:11434`, and leave the API key empty.

The `ollama` command then needs the address too, such as `OLLAMA_HOST=172.17.0.1:11434 ollama list`. If the console says that
Ollama didn't answer in time, a firewall on the computer is probably blocking port 11434 for containers.

## Connect an agent on a computer

The connector is a small program that runs next to your agents. It calls Agenteller and opens an agent when you chat with it,
so that computer needs no open port. It can be the computer Agenteller runs on or another one, with Linux, a Mac or Windows 11.

1. In the console, select **Add agent**, then **Agent on your computer**. Say where the agent is, and copy the line it shows.
2. Paste the line into a terminal on that computer, or into PowerShell on Windows. It installs the connector, links the
   computer, and keeps the connector running in the background, also after a restart.
3. Back in the console, choose the agent and a folder for it to work in.

Your agent has to support the [Agent Client Protocol](https://agentclientprotocol.com) (ACP). Claude Code is the one exception:
Agenteller speaks its own language. Besides Claude Code, the connector finds Gemini CLI, Hermes, OpenClaw and OpenCode by itself.
Hermes needs its optional `acp` part, and OpenClaw's gateway has to be running. So far, only Claude Code was tried with a real
account. Codex doesn't support ACP, so it can't be used yet.

One connector is enough for all agents on a computer, and they can work at the same time.

What to know:

- **It opens a new one.** It has your agent's settings, memory and sign-in, but it's not the one open in your terminal.
- **It's only open while you use it.** After a while without a reply it's closed, and your next message opens it again. On the
  agent's page you choose when, or never, and how many chats stay open. Claude Code also stays open while it has something
  running in the background, unless you turn that off. Closing another agent can stop what it runs in the background.
- **It can do what you can do on that computer.** The folder is where it starts, not a limit.
- **Nothing is approved for you.** The app can't show approvals yet, so Agenteller refuses them. What your agent's
  own settings already allow still runs. Claude Code and Gemini CLI are always switched to the mode that asks. Check this
  yourself for other agents.
- From another computer, set Agenteller's address in **Settings** first, so that the connector can find it.

Agenteller decides everything else, but not which programs may run: it can only open agents from the connector's own list. To
add one that speaks the [Agent Client Protocol](https://agentclientprotocol.com), run its command after a name for it:

```sh
agenteller-connector add "Atlas" atlas --acp
```

Other commands are `status`, `start`, `stop`, `remove`, `unlink` and `uninstall`. To update the connector, paste a new line.

### What the line installs

The line has the fingerprint of your server's key. `curl` only accepts what comes from that server, and the server only gives
out the connector while a code is waiting to be used. The [script](server/src/agenteller/install) needs no administrator. It
puts everything into one folder, `~/.local/share/agenteller-connector` or `%LOCALAPPDATA%\agenteller-connector`:

- the connector, from your own server
- its own Python, from the makers of [uv](https://docs.astral.sh/uv/), and the connector's packages from PyPI, all checked
  against known checksums

Removing the computer in the console uninstalls all of it. If the computer is off, that happens when it connects the next time.
`agenteller-connector uninstall` does the same from there. To install the connector by yourself instead, run
`uv tool install ./connector` in this repository's folder, and then `agenteller-connector link` with the code at the end of
the line.

How the connector and the server talk is described in [docs/connector.md](docs/connector.md).

## Run it without Docker

You need [uv](https://docs.astral.sh/uv/) and Node 22 or later. The second line builds the connector that the console gives out.

```sh
cd web && npm install && npm run build
cd ../connector && uv build --wheel && uv export --locked --no-dev --no-emit-project -o dist/requirements.txt
cd ../server && uv run agenteller
```

The first run asks which ports to use and saves your choice. `uv run agenteller setup` changes it, and
`uv run agenteller --port 9000` uses another port once.

## Create the admin account

You do this once, after starting Agenteller for the first time or updating from a version without a login.

1. Get the setup code. With Docker, run this in the `agenteller` folder:

   ```sh
   docker compose logs agenteller
   ```

   Without Docker, it's in the terminal where Agenteller is running. It looks like this:

   ```
   +-----------------------------+
   |                             |
   |   XXXXX-XXXXX-XXXXX-XXXXX   |
   |                             |
   +-----------------------------+
   ```

   If there are several, use the last one: every start makes a new code until there is an account.
2. Open http://localhost:8420, or the port you chose, and paste the code.
3. Keep the username `admin` or type another one.
4. Choose a password with at least 12 characters, type it twice and select **Create account**.

You're signed in now, and the code can't be used again. You stay signed in for up to 7 days, or until the console hasn't
been open for 12 hours. After that, sign in with your username and password.

### If you forget the password, or want to change it

This removes the admin account, signs everyone out and shows a new setup code. Agents, devices and chats stay as they are.

```sh
docker compose exec agenteller agenteller reset-login    # with Docker, in the agenteller folder
uv run agenteller reset-login                            # without Docker, in the server folder
```

Then create the account again with the new code, starting at step 2. Without Docker, if Agenteller wasn't running, start it
first and use the code it shows then.

## Reach it from the internet

[Tailscale](https://tailscale.com) or WireGuard is the safest way: strangers then can't reach Agenteller at all. If that's not
an option, such as on a rented server (VPS), devices can also connect directly.

1. Set `AGENTELLER_ADDRESS` in `.env` to the server's public name or IPv4 address with the device port, such as
   `agents.example.net:8443`, and run `docker compose up -d --build`.
2. Open only the device port, 8443, in the firewall or the router. **Never open the console's port, 8420.** It has no
   encryption of its own.
3. If Agenteller is on another computer, open its console through SSH. Run this on your own computer, then open
   http://localhost:8420:

   ```sh
   ssh -L 8420:localhost:8420 you@agents.example.net
   ```

4. In the console, go to **Security** and turn off agent passwords, so that devices are only added with a QR code.
5. Update regularly, which also updates what Agenteller is built on:

   ```sh
   git pull && docker compose build --pull && docker compose up -d
   ```

Agenteller limits how many connections strangers can open and how often they can guess. That can't stop an attack that is
larger than the server's internet connection. Many VPS providers filter those, so choose one that does.

Docker's ports can bypass firewalls such as `ufw`. Use the provider's firewall to be sure.

## Work on the console

```sh
cd web && npm run dev
```
