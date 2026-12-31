# Agenteller

Connects your agent to the Agenteller apps, and gives you a web console to manage it.

This is an early version. The only agent is a pretend one, for trying the connection from the app, and the
console's sign-in doesn't check the password yet.

## Run it with Docker

```sh
cp .env.example .env    # choose the ports and the address in this file
docker compose up -d
```

Then open http://localhost:8420, or the port you chose. Only this computer can open the console.
After changing the ports or updating the code, run `docker compose up -d --build`.

`docker compose down` stops it and keeps your data. Adding `-v` deletes the data too.

An agent running on this computer is reached at `host.docker.internal` instead of `localhost`.
Agenteller can't start programs on this computer from inside Docker. For that, run it without Docker.

## Run it without Docker

You need [uv](https://docs.astral.sh/uv/) and Node 22 or later.

```sh
cd web && npm install && npm run build
cd ../server && uv run agenteller
```

The first run asks which ports to use and saves your choice. `uv run agenteller setup` changes it, and
`uv run agenteller --port 9000` uses another port once.

## Work on the console

```sh
cd web && npm run dev
```
