"""Failures with a stable code.

The interface translates codes into the user's language, so the text here is for logs and developers.
"""

from enum import StrEnum


class ErrorCode(StrEnum):
    # The model or its provider
    NO_KEY = "no_key"
    BAD_KEY = "bad_key"
    NO_BALANCE = "no_balance"
    RATE_LIMITED = "rate_limited"
    OVERLOADED = "overloaded"
    PROVIDER_FAILED = "provider_failed"
    UNREACHABLE = "unreachable"
    TIMEOUT = "timeout"
    CUT_OFF = "cut_off"
    REFUSED_REQUEST = "refused_request"
    TOO_LONG = "too_long"
    MODEL_MISSING = "model_missing"
    MODEL_TOO_LARGE = "model_too_large"
    NO_MODELS = "no_models"
    NO_VISION = "no_vision"
    FILTERED = "filtered"
    EMPTY_ANSWER = "empty_answer"
    BAD_OUTPUT = "bad_output"
    INTERRUPTED = "interrupted"
    STOPPED = "stopped"
    # Files
    FILE_TOO_LARGE = "file_too_large"
    FILE_EMPTY = "file_empty"
    FILE_UNSUPPORTED = "file_unsupported"
    FILE_DAMAGED = "file_damaged"
    FILE_LOCKED = "file_locked"
    FILE_NO_TEXT = "file_no_text"
    # Sources to learn from
    SOURCE_KNOWN = "source_known"
    ADDRESS_INVALID = "address_invalid"
    ADDRESS_PRIVATE = "address_private"
    SITE_UNREACHABLE = "site_unreachable"
    SITE_BUSY = "site_busy"
    SITE_REFUSED = "site_refused"
    WRONG_FILE = "wrong_file"
    PAGE_MISSING = "page_missing"
    PAGE_EMPTY = "page_empty"
    PAGE_NEEDS_SCRIPTS = "page_needs_scripts"
    VIDEO_UNAVAILABLE = "video_unavailable"
    NO_MEDIA_TOOLS = "no_media_tools"
    NO_SPEECH = "no_speech"
    NO_SPEECH_MODEL = "no_speech_model"
    NO_VOICE = "no_voice"
    NO_SIGHT = "no_sight"
    DISK_FULL = "disk_full"
    # What the assistant does itself
    BAD_ARGUMENTS = "bad_arguments"
    UNKNOWN_TOOL = "unknown_tool"
    OUTSIDE = "outside"
    HIDDEN = "hidden"
    READ_ONLY = "read_only"
    LOCAL_ONLY = "local_only"
    ALREADY_THERE = "already_there"
    TEXT_NOT_FOUND = "text_not_found"
    PROGRAM_FAILED = "program_failed"
    NO_SANDBOX = "no_sandbox"
    NOTHING_FOUND = "nothing_found"
    # The desktop of this computer
    NO_DESKTOP = "no_desktop"
    LOCKED = "locked"
    PROTECTED = "protected"
    USER_ACTIVE = "user_active"
    NOT_THERE = "not_there"
    NOT_BY_HAND = "not_by_hand"
    # Memory, rules and backups
    SECRET = "secret"  # noqa: S105
    TOO_MANY = "too_many"
    NAME_TAKEN = "name_taken"
    NO_TESTS = "no_tests"
    UNTESTED = "untested"
    TEST_FAILED = "test_failed"
    CHANGED = "changed"
    OUTDATED = "outdated"
    OVERLAPPING = "overlapping"
    MODEL_TOO_SMALL = "model_too_small"
    TOOLS_MISSING = "tools_missing"
    NO_RESTART = "no_restart"
    CREATOR_ONLY = "creator_only"
    WRONG_PASSPHRASE = "wrong_passphrase"  # noqa: S105
    WAIT = "wait"
    BACKUP_DAMAGED = "backup_damaged"
    # Requests
    INVALID = "invalid"
    NOT_FOUND = "not_found"
    BUSY = "busy"
    FORBIDDEN = "forbidden"
    INTERNAL = "internal"


class AppError(Exception):
    """A request that cannot be carried out."""

    def __init__(self, status: int, code: ErrorCode, detail: str = "") -> None:
        super().__init__(detail or code.value)
        self.status = status
        self.code = code
        self.detail = detail


class ProviderError(Exception):
    """A model provider failed. `retryable` means that trying again may help."""

    def __init__(
        self,
        code: ErrorCode,
        detail: str = "",
        *,
        retryable: bool = False,
        retry_after: float | None = None,
    ) -> None:
        super().__init__(f"{code.value}: {detail}" if detail else code.value)
        self.code = code
        self.detail = detail
        self.retryable = retryable
        self.retry_after = retry_after
