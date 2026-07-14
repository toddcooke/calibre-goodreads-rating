from functools import partial

from qt.core import QMenu

from calibre.gui2 import Dispatcher, error_dialog, info_dialog, question_dialog
from calibre.gui2.actions import InterfaceAction
from calibre.gui2.threaded_jobs import ThreadedJob

from calibre_plugins.goodreads_rating.worker import (
    MAX_CONSECUTIVE_FAILURES, fetch_ratings_job,
)

COLUMN = '#goodreads_rating'


class GoodreadsRatingAction(InterfaceAction):

    name = 'Goodreads Average Rating'
    action_spec = ('Goodreads Rating', 'rating.png',
                   'Fetch Goodreads average ratings into the %s column' % COLUMN, None)

    def genesis(self):
        self.menu = QMenu(self.gui)
        self.create_menu_action(
            self.menu, 'goodreads-rating-update-selected', 'Update selected books',
            icon='rating.png', triggered=self.update_selected)
        self.create_menu_action(
            self.menu, 'goodreads-rating-update-all', 'Update all books',
            icon='rating.png', triggered=self.update_all)
        self.qaction.setMenu(self.menu)
        self.qaction.triggered.connect(self.update_selected)

    # ---- entry points ----------------------------------------------------

    def update_selected(self):
        book_ids = self.gui.library_view.get_selected_ids()
        if not book_ids:
            info_dialog(self.gui, 'No books selected',
                        'Select one or more books first, or use "Update all books" '
                        'from this button\'s menu.', show=True)
            return
        self.start_update(book_ids)

    def update_all(self):
        db = self.gui.current_db.new_api
        self.start_update(sorted(db.all_book_ids()))

    # ---- column ----------------------------------------------------------

    def ensure_column(self):
        """True if the rating column exists. Otherwise offer to create it and return False
        (creation requires a calibre restart, so fetching never proceeds in that session)."""
        db = self.gui.current_db.new_api
        if COLUMN in db.fields:
            return True
        if not question_dialog(
                self.gui, 'Create Goodreads rating column?',
                'The column %s does not exist yet. Create it now? '
                'Calibre must be restarted afterwards, then run the update again.' % COLUMN):
            return False
        from calibre.gui2.preferences.create_custom_column import CreateNewCustomColumn
        creator = CreateNewCustomColumn(self.gui)
        result, msg = creator.create_column(
            COLUMN, 'Goodreads Rating', 'float', False,
            display={'number_format': '{:.2f}', 'decimals': 2})
        if result == CreateNewCustomColumn.Result.COLUMN_ADDED:
            info_dialog(self.gui, 'Column created',
                        'The %s column was created. Restart calibre, then run '
                        'the update again.' % COLUMN, show=True)
        elif result == CreateNewCustomColumn.Result.MUST_RESTART:
            info_dialog(self.gui, 'Restart required',
                        'Calibre is already waiting for a restart. Restart calibre, '
                        'then try again.', show=True)
        elif result != CreateNewCustomColumn.Result.CANCELED:
            error_dialog(self.gui, 'Could not create column', str(msg), show=True)
        return False

    # ---- job -------------------------------------------------------------

    def start_update(self, book_ids):
        if not self.ensure_column():
            return
        db = self.gui.current_db.new_api
        books = []
        for book_id in book_ids:
            identifiers = db.field_for('identifiers', book_id) or {}
            books.append({
                'book_id': book_id,
                'title': db.field_for('title', book_id) or 'Unknown',
                'goodreads_id': identifiers.get('goodreads'),
                'isbn': identifiers.get('isbn'),
                'authors': list(db.field_for('authors', book_id) or ()),
            })
        job = ThreadedJob(
            'goodreads_rating',
            'Fetching Goodreads ratings for %d book(s)' % len(books),
            fetch_ratings_job, (books,), {},
            Dispatcher(partial(self.job_done, db)))
        self.gui.job_manager.run_threaded_job(job)
        self.gui.status_bar.show_message(
            'Fetching Goodreads ratings for %d book(s)' % len(books), 3000)

    def job_done(self, db, job):
        if job.failed:
            self.gui.job_exception(job, dialog_title='Failed to fetch Goodreads ratings')
            return
        if self.gui.current_db.new_api is not db:
            info_dialog(self.gui, 'Library changed',
                        'The calibre library changed while Goodreads ratings were '
                        'being fetched. The results were discarded - run the '
                        'update again in the right library.', show=True)
            return
        result = job.result

        changed = set()
        if result['ratings']:
            changed |= db.set_field(COLUMN, result['ratings'])
        if result['new_identifiers']:
            merged = {}
            for book_id, gr_id in result['new_identifiers'].items():
                identifiers = dict(db.field_for('identifiers', book_id) or {})
                identifiers['goodreads'] = gr_id
                merged[book_id] = identifiers
            changed |= db.set_field('identifiers', merged)
        if changed:
            self.gui.iactions['Edit Metadata'].refresh_gui(list(changed), covers_changed=False)

        self.show_summary(result)

    # ---- reporting ---------------------------------------------------------

    def show_summary(self, result):
        parts = ['Updated %d book(s).' % len(result['ratings'])]
        if result['skipped']:
            parts.append('Skipped %d (no title).' % len(result['skipped']))
        if result['unmatched']:
            parts.append('No confident Goodreads match for %d.' % len(result['unmatched']))
        if result['failed']:
            parts.append('Failed %d.' % len(result['failed']))
        if result['not_attempted']:
            parts.append('Not attempted %d.' % len(result['not_attempted']))
        if result['stopped_reason'] == 'rate_limited':
            parts.append('Stopped early after %d consecutive failures - Goodreads may '
                         'be rate-limiting you. Try again later.' % MAX_CONSECUTIVE_FAILURES)

        details = []
        details.extend('Skipped: %s' % title for _id, title in result['skipped'])
        details.extend('No match: %s' % title for _id, title in result['unmatched'])
        details.extend('Failed: %s - %s' % (title, reason)
                       for _id, title, reason in result['failed'])
        details.extend('Not attempted: %s' % title for _id, title in result['not_attempted'])

        info_dialog(self.gui, 'Goodreads ratings',
                    '\n'.join(parts), det_msg='\n'.join(details), show=True)
