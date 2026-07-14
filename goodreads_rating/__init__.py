from calibre.customize import InterfaceActionBase


class GoodreadsRatingPlugin(InterfaceActionBase):

    name = 'Goodreads Average Rating'
    description = 'Fetch the Goodreads community average rating into the #goodreads_rating column'
    supported_platforms = ['windows', 'osx', 'linux']
    author = 'Todd Cooke'
    version = (1, 1, 0)
    minimum_calibre_version = (5, 35, 0)
    actual_plugin = 'calibre_plugins.goodreads_rating.ui:GoodreadsRatingAction'

    def is_customizable(self):
        return False
