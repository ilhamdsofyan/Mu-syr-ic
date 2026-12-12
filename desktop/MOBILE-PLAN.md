# Mobile plan (not part of v0.1.0)

v0.1.0 ships for Windows only. The interface is already phone-ready (see DESIGN.md §9: bottom tab bar, compact
player, 44px touch targets below 720px wide), but a phone build cannot download music yet.

## Why there is no mobile build yet

| Part | Desktop today | On a phone |
| --- | --- | --- |
| Download engine | Python (yt-dlp, mutagen) frozen with PyInstaller, started by Tauri as a sidecar process | Android and iOS apps cannot start a separate desktop program. The engine would have to be rebuilt to run inside the app. |
| FFmpeg | Bundled `ffmpeg.exe` (LGPL build) | Needs an Android/iOS FFmpeg library built for each CPU type. |
| Music folder | Any folder the user picks; files read through the asset protocol | Android scoped storage and iOS sandboxing: only app folders or files the user grants. |
| Distribution | NSIS installer | Google Play and the App Store do not accept apps that download YouTube audio. Android could only be installed from an APK file; iOS has no practical route. |

## Options

1. **Remote control (recommended first step).** The phone app is a player and remote: it searches and queues
   downloads on the desktop app over the home network, then plays songs streamed from it. No engine on the phone,
   so no store-policy or FFmpeg problem. Needs: a small authenticated local server in the desktop app, pairing
   (QR code), and the same React UI built with `tauri android`.
2. **Player only.** The phone plays songs copied from the desktop library (USB or a synced folder), with the
   same lyrics and queue. Simplest; no downloading on the phone.
3. **Full engine on Android.** Run yt-dlp inside the app (for example with an embedded Python runtime) plus an
   Android FFmpeg build. Most work, APK-only distribution, and it breaks whenever YouTube changes. Not recommended.

## Before starting (needs approval: these are global installs)

- Android SDK, NDK and JDK 17, then `pnpm tauri android init`.
- A signing key for the APK, kept outside the repository.
- Decide option 1, 2 or 3 above.
