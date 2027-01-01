# Wardrowbe on a free Oracle Cloud server

Runs the whole app on one Oracle Always Free ARM server. Only devices on your own
[Tailscale](https://tailscale.com) network can reach it, and your Tailscale account signs you in, so there
is no password and no port open to the internet for the app.

## 1. Create the server

Sign up at [oracle.com/cloud/free](https://www.oracle.com/cloud/free/). Pick the home region with care: it
cannot be changed, and free servers exist only there. Then go to **Compute > Instances > Create instance**:

| Setting | Value |
|---|---|
| Image | Canonical Ubuntu 24.04 (the full image, not Minimal) |
| Shape | Ampere, `VM.Standard.A1.Flex`, 2 OCPUs, 4 GB memory |
| Network | Create a new virtual network, with a public IPv4 address |
| SSH keys | Paste your **public** key |
| Boot volume | Default size |

The shape must show **Always Free-eligible**. "Out of capacity" means that region has no free server left
right now: try another availability domain, or again later.

The free allowance is 2 OCPUs and 12 GB in total. In the ARM test the app used about 0.5 GB when idle and
1.5 GB at its peak, so 4 GB is enough. A bigger server is also more likely to be taken away: Oracle may
reclaim one when its processor, network and memory use all stay under 20% for seven days.

## 2. Install

```bash
ssh ubuntu@SERVER_ADDRESS
git clone --branch deploy/oracle https://github.com/nilpost/wardrowbe.git
cd wardrowbe
sudo deploy/oracle/setup.sh
```

Open the Tailscale link it prints. MagicDNS and HTTPS certificates must be on in the Tailscale admin
console. At the end it prints the app's address, which works on any device signed in to your Tailscale
network. Anyone you invite to that network, or share the server with, gets their own account in the app.

In the Tailscale admin console, turn off key expiry for the server, or it drops off the network when its
key expires. Do not turn on Tailscale Funnel: the app refuses those visitors anyway.

## 3. Turn on AI and online lookup

Edit `.env` on the server, set `AI_INTERNAL_ENABLED=true` and the four other `AI_` values, and run `setup.sh`
again. Photos and calendar event titles go to the service you choose, so read its data terms first.

## Update

```bash
git pull && sudo deploy/oracle/setup.sh
```

## Back up and restore

A backup runs every night at 03:30 server time into `/var/backups/wardrowbe`, and before every update. The
newest seven are kept. Each one holds your photos and the app's secrets. They are on the same server, so
copy them elsewhere as well.

To restore one into a fresh install, from the repository folder:

```bash
b=/var/backups/wardrowbe/YYYYMMDDTHHMMSSZ
sudo cp "$b/env" .env
sudo docker compose up -d postgres redis backend
sudo docker compose stop worker image-worker frontend nginx
sudo cat "$b/database.dump" | sudo docker compose exec -T postgres sh -c 'pg_restore --clean --if-exists -U "$POSTGRES_USER" -d "$POSTGRES_DB"'
sudo cat "$b/photos.tar.gz" | sudo docker compose exec -T backend tar -C /data/uploads -xzf -
sudo docker compose up -d
```

On a server where the app already started with other secrets, the database keeps its first password. Remove
its volumes first with `sudo docker compose down --volumes`, which deletes everything in the app.
