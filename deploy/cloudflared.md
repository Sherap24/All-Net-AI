# Run the beta from your own PC for free (Cloudflare Tunnel)

Good for a first handful of testers. Results only come back while your PC is on.

1. Install Docker Desktop and `cloudflared`. From the repo folder run
   `docker build -t allnet .`
2. Start the tunnel first, because the app needs to know its address:
   `cloudflared tunnel --url http://127.0.0.1:8000`
   It prints a free `https://<random>.trycloudflare.com` address. Leave it running.
   (It answers with an error page until step 3 is done.)
3. In a second terminal start the app with that address (one line):
   `docker run -d --name allnet -p 127.0.0.1:8000:8000 -v allnet-data:/data -e SECRET_KEY=<openssl rand -hex 32> -e PUBLIC_BASE_URL=https://<random>.trycloudflare.com -e MAX_UPLOAD_MB=100 -e TRUST_PROXY_HEADERS=true allnet`
4. Open the `https://` address on your phone and sign up. Then send it to testers.

Why these settings:

* `PUBLIC_BASE_URL` is the address in the links to pictures and clips. The tunnel
  talks plain HTTP to the app, so without this setting the links start with
  `http://` and phones refuse to load them.
* `-p 127.0.0.1:8000:8000` makes the tunnel the only way in. That is what makes
  `TRUST_PROXY_HEADERS=true` safe: it reads the visitor's address from the
  `CF-Connecting-IP` header for the rate limits, and anyone who can reach port
  8000 directly could fake that header. It is off by default. Do not set it
  if you publish the port to your network, and leave `FORWARDED_ALLOW_IPS` unset.
* Cloudflare's free plan rejects uploads over 100 MB, hence `MAX_UPLOAD_MB=100`
  (about 2 to 4 minutes of 1080p phone video).
* Keep the same `SECRET_KEY` every time. A new one signs everybody out.

The quick-tunnel address changes every time you restart `cloudflared`. Then run
`docker rm -f allnet` and repeat step 3 with the new address (accounts and sessions
are kept in the `allnet-data` volume), and send testers the new address.
For a fixed address, create a named tunnel on a free Cloudflare account with a
domain you own and use `PUBLIC_BASE_URL=https://<your name>` once.
