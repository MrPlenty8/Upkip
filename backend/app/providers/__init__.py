class TransientError(Exception):
    """Worth retrying later."""


class PermanentError(Exception):
    """Retrying cannot help; go to the failure queue now."""
