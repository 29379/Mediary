"""Shared FastAPI dependencies. The app lifespan puts the engine and the job queue on state."""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from mediary.jobs import JobQueue


def get_db(request: Request) -> Iterator[Session]:
    """One session per request, committed when the handler returns without an error."""
    with request.app.state.sessions.begin() as db:
        yield db


def get_job_queue(request: Request) -> JobQueue:
    queue: JobQueue = request.app.state.jobs
    return queue


Db = Annotated[Session, Depends(get_db)]
Jobs = Annotated[JobQueue, Depends(get_job_queue)]


async def read_image_body(request: Request, max_bytes: int) -> bytes:
    """An upload's raw body: `Content-Type: image/*` required (415), and refused (413) when
    `Content-Length` is over `max_bytes` before anything is read, or when more arrives."""
    content_type = request.headers.get("content-type", "").split(";", 1)[0].strip().casefold()
    if not content_type.startswith("image/"):
        raise HTTPException(415, "send the image with Content-Type: image/...")
    too_large = f"the image is larger than {max_bytes} bytes"
    try:
        declared = int(request.headers.get("content-length", "0"))
    except ValueError:
        raise HTTPException(400, "invalid Content-Length") from None
    if declared > max_bytes:
        raise HTTPException(413, too_large)
    chunks: list[bytes] = []
    size = 0
    async for chunk in request.stream():
        size += len(chunk)
        if size > max_bytes:
            raise HTTPException(413, too_large)
        chunks.append(chunk)
    return b"".join(chunks)
