# tejorugonda-deploy

The deploy script behind [tejorugonda.com](https://tejorugonda.com).

A single Python script that bundles every HTML page, stylesheet, and asset into one Cloudflare Worker and pushes it live in about 30 seconds. No framework, no build step, no `node_modules`.

## How it works

`deploy.py` walks the site directory, packs each text file as a route and each binary file as a base64 blob, and ships the result as a single Worker via the Cloudflare API. The Worker handles routing for the main domain, subpaths (`/ledge`, `/entremigas`), and a few hostname routes for subdomains.

Hard limit: a Worker bundle can't exceed 3 MiB after base64 encoding. Past projects have hit it with screenshots; the script logs the size on every push so you see it before you ship.

## Use it

1. Drop `deploy.py` into the root of a static site.
2. Add a `.env` with `CLOUDFLARE_TOKEN=...` (the token needs `Workers Scripts: Edit` and the `Worker Routes: Edit` permissions for whatever zone you're deploying to).
3. Edit the `WORKER_NAME` and route config inside `deploy.py` to match your zone.
4. Run `python3 deploy.py`.

It's not a framework. It's one file. Read it, change what you need.

## Why

The original site started out on Cloudflare Pages, then on a small Worker per page. Every change meant Wrangler config, a build step, and a few minutes of waiting. This script replaced all of that. Push to git, run one command, live.
