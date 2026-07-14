# MobileRead forum post (for the calibre plugin index)

Post a **new thread** in the calibre Plugins forum:
<https://www.mobileread.com/forums/forumdisplay.php?f=237>

- **Thread title:** `[GUI Plugin] Goodreads Average Rating`
- **Attachment:** `goodreads-average-rating-1.2.0.zip` (repo root, or download
  from <https://github.com/toddcooke/calibre-goodreads-rating/releases/tag/v1.2.0>)
- The official plugin index (Preferences → Plugins → Get new plugins) is
  built from the **first post's attachment** in these threads. Future
  updates: edit the first post, bump the version history, replace the
  attachment.

Post body (vBulletin BBCode — paste as-is):

---

Goodreads Average Rating fetches the Goodreads community average rating (e.g. 4.23) for your books into a custom numeric column, on demand.

[B]Main Features:[/B]
[LIST]
[*]Adds a toolbar button: update selected books or all books
[*]Stores the exact average (two decimals) in a #goodreads_rating column, created for you on first run
[*]Matches books by their goodreads identifier, falling back to ISBN, falling back to a title/author search with a confidence gate (books that cannot be matched confidently are reported, never guessed)
[*]ISBNs unknown to Goodreads automatically fall through to the title/author search
[*]Successful ISBN/search matches write the goodreads identifier back to the book, so future updates are direct lookups
[*]Runs as a background job (cancellable), throttled to ~1 request/second, with an early stop if Goodreads appears to be rate-limiting you
[/LIST]

[B]Requirements:[/B] calibre 5.35 or later. No Goodreads account or API key needed.

[B]Installation:[/B] Download the attached zip and install via Preferences -> Plugins -> Load plugin from file, then restart calibre. If the button does not appear, add it via Preferences -> Toolbars & menus -> The main toolbar.

[B]Source code:[/B] https://github.com/toddcooke/calibre-goodreads-rating (GPL v3)

[B]Version History:[/B]
[B]Version 1.2.0[/B] - 14 Jul 2026
ISBNs that Goodreads doesn't know now fall through to the title/author search.
[B]Version 1.1.0[/B] - 14 Jul 2026
Books with no goodreads id or ISBN are resolved via a title/author search with a confidence gate.
[B]Version 1.0.0[/B] - 14 Jul 2026
Initial release: goodreads id / ISBN matching, background job, summary report.
