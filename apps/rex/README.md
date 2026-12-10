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
