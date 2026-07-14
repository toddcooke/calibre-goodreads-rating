from calibre.gui2 import info_dialog
from calibre.gui2.actions import InterfaceAction


class GoodreadsRatingAction(InterfaceAction):

    name = 'Goodreads Average Rating'
    action_spec = ('Goodreads Rating', 'rating.png',
                   'Fetch Goodreads average ratings', None)

    def genesis(self):
        self.qaction.triggered.connect(self.show_hello)

    def show_hello(self):
        info_dialog(self.gui, 'Goodreads Rating', 'Plugin loaded OK.', show=True)
