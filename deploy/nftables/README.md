# nftables integration notes

The application owns the table `inet classroomctl` and rewrites it idempotently on every relevant change.

Recommended production mode:

1. Run the application on the Debian host or in a container with `CAP_NET_ADMIN`.
2. Set `FIREWALL_BACKEND=nftables`.
3. Set `FIREWALL_APPLY_ENABLED=true`.
4. Keep the rest of your firewall in separate nftables tables; a drop in `inet classroomctl` is enough to block classroom egress.
