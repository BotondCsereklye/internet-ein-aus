# nftables integration notes

The application owns the table `inet classroomctl` and rewrites it idempotently on every relevant change.

Recommended production mode:

1. Run the application on the Debian host or in a container with `CAP_NET_ADMIN`.
2. Set `FIREWALL_BACKEND=nftables`.
3. Set `FIREWALL_APPLY_ENABLED=true`.
4. If you need URL-/Pfad-Whitelisting, also set `WEBFILTER_BACKEND=squid`.
5. Keep the rest of your firewall in separate nftables tables; a drop in `inet classroomctl` is enough to block classroom egress.

With `WEBFILTER_BACKEND=squid`, the managed nftables table additionally redirects HTTP/HTTPS traffic of blocked classrooms to the local Squid ports while keeping internal CIDRs directly reachable.
