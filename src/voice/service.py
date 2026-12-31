"""What the two hosted voices share: checking keys and explaining refusals."""

from src.voice.errors import VoiceError

TIMEOUT_SECONDS = 10.0  # real time, since a service does not speed up with our clock


def checked_key(key: str, name: str) -> str:
    key = key.strip()
    if not key:
        raise VoiceError(f"{name} is empty. Add it to .env.")
    # Checked here because an illegal header makes the web library quote the key.
    if not (key.isascii() and key.isprintable() and " " not in key):
        raise VoiceError(f"{name} has a space, line break or odd character in it.")
    return key


def refusal(status: int, key_name: str) -> VoiceError:
    if status in (401, 403):
        return VoiceError(
            f"The voice service refused the key ({status}). Check {key_name} in .env, and that "
            "the plan includes this voice."
        )
    if status == 402:
        return VoiceError("The voice service says the account needs credit or a paid plan (402).")
    if status == 429:
        return VoiceError("The voice service says we are sending too many requests (429).")
    return VoiceError(f"The voice service had a problem ({status}).")


def unreachable(error: Exception) -> VoiceError:
    # Only the kind of error: its text could quote the request, key included.
    return VoiceError(f"The voice service could not be reached ({type(error).__name__}).")
