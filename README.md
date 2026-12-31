<h1 align="center">
<picture>
  <source media="(max-width: 540px)" srcset="./.github/media/cover-small.png">
  <img width="100%" src="./.github/media/cover.png" alt="Hubery Music · HuberyYang Studio">
</picture>
</h1>

<p align="center">Browse albums, follow lyrics and keep your queue without signing in.</p>

<p align="center"><strong>English</strong> · <a href="./README.zh-CN.md">简体中文</a>　　<strong><a href="https://music.huberyyang.site/">Player</a></strong> · <a href="#local-demo">Local demo</a> · <a href="#checks">Checks</a></p>

<p align="center"><a href="https://music.huberyyang.site/"><img alt="Login · none" src="https://img.shields.io/badge/Login-none-485366?style=flat"></a> <a href="https://music.huberyyang.site/"><img alt="Themes · 4" src="https://img.shields.io/badge/Themes-4-485366?style=flat"></a> <a href="https://music.huberyyang.site/"><img alt="Queue · local" src="https://img.shields.io/badge/Queue-local-485366?style=flat"></a> <a href="./package.json"><img alt="Node · 24.13.0" src="https://img.shields.io/badge/Node-24.13.0-485366?style=flat"></a></p>

## Keep the queue while browsing

In the [player](https://music.huberyyang.site/), start an album with its play button. When the second track starts, open another album by selecting its cover. The track list changes, but playback continues. Use the first album’s play button again to keep your place.

- **Browse or play.** The cover opens the track list. A different album’s play button starts a new queue. On desktop, click a track thumbnail or double-click its row. On mobile, tap the row.
- **Lyrics and seeking.** Open lyrics from the bottom bar. Hold the timeline to preview a time and lyric, then release to seek. The gallery waveform shows played and buffered ranges.
- **Weather.** Choose snow, rain, a sunny day or a clear night. These are visual themes. The player does not need your location. Light and dark modes are separate.

### Queue and controls

Choosing a song from search, an artist, an album, favorites or recent plays queues that list. The queue drawer changes only the current position. Cycle between list repeat, shuffle, repeat one and sequential play. After the last track in sequential mode, Play starts the same queue again.

The browser stores your queue, position, mode, volume, mute setting, favorites and history. Reloading fetches the current catalog and checks for a playable track before waiting for your input. Demo data uses separate storage.

| Desktop key | Action |
| --- | --- |
| Space | Play or pause |
| ← / → | Change tracks, or browse albums in the gallery |
| ↑ / ↓ | Adjust volume by 5% |
| `/` / Esc | Search or go back one level |

Inputs, sliders and focused buttons keep their usual keyboard behavior. The player also respects reduced motion.

## Local demo

Use Node.js 24.13.0 and pnpm 11.15.1. The local fixture runs without a catalog service.

```sh
pnpm install --frozen-lockfile
pnpm dev --mode fixture --host 127.0.0.1 --port 46125 --strictPort
```

Open the [local demo](http://127.0.0.1:46125/). The production build excludes fixtures. For normal mode, start a local `qiniu-service` with `MUSIC_PUBLIC_MODE=directory`. Vite proxies to port 17836 unless you set `MUSIC_SERVICE_PORT`. Keep credentials out of the frontend.

```sh
pnpm dev --host 127.0.0.1 --port 46121 --strictPort
```

[Normal mode](http://127.0.0.1:46121/) uses a read-only catalog. The player has no upload or download feature. Check rights separately for the code, recordings, artwork and lyrics.

## Checks

```sh
pnpm lint
pnpm typecheck
pnpm test
pnpm build
pnpm test:e2e
```

Playwright uses local Chrome on macOS. Install Chromium elsewhere or set `PW_CHANNEL`. Tests reserve ports 46122 and 46123. For a separate performance run, use Node.js 24, Chrome and a production build. Run `node tests/perf/search.ts` and `node tests/perf/first-input.ts` separately. Add `--full` for the full catalog matrix. Avoid competing builds and screen recordings. Review the frames and playback continuity before judging the result.

### Static build

The [workflow](.github/workflows/deploy.yml) checks every pull request and push. Application changes on `main` deploy automatically after the checks pass. Documentation updates skip deployment. If a health check fails, the server switches back to the previous release. Review the [read-only proxy](deploy/music-site.conf) separately. After building, use Python 3.11 and Nginx to test the package and rollback locally.

```sh
(cd dist && python3 -m zipfile -c ../music.zip index.html assets)
python3 -B -m unittest discover -s deploy -v
```

The build checks the manifest and iOS launch images. Installation does not provide offline access to the catalog. The site registers no service worker.

---

[**HuberyYang Studio**](https://github.com/HuberyYang-Studio) · [Hubery Yang](https://github.com/Hub-yang)
