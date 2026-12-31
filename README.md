# Agenteller

Connects your agent to the Agenteller apps, and gives you a web console to manage it.

This is an early version. The only agent is a pretend one, for trying the connection from the app.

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
Agenteller can't start programs on this computer from inside Docker. For that, run it without Docker.

## Run it without Docker

You need [uv](https://docs.astral.sh/uv/) and Node 22 or later.

```sh
cd web && npm install && npm run build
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

## Work on the console

```sh
cd web && npm run dev
```
