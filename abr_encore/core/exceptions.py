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


class NoMatchingManifestEntryFound(Exception):
    """Exception raised when no matching manifest entry is found."""

    def __init__(self, message: str = "No matching manifest entry found"):
        self.message = message
        super().__init__(self.message)