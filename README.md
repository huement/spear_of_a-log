# SPEAR OF A-LOG

![Spear of a Log](./preview.png)

## COMMANDS

Run the app with the following command:

```bash
uv run python src/spear_of_a_log/app.py
```

Run `uv sync` first (and again after pulling). It installs the pinned yt-dlp plus
`yt-dlp-ejs` and `deno`, which YouTube needs to solve its JS challenges. Without them
you get `n challenge solving failed: Some formats may be missing`.

## LOGIN-ONLY YOUTUBE VIDEOS

The **Auth** / **Cookies** row on the YouTube tab handles videos that need you signed in
(age-restricted, members-only, private, "Sign in to confirm you're not a bot").

1. **Auth: pick a browser** you're signed in to YouTube with. The app reads its
   youtube.com/google.com cookies right away and shows whether you're signed in. It grabs
   them fresh again before every download, because YouTube rotates cookies.
   - Chrome/Brave/Edge with several profiles: every profile is checked and the signed-in
     one is used.
   - macOS asks for Keychain access to "Chrome Safe Storage" the first time; click
     **Always Allow**.
   - Safari needs your terminal app to have Full Disk Access.
2. **Or leave Auth on "No browser" and set Cookies** to a Netscape-format `cookies.txt`.
   Tip from yt-dlp: export it from a private/incognito window, then close that window,
   so YouTube doesn't rotate the cookies out from under you.

Grabbed cookies are saved to `.cookies/` (git-ignored).

### NOTES

- This uses `uv` to manage the virtual environment and dependencies.
- I will expand this readme later.
