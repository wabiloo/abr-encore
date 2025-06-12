class NoManifestEntriesFound(Exception):
    """Exception raised when no manifest entries are found."""

    def __init__(self, message: str = "No manifest entries found"):
        self.message = message
        super().__init__(self.message)


class StreamEndReached(Exception):
    """Exception raised when the end of the stream is reached."""

    def __init__(self, message: str = "End of stream reached"):
        self.message = message
        super().__init__(self.message)
