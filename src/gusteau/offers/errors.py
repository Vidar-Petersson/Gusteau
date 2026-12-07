class OfferSourceError(Exception):
    """A store's offers could not be fetched or understood.

    The endpoints are unofficial and can change without notice, so messages should say
    what was expected and where to look, not just that something failed.
    """
