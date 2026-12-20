# ADR 0009: One container, security headers, and what is watched

## Context

The app has to run on a free host, be safe to put on the internet, and tell its owner when
something is wrong. The free host has 512 MB of memory, no shell, and sleeps when idle.

## Decisions

**One container serves the web app and the API.** The Dockerfile builds the web app and the API
serves the built files. One address means the SameSite=Strict session cookie works without a
proxy, there is no second service to configure or pay for, and the browser never makes a
cross-site request, so no CORS rules are needed. The cost is that a web change redeploys the
API too, which is fine at this size. The image is about 1.2 GB; a running container used 315 to
370 MB, which fits with some room to spare.

**Hosting.** Render (free web service) for the container, Neon for Postgres, Qdrant Cloud for the
index, all free. The search model is downloaded while the image is built, so a cold start does
not have to fetch it. The index is filled once from the laptop (docs/deploy.md).

**The first administrator comes from two settings**, because the free plan has no shell. The
account is created only if the name does not exist and must change its password at first sign-in;
the settings are then deleted. A weak or half-set pair stops the server from starting.

**Security headers on every reply**, sent by the server itself so they cannot be forgotten at a
host setting: a Content-Security-Policy that allows scripts, styles, images, fonts and
connections from this site only (inline style attributes are the one allowance, because React and
the animation library set them), no framing, no sniffing, no referrer, and HSTS when cookies are
secure. API replies are never cached; built files are cached for a year because their names
contain a hash of their contents.

**Visitor address behind a proxy.** The login limit uses the visitor's address. Behind a proxy
that is only visible in `X-Forwarded-For`, and a visitor can write anything at the left of that
list. `PROXY_HOPS` says how many proxies add to it, and the address is read that many entries from
the right. With 0 (the default) the header is ignored.

**What is watched.**
- Every request gets an id (returned as `X-Request-ID`) and one JSON log line: method, path, status
  and time. Never the query string, body or cookies, so a password cannot reach a log.
- `/api/health` says the process is alive; `/api/ready` checks the database and the index and
  names the one that is down, but not why (the reason can contain a host name).
- Counts and timings are kept in memory and shown to administrators on the Admin screen (uptime,
  requests, server errors, question speed, memory). They restart from zero with the server.
- `/api/metrics` gives the same in the Prometheus text format for a monitoring service. It needs a
  token and does not exist without one. Routes are labelled by their pattern, not by what the
  visitor typed, so strangers cannot create endless new labels.

**The demo shortcuts are gone.** The sign-in page explains the three roles and says access is by
invitation. An administrator adds each visitor, who must choose their own password. The landing page
keeps its interactive example, which only shows what a role would see.

**Motion** is used for a few moments that explain a change: the menu marker moves to the page you
open, sources appear after an answer, sealed documents lock in the role lens, bars grow from their
baseline, a new temporary password settles into view, and dialogs pop in. People who ask their
system for less motion get none of the movement.

## Consequences

- Memory is the thing to watch: the System panel and the metrics both report it.
- Counts reset when the free plan restarts the app. For history, use the logs or a monitoring
  service; the audit log in Postgres is permanent.
- Nothing is deployed until the owner creates the three free accounts; docs/deploy.md lists the
  steps and every value that goes in.
