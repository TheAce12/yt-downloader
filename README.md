# YT Downloader

A small Windows app that downloads YouTube videos as MP4 (video and sound in one file) or MP3 (audio only). It's a Python and tkinter front end for [yt-dlp](https://github.com/yt-dlp/yt-dlp) and [FFmpeg](https://ffmpeg.org).

![YT Downloader](docs/screenshot.png)

## Features

- MP4 or MP3 in one click
- Spotify mode: paste a Spotify song link and get an MP3 with the album cover, title, artist and year built in. The app reads the song details from Spotify and downloads the matching audio from YouTube. It never touches Spotify's own audio.
- Mix and playlist links (`&list=...`, `&start_radio=1`) download only the linked video
- Live progress with percentage, size, speed and time left
- Cancel a download partway through
- First run installs yt-dlp and FFmpeg for you and checks each file against its published SHA-256 checksum

## Download and run

1. Open the [Releases](../../releases) page and download `YT Downloader.exe`.
2. Put it in a folder of its own, for example `Documents\YT Downloader`. Downloads are saved next to the exe.
3. Open it and press **Install tools**. This puts yt-dlp (about 23 MB) and FFmpeg (about 205 MB) in the same folder. You only do this once.
4. Paste a link, pick MP4 or MP3, and press **Download**.

For Spotify, paste a song link (`open.spotify.com/track/...`). The app switches to Spotify mode and turns green on its own. Album and playlist links aren't supported, so open the song and copy its own link.

The exe isn't code-signed, so Windows SmartScreen may say it's from an unknown publisher. Click **More info**, then **Run anyway**.

To pin it to the taskbar, open the app, right-click its taskbar icon and choose **Pin to taskbar**.

## Troubleshooting

**HTTP Error 403.** yt-dlp is out of date, because YouTube changes often. Delete `yt-dlp.exe` from the app folder and press **Install tools** again to get the latest version.

**Warning about a missing JavaScript runtime.** Newer yt-dlp versions need [Deno](https://deno.com) to see every YouTube format. Install it with:

```
winget install DenoLand.Deno
```

## Run from source

You need Python 3.10 or newer on Windows. The app uses only the standard library.

```
python yt_downloader_gui.py
```

## Build the exe

Run `build.bat`. It installs PyInstaller and writes `dist\YT Downloader.exe`.

## Credits

- [yt-dlp](https://github.com/yt-dlp/yt-dlp), downloaded from its GitHub releases
- [FFmpeg](https://ffmpeg.org) Windows builds by [BtbN](https://github.com/BtbN/FFmpeg-Builds)

Neither tool is included in this repository. The app downloads them when you press **Install tools**.

## License

MIT with the [Commons Clause](https://commonsclause.com). Anyone can use, copy, change and share this app, including content creators and companies who use it for paid work. You may not sell the app itself, or sell a product or service whose value comes mainly from it. See [LICENSE](LICENSE).

## Responsible use

Only download videos you have the right to download, and follow YouTube's Terms of Service and copyright law where you live.
