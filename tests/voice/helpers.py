import io
import wave

from src.types import Line, Priority


def line(text="Velmont throws it down!", id=1, speaker="play_by_play", priority=Priority.NORMAL):
    return Line(
        id=id,
        speaker=speaker,
        text=text,
        priority=priority,
        play_keys=(),
        arrived_at=0.0,
        expires_at=None,
        source="template",
        fact_ids=(),
        check="",
    )


async def collect(stream):
    return [chunk async for chunk in stream]


def wav(pcm, rate=24000):
    file = io.BytesIO()
    with wave.open(file, "wb") as out:
        out.setnchannels(1)
        out.setsampwidth(2)
        out.setframerate(rate)
        out.writeframes(pcm)
    return file.getvalue()
