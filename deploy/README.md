# Deploying the All Net AI beta for $0

The whole beta (API, analysis worker, SQLite database, video storage and the web
app) runs in **one container**. Testers open the web app on their phone, sign up,
record or pick a video and get results a few minutes later. No app store account
is needed for the beta.

## Hosting options (prices checked December 2026)

| Option | Cost | Fits | Notes |
|---|---|---|---|
| **Oracle Cloud Always Free, Ampere A1** | $0 | 2 ARM cores, 12 GB RAM, 200 GB disk, 10 TB/month egress | Recommended. Needs a card at signup (not charged). Oracle may reclaim Always Free VMs that stay idle (under 20% CPU, network and memory) for 7 days. Upgrading to Pay As You Go keeps resources inside the Always Free limits free; set a $1 budget alert if you do. ARM capacity is sometimes "out of capacity": retry or pick another availability domain. |
| Your own PC + Cloudflare quick tunnel | $0 | Your PC | See `cloudflared.md`. Only works while the PC is on; 100 MB upload cap. |
| Hetzner Cloud CX23 (2 vCPU x86, 4 GB) | about $6.49/month + IPv4 | Same compose file | Fallback if Oracle has no capacity. CAX11 (ARM) is about $6.99. |

Not suitable any more: Hugging Face free CPU Spaces (new free accounts can no
longer create Docker Spaces) and 512 MB free PaaS tiers (the pipeline needs about
0.5 to 1 GB per analysis).

Measured: the 14 s demo clip analyses in about 24 s on 4 x86 cores with about
520 MB peak memory. Rough estimate, not yet measured on ARM: 2 to 4 minutes of processing per minute of
1080p video on 2 ARM cores; one job runs at a time and the queue is capped.

## Oracle Always Free, step by step

1. Create an Oracle Cloud account and a VM: shape **VM.Standard.A1.Flex**, 2 OCPU,
   12 GB, image **Ubuntu 24.04**, boot volume 100 GB. Download the SSH key.
2. In the VM's subnet security list, add ingress rules for TCP 80 and 443
   (0.0.0.0/0). On the VM: `sudo iptables -I INPUT -p tcp -m multiport --dports 80,443 -j ACCEPT && sudo netfilter-persistent save`.
3. Install Docker: `curl -fsSL https://get.docker.com | sudo sh && sudo usermod -aG docker $USER` (log out and back in).
4. `git clone https://github.com/Sherap24/All-Net-AI.git && cd All-Net-AI/deploy`
5. `cp .env.example .env` and fill in:
   - `DOMAIN=<public-ip-with-dashes>.sslip.io` (free; Caddy gets HTTPS automatically)
   - `SECRET_KEY=$(openssl rand -hex 32)`, `ADMIN_TOKEN=$(openssl rand -hex 24)`
6. `docker compose up -d --build` (first build takes 10 to 15 minutes on ARM).
7. Open `https://<DOMAIN>` on your phone, sign up, run a session.
   Beta metrics: `curl -H "Authorization: Bearer $ADMIN_TOKEN" https://<DOMAIN>/api/v1/admin/stats`.

Update: `git pull && docker compose up -d --build`. Back up the `allnet-data`
volume (database, derived results, and raw videos of users who opted in to
training) with `docker run --rm -v deploy_allnet-data:/d -v $PWD:/b alpine tar czf /b/backup.tgz -C /d .`

## Protection already built in

Rate limits per user and IP (signup, login, API, events, media), daily upload and
analysis quotas, max 2 pending sessions per user, a global queue cap that returns
"server busy", max video length (10 min), streamed uploads with a size cap and
file-type check, a job timeout, cleanup of abandoned uploads, and a container
memory limit. All limits are environment variables, listed in `server/README.md`
under "Security and limits".

## Later

- Native iPhone/Android builds: `cd mobile && npx eas build` (see `mobile/README.md`).
  TestFlight needs an Apple Developer account ($99/year); Google Play internal
  testing needs a one-time $25 account. The web app avoids both for the beta.
- More users or faster results: move storage to Cloudflare R2 (10 GB free) and
  the database to Postgres (`DATABASE_URL=postgresql://...` already works), and
  run extra `python -m server.worker` containers.
