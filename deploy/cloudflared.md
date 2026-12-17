# Run the beta from your own PC for free (Cloudflare Tunnel)

Good for a first handful of testers. Results only come back while your PC is on.

1. Install Docker Desktop, then from the repo folder:
   `docker build -t allnet .`
   `docker run -d --name allnet -p 8000:8000 -v allnet-data:/data -e SECRET_KEY=<openssl rand -hex 32> -e MAX_UPLOAD_MB=100 -e TRUST_PROXY_HEADERS=true allnet`
2. Install `cloudflared` and run `cloudflared tunnel --url http://localhost:8000`.
   It prints a free `https://<random>.trycloudflare.com` address. Send that to testers.
3. Cloudflare's free plan rejects uploads over 100 MB, hence `MAX_UPLOAD_MB=100`
   (about 2 to 4 minutes of 1080p phone video).

The quick-tunnel address changes every time you restart it. For a fixed address,
create a named tunnel on a free Cloudflare account with a domain you own.
