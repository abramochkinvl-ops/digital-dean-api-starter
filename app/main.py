from contextlib import asynccontextmanager

from fastapi import FastAPI

from app.api.crypto_lab import router as crypto_lab_router
from app.api.secure_notes import router as secure_notes_router
from app.repositories.secure_note_repository import SecureNoteRepository
from app.security.keys import create_process_key
from app.api.students import router as students_router
from app.api.hash_lab import router as hash_lab_router


@asynccontextmanager
async def lifespan(app: FastAPI):
    app.state.process_key = create_process_key()
    app.state.secure_notes = SecureNoteRepository()
    try:
        yield
    finally:
        del app.state.secure_notes
        del app.state.process_key


app = FastAPI(
    lifespan=lifespan,
    title="Digital Dean API",
    version="0.5.0",
    description="Навчальний API системи «Цифровий деканат»",
)


@app.get("/health", tags=["system"])
def health() -> dict[str, str]:
    """Повертає ознаку готовності навчального застосунку."""
    return {"status": "ok"}


from app.practice06.integration import install_practice06

install_practice06(app)
from app.practice07.integration import install_practice07

install_practice07(app)
from app.practice08.integration import install_practice08

install_practice08(app)
