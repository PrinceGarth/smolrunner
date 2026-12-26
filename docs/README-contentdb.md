# smolrunner

![Pages as islands, joined by bridges](screenshot.png)

Visit small websites as places. Every page is an island, every link is a thing standing on it, and your history is a trail of islands joined by bridges.

smolrunner reads the text, links, pictures' names and simple search forms of plain HTML pages, the kind that people still make by hand. It runs no JavaScript, so big modern sites often show little.

## Before you start: allow the network

The game has to fetch pages, and Luanti only lets it do so if you agree:

1. Open Luanti's settings and turn on "Show advanced settings".
2. Search for "http" and add `smolrunner` to "HTTP mods" (the setting `secure.http_mods`).
3. Start the game again.

Leave mod security on. The game does not need it turned off.

## Gopher, Gemini and Nex: the helper

This package opens web pages (`http://` and `https://`). Gopher, Gemini and Nex, and pictures inside the game, need a small separate program, the [smolrunner helper](https://github.com/PrinceGarth/smolrunner/blob/main/docs/README-helper.md). It is not part of this package. You need Python 3.10 or newer, then:

1. Install it with `pipx install git+https://github.com/PrinceGarth/smolrunner` (or `uv tool install git+https://github.com/PrinceGarth/smolrunner`).
2. Start it with `smolrunner-helper` and leave it running while you play.
3. Run `smolrunner-helper --show-token`, and paste the result into the game's setting "Helper token" (search for "smolrunner" in Luanti's settings).
4. Start the game again.

## Privacy

Your computer contacts the sites you open directly, as a web browser would, so they see your IP address. On a server it is the server that does so. There, web pages are off unless the owner runs the helper or turns on `smolrunner_web_without_helper`. Bookmarks are stored on the server too, so its owner can read them. The history is not.

## Controls

Click a thing to open it, also from far away. The small things at the entrance go forward, up and home, load the page again, let you type an address, read the page as text, and keep bookmarks. The pillar in the middle leads back. `K` flies, and `I` shows the same controls anywhere. `/go <address>` opens an address.

## Licence

MIT, see `LICENSE`. The letter pictures are drawn from Cousine Bold, Apache License 2.0.
The code and the other textures were made with Claude (Anthropic) through Claude Code.
See `CREDITS.md`.
