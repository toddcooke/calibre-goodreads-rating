# Goodreads Average Rating — calibre plugin

Fetches the Goodreads community average rating (e.g. 4.23) for books in your
calibre library into a `#goodreads_rating` numeric column, on demand.

## Install

    make install    # runs: calibre-customize -b goodreads_rating

Then restart calibre. A "Goodreads Rating" star button appears in the toolbar
(if not, add it under Preferences → Toolbars & menus → The main toolbar).

## Use

1. Select books (or use the button's menu → "Update all books").
2. Click the button. On first run it offers to create the `#goodreads_rating`
   column — accept, restart calibre, run again.
3. The fetch runs as a background job (bottom-right spinner). When it
   finishes you get a summary: updated / skipped / failed.

Books are matched by their `goodreads` identifier, falling back to ISBN,
falling back to a Goodreads title/author search (a match is accepted only
when the title and an author surname line up — otherwise the book is
reported as "no confident match", never guessed). An ISBN that Goodreads doesn't know (HTTP 404) falls through to the same search. Successful ISBN and
search matches save the goodreads id back to the book. Requests are
throttled to ~1/second, so large selections take a while; the job is
cancellable (cancelling discards that run's results).

## Development

    make test     # unit tests (plain python3, no calibre needed)
    make smoke    # live end-to-end check against goodreads.com (needs network)

Design docs: `docs/superpowers/specs/`, plan: `docs/superpowers/plans/`.

## License

GPL v3, like calibre itself.
