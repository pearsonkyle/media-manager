# Auto-filing

What happens after a download finishes.

1. **Only media is downloaded.** A torrent added here pauses once its file list arrives. Everything but video and
   subtitles (programs, archives, .nfo, images, samples, ad clips) is set to "don't download", then it starts. With no
   video in it, it stays paused. This needs the dashboard running. Torrents you add in qBittorrent itself get the same
   filter within seconds if they save into the media folders; others are left alone. The names
   can lie, so before filing, each file's bytes must match a known video or subtitle format (`app/sniff.py`). One that
   doesn't is never filed; the download goes to Review and says what the file really is.
   The same goes for WMVs that can open web pages or use DRM, and subtitles with web code or a script pasted in. The
   whole file is also searched for hidden programs, archives and attachments, and for data left over after the video
   ends (`app/checker/embedded.py`), 1 to 2 minutes for a 7 GB film. A damaged video can be stopped by this too.
   **Check a file** is the same rules in JavaScript (`frontend/src/check/`, from
   [magika-safety](https://huggingface.co/pearsonkyle/magika-safety)); `tests/test_sniff.py` keeps the two in step.
   Files are also checked for signs of malware: a disguised name such as `film.srt.exe`, or text that runs hidden
   commands. These are warning signs, not virus signatures.
   Both copies are pinned in `checker.lock.json`. `python scripts/update_checker.py` fetches the newest version, and
   `--check` only says whether there is one. The app never downloads them while running.
2. **Wait until it's settled.** qBittorrent has let go of the files and they've been unchanged for 10 s.
3. **Identify.** Your request wins. Otherwise the file name, confirmed by TMDB (movies) or TVmaze (shows). An LLM
   may propose a title, but it must be confirmed the same way.
4. **File** into Plex's layout, renaming in place (same drive):
   - `Movies/Title (Year)/Title (Year).ext`
   - `TV Shows/Show (Year)/Season 01/Show (Year) - S01E02 - Title.ext` (specials in `Season 00`)
   - subtitles alongside (`.en.srt`), extras in Plex's folder names, RAR/7z sets extracted and verified first.
   Just before that, a few frames from the start, middle and end of each video are played in a sandbox with no network
   and no other files (`app/playtest.py`). It needs bubblewrap (`apt install bubblewrap`); without it, this is skipped.
5. **Or send it to Review** when anything is uncertain: unconfirmed title, a name collision, a copy you already have,
   a download without a category, or a video that doesn't play. Review lets you fix the title, compare quality and choose what to keep.

Rules: only the download's own files are touched; nothing qBittorrent still lists is moved; every action goes to a
journal, and **Undo** moves files back (deleted junk can't be restored).
