# rex

A [Rex](https://www.superlogical.com/rex) terminal session server on Debian, for running as a
single pod with a persistent home directory.

- Rex comes from Superlogical's signed apt repository, `stable` channel. `rex.asc` is their
  package signing key; its signing subkey expires 2028-09-17 and needs refreshing from
  `https://pkgs.superlogical.com/rex/keys/rex.asc` before then.
- Runs as the non-root `rex` account (uid 1000), whose shell is Zsh. Mount a volume on
  `/home/rex`: it holds the session state, the embedded Tailscale identity under
  `~/.local/state/rex`, and anything installed from a terminal.
- The default command joins the tailnet with Rex's embedded Tailscale node. The first start
  prints a sign-in link in `rex server status`.
- Works with a read-only root filesystem when `/tmp` and the runtime directory
  (`REX_RUNTIME_DIR`) are writable.

Image: `ghcr.io/lukeevanstech/rex`

## Who can connect

With `--tailscale`, Rex serves `https://rex.<tailnet>.ts.net` (port 443) on the tailnet. It also
listens on a Unix socket inside the container.

By default Rex lets in only the Tailscale user who owns the node: the one who signed it in. Whoever
connects can do anything the server can, so they get terminals as the `rex` account (uid 1000) with
the files in `/home/rex`. Rex has no login of its own and relies on the Tailscale identity; see
[Who Can Connect](https://www.superlogical.com/rex/docs/linux/remote-access#who-can-connect) in its
documentation. A list of allowed users for this mode is not documented by Rex.

A node with a tag has no owner, so Rex lets nobody in until `--tailscale-allow-tailnet-members` is
set. With that option, the tailnet's access rules alone decide who connects. To let one user reach
a tagged node, first add this to the tailnet policy file, with your own user and tag in place of
the placeholders `alice@example.com` and `tag:rex`:

```json
{
  "tagOwners": {
    "tag:rex": ["alice@example.com"]
  },
  "grants": [
    {
      "src": ["alice@example.com"],
      "dst": ["tag:rex"],
      "ip": ["tcp:443"]
    }
  ]
}
```

[Grants](https://tailscale.com/docs/reference/syntax/grants) add up, so check that no broader rule,
such as one that allows everything, also covers the node. Then replace the default command with:

```bash
/usr/bin/rex server run --state-dir /home/rex/.local/state/rex --tailscale \
  --tailscale-advertise-tag tag:rex --tailscale-allow-tailnet-members
```

Rex applies the tag only when the node first joins the tailnet.
