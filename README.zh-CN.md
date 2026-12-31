<h1 align="center">
<picture>
  <source media="(max-width: 540px)" srcset="./.github/media/cover-small.png">
  <img width="100%" src="./.github/media/cover.png" alt="Hubery Music · HuberyYang Studio">
</picture>
</h1>

<p align="center">免登录听歌、看歌词，浏览其他专辑时保留当前播放队列。</p>

<p align="center"><a href="./README.md">English</a> · <strong>简体中文</strong>　　<strong><a href="https://music.huberyyang.site/">播放器</a></strong> · <a href="#本地试听">本地演示</a> · <a href="#工程检查">工程检查</a></p>

<p align="center"><a href="https://music.huberyyang.site/"><img alt="Login · none" src="https://img.shields.io/badge/Login-none-485366?style=flat"></a> <a href="https://music.huberyyang.site/"><img alt="Themes · 4" src="https://img.shields.io/badge/Themes-4-485366?style=flat"></a> <a href="https://music.huberyyang.site/"><img alt="Queue · local" src="https://img.shields.io/badge/Queue-local-485366?style=flat"></a> <a href="./package.json"><img alt="Node · 24.13.0" src="https://img.shields.io/badge/Node-24.13.0-485366?style=flat"></a></p>

## 浏览别的专辑时，让音乐接着播

打开[播放器](https://music.huberyyang.site/)，用播放按钮开始听一张专辑。播到第二首时，点另一张专辑的封面。列表切换了，耳边还是刚才那首。回到原专辑再点播放键，进度也会保留。

- **浏览与播放。** 封面只切换列表，另一张专辑的播放键才会重建队列。桌面上可以点歌曲小封面或双击歌曲行，手机上轻触歌曲行。
- **歌词与进度。** 从底栏打开歌词。按住进度条预览时间和歌词，松手后跳转。画廊底栏的波形会标出已播放和已缓冲的部分。
- **天气。** 小雪、小雨、晴天、晴夜由你手动选择，无需定位。明暗模式可以单独切换。

### 队列与快捷键

从搜索、歌手、专辑、收藏或最近播放中点歌，会以该列表建立队列。队列抽屉里点歌只改变当前位置。模式键在列表循环、随机、单曲循环和顺序播放之间切换。顺序播放结束后，再点播放会从原队列第一首开始。

当前浏览器会保存队列、进度、模式、音量、静音状态、收藏和最近播放。刷新后重新获取曲库，按原队列查找仍能播放的曲目，等待你点击。演示数据使用独立存储。

| 桌面按键 | 操作 |
| --- | --- |
| 空格 | 播放或暂停 |
| ← / → | 切歌，在画廊内翻专辑 |
| ↑ / ↓ | 每次调节 5% 音量 |
| `/` / Esc | 搜索或逐层返回 |

输入框、滑块和聚焦的按钮保留自身键盘行为。系统启用减少动态效果后，仍可使用相同操作。

## 本地试听

使用 Node.js 24.13.0 和 pnpm 11.15.1。演示模式无需连接曲库服务。

```sh
pnpm install --frozen-lockfile
pnpm dev --mode fixture --host 127.0.0.1 --port 46125 --strictPort
```

打开[本地演示](http://127.0.0.1:46125/)。正式构建会排除示例素材。正常模式需要本机 `qiniu-service` 支持 `MUSIC_PUBLIC_MODE=directory`。Vite 默认代理到 17836 端口，其他端口使用 `MUSIC_SERVICE_PORT` 指定。服务凭据不能写入前端。

```sh
pnpm dev --host 127.0.0.1 --port 46121 --strictPort
```

[正常模式](http://127.0.0.1:46121/)使用只读曲库，站内不提供上传和下载。代码、录音、封面和歌词的使用授权需分别确认。

## 工程检查

```sh
pnpm lint
pnpm typecheck
pnpm test
pnpm build
pnpm test:e2e
```

Playwright 在 macOS 默认用本机 Chrome，其他系统准备 Chromium 或设置 `PW_CHANNEL`。测试占用 46122 和 46123 端口。性能复测使用 Node.js 24、Chrome 和生产构建，分别运行 `node tests/perf/search.ts` 和 `node tests/perf/first-input.ts`。加 `--full` 覆盖全部曲库规模。避免同时构建或录屏，结合实际画面和播放连续性判断结果。

### 静态构建

[工作流](.github/workflows/deploy.yml)会检查每次拉取请求和推送。应用变更合入 `main` 并通过检查后自动部署。仅更新文档时跳过部署。健康检查失败时，服务器自动切回上一版。请单独核对[只读代理](deploy/music-site.conf)。构建后，可用 Python 3.11 和本机 Nginx 验证静态包和回退流程。

```sh
(cd dist && python3 -m zipfile -c ../music.zip index.html assets)
python3 -B -m unittest discover -s deploy -v
```

构建会校验安装清单和 iOS 启动图。站点没有注册 Service Worker，添加到主屏幕后访问曲库仍需联网。

---

[**HuberyYang Studio**](https://github.com/HuberyYang-Studio) · [Hubery Yang](https://github.com/Hub-yang)
