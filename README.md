# smolrunner

Walk the small net in 3D: small websites, Gopher, Gemini and Nex as places in
[Luanti](https://www.luanti.org), in the spirit of the original 1995 GopherVR.
The name is a nod to the netrunners of cyberpunk.

Every menu is a place, every link is a thing standing in it, and long menus rise
around you like an amphitheatre. Your history is a trail of islands joined by
bridges, so you can simply walk back.

![The start page: links to small sites on a blue island, behind the controls for going forward, up and home](docs/screenshot-home.png)

![Inside a menu of forty-four moths: labelled documents standing in rings that rise around the middle of an orange island](docs/screenshot-inside.png)

![A Wikipedia article as an island: the controls in front, texts and links standing in rings behind them](docs/screenshot.png)

![A trail of round, terraced islands joined by bridges, seen from above: orange for one site, blue for the start page](screenshot.png)

![A longer history seen from above: orange, purple and pink islands, one colour for each site, joined by bridges](docs/screenshot-trail.png)

The text in the picture of a Wikipedia article is from
[Hurricane Frances](https://en.wikipedia.org/wiki/Hurricane_Frances),
[CC BY-SA 4.0](https://creativecommons.org/licenses/by-sa/4.0/).

With the helper, a page's pictures can stand on the island as screens:

![Two screens on a green island, showing drawings of hills at noon and a lighthouse at night](docs/screenshot-pictures.png)

Long texts open in a window for reading:

![A reading window with the headings, paragraphs, list and links of a page called The keeper's log](docs/screenshot-reading.png)

## Start

You need [Luanti](https://www.luanti.org) 5.12 or newer (a normal install or the
Flatpak), Python 3.10 or newer, and bubblewrap (`bwrap`; most Linux desktops
have it already because Flatpak uses it).

    ./smolrunner

This starts Luanti directly in the browser world. Your normal Luanti profile is
not touched: world, bookmarks and settings live in `~/.local/share/smolrunner`.

Every site has its own neon colour. The glow around it is Luanti's bloom effect;
if the game runs slowly, turn bloom off in Luanti's graphics settings.

## Controls

| Input | What it does |
|---|---|
| Click (either button) | Open a thing, also from far away. A picture becomes a screen; click it again to see it large |
| The small things at the entrance | Forward, reload, up, home, address, read as text, bookmark this page (or remove the bookmark), your bookmarks |
| The pillar in the middle of every island | Back to where you came from |
| Walk over a bridge | Behind you: back to the page you came from. Straight ahead: forward again |
| Walk into a terrace | Step up onto it, no jumping needed |
| `K` | Fly |
| `I` | The same controls anywhere, plus your history (kept between sessions in singleplayer only, never on a server; "Clear" forgets it), and a switch to show pictures without a click (off at first) |
| `/go <address>` | Open an address. Without `gopher://` or `https://`, it tries Gopher first, then the web |
| `/open <number>` | Open the thing with this number |

`/back`, `/forward`, `/up`, `/home`, `/reload`, `/read`, `/bookmark` and
`/bookmarks` also work.

## What it can show

- Web pages (`http://`, `https://`) made of plain HTML, the kind you find on
  [Wiby](https://wiby.me): text, links, pictures, frames and simple search forms.
  There is no JavaScript and no CSS, so big modern sites often show little.
  Certificates are always checked.
- Gopher menus, text, searches, HTML files, PNG, JPEG and GIF pictures.
  GIFs move; big or long ones are shown smaller, with fewer frames, or only the beginning
- Gemini pages, text, pictures, input prompts and redirects. Certificates are
  remembered on the first visit, and you are asked if one changes.
- Nex directories, text and pictures (`nex://`)
- Web pages can also be handed to your web browser. For email addresses, telnet, sound,
  other files and all other kinds of links you get the address to copy.

Gemini client certificates and downloads are not supported.

## Browse together

    ./smolrunner --server --port 30000

Others join with their own Luanti client. Players who open the same address meet
in the same place. In this mode, addresses on your local network are blocked
unless you add `--allow-private`.

Bookmarks are stored on the server, so its host can read them. The game says so when
you add one. The history is not stored there.

## Without the helper

This repository is also a normal Luanti game. Install it from ContentDB, or clone it
into the `games` folder of your Luanti profile; the folder must be called `smolrunner`:

    git clone https://github.com/PrinceGarth/smolrunner.git

Started from Luanti's menu, it opens web pages only. Luanti has to allow it the network: add
`smolrunner` to the setting `secure.http_mods` ("HTTP mods"). What is missing:

- Gopher, Gemini and Nex
- pictures inside the game; they open in your web browser
- the address a page was forwarded to. Luanti does not tell it, so the game uses the
  one the page names itself, if any. Otherwise the old address is shown, and
  relative links can occasionally be wrong
- pages that are forwarded more than three times
- pages in old Chinese, Japanese and Korean encodings. Those in UTF-8 and UTF-16, and the
  usual encodings of European languages, work

On a shared server without the helper, web pages are off unless its owner turns on
`smolrunner_web_without_helper`, because the server would fetch any address a
player asks for, also from its own network.

The same applies while a helper token is set but the helper is not running: web pages
open as described here, and everything else says that the helper is missing.

The launcher always starts its own copy of the game, never an installed one.

## Helper only, for the game from ContentDB

If you installed smolrunner from ContentDB into your own Luanti, you need only the helper for Gopher,
Gemini and Nex. It does not start Luanti, so it works with any way of installing it (distribution
package, Flatpak, Snap, AppImage, your own build):

    pipx install git+https://github.com/PrinceGarth/smolrunner     # or: uv tool install git+https://github.com/PrinceGarth/smolrunner
    smolrunner-helper

It prints `Ready!` and waits. Then give the game its token once; see
[docs/README-helper.md](docs/README-helper.md), which also has a systemd service for starting it with
your session.

## How it works

Luanti mods can only make HTTP requests, so there are three parts:

- `smolrunner` starts the helper and Luanti with the right settings.
- `helper/` speaks Gopher, Gemini, Nex and HTTP and returns pages as JSON. It listens only
  on 127.0.0.1 and needs a token that is new on every start.
- `mods/`, `game.conf` and the files next to it are the Luanti game that reads HTML
  and builds the places.

## Security

The helper reads whatever strangers' servers send, so `./smolrunner` always runs it
in a bubblewrap sandbox. It sees system programs and libraries (read-only), a few
network settings from `/etc`, its own code (read-only) and
`~/.local/share/smolrunner/helper`, where it remembers certificates. It does not see
your home folder, other processes or your desktop session. If the sandbox cannot
start, smolrunner does not start either.

The sandbox does not limit the network: the helper can still connect to any
address your computer can reach. Luanti itself is only sandboxed if you use its
Flatpak. `--no-helper-sandbox` turns the helper's sandbox off and prints a warning.

## Develop

    python3 tests/test_helper.py
    python3 tests/test_sandbox.py     # cannot run inside another sandbox
    python3 tests/test_launcher.py
    python3 tests/test_cli.py
    python3 tests/test_release.py
    for t in url html web layout reader; do luajit tests/test_$t.lua; done
    python3 tests/ingame/test_two_players.py   # real server and clients; needs the Luanti Flatpak and gcc
    python3 tests/ingame/test_protocols.py     # Nex and Gemini in a real client; also needs openssl
    python3 tests/ingame/test_web.py           # web pages, with and without the helper
    python3 tools/make_textures.py path/to/Cousine-Bold.ttf   # needs Pillow

`tools/make_release.py` makes `dist/smolrunner.zip`, the package for ContentDB, from
the last commit.

## Licence

MIT, see [LICENSE](LICENSE). Code and textures were made with Claude (Anthropic)
through Claude Code. The letter pictures (`smolrunner_u*.png`) are drawn from Cousine Bold, Apache License 2.0.
See [CREDITS.md](CREDITS.md).
