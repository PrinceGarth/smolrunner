# smolrunner-helper

The network helper for [smolrunner](https://github.com/PrinceGarth/smolrunner), a game for
[Luanti](https://www.luanti.org) that lets you walk through small websites. Luanti games can only
make web requests, so this small program speaks **Gopher, Gemini and Nex** for the game and
shows pictures inside it. Without it, smolrunner opens web pages only.

It needs Python 3.10 or newer and nothing else.

## Install

    pipx install git+https://github.com/PrinceGarth/smolrunner

or

    uv tool install git+https://github.com/PrinceGarth/smolrunner

To update, run `pipx upgrade smolrunner-helper` or `uv tool upgrade smolrunner-helper`.

## Run

    smolrunner-helper

It prints `Ready!` and keeps running in the background of your terminal. Leave it open while you
play, and press Ctrl+C to stop it. It listens only on 127.0.0.1 (this computer).

Where a bubblewrap (`bwrap`) is available, the helper runs inside a sandbox that sees almost nothing
but the network. If it is not, install the package `bubblewrap`, or accept the risk with `--no-sandbox`.

## Tell the game about it

Install smolrunner from ContentDB, then, once:

1. In Luanti's settings, turn on "Show advanced settings", search for "http" and add `smolrunner`
   to "HTTP mods" (`secure.http_mods`).
2. Copy the token. The helper shows it when it starts in a terminal; otherwise (for example as a
   service) run `smolrunner-helper --show-token`.
3. In the settings, search for "smolrunner" and paste it into "Helper token".
4. Start the game again and open a singleplayer world.

The token stays the same between runs. `smolrunner-helper --new-token` replaces it, which
stops anything that has the old one.

If you use another port (`--port`), set "Helper address" to `http://127.0.0.1:<port>` as well.

## Start it with your session

For Linux with systemd, save this as `~/.config/systemd/user/smolrunner-helper.service`
(change the path to what `command -v smolrunner-helper` prints):

    [Unit]
    Description=smolrunner network helper

    [Service]
    ExecStart=%h/.local/bin/smolrunner-helper
    Restart=on-failure

    [Install]
    WantedBy=default.target

then run `systemctl --user enable --now smolrunner-helper`.

## Options

| Option | Meaning |
|---|---|
| `--port N` | Port to listen on (default 7071) |
| `--show-token` | Print the token for the game, and quit |
| `--new-token` | Replace the token |
| `--block-private` | Refuse addresses on your local network |
| `--no-sandbox` | Run with all your permissions (not recommended) |
| `--data DIR` | Where the token and remembered certificates are kept (default `~/.local/share/smolrunner`) |

## Licence

MIT.
