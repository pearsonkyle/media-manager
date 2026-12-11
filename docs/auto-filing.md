# Auto-filing

What happens after a download finishes.

1. **Junk is skipped up front.** Once a torrent's file list arrives, everything but video and subtitles (samples,
   .nfo, images, ad clips) is set to "don't download". `[pipeline] skip_junk_files = false` turns this off.
2. **Wait until it's settled.** qBittorrent has let go of the files and they've been unchanged for 10 s.
3. **Identify.** Your request wins. Otherwise the file name, confirmed by TMDB (movies) or TVmaze (shows). An LLM
   may propose a title, but it must be confirmed the same way.
4. **File** into Plex's layout, renaming in place (same drive):
   - `Movies/Title (Year)/Title (Year).ext`
   - `TV Shows/Show (Year)/Season 01/Show (Year) - S01E02 - Title.ext` (specials in `Season 00`)
   - subtitles alongside (`.en.srt`), extras in Plex's folder names, RAR/7z sets extracted and verified first.
5. **Or send it to Review** when anything is uncertain: unconfirmed title, a name collision, a copy you already have,
   or a download without a category. Review lets you fix the title, compare quality and choose what to keep.

Rules: only the download's own files are touched; nothing qBittorrent still lists is moved; every action goes to a
journal, and **Undo** moves files back (deleted junk can't be restored).
