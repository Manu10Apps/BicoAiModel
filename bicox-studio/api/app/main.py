import os

from fastapi import FastAPI, HTTPException, Request, status
from fastapi.middleware.cors import CORSMiddleware
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import Response

from .engine import GenerationEngine
from .preview import preview_filename, render_procedural_preview
from .schemas import GenerationAccepted, GenerationRequest, ModelStatus


def create_app(engine: GenerationEngine | None = None) -> FastAPI:
    app = FastAPI(
        title="BicoX Studio API",
        version="0.1.0",
        description="Website/API foundation for an independently trained BicoX model.",
    )
    app.state.generation_engine = engine

    allowed_origins = [
        origin.strip()
        for origin in os.environ.get(
            "BICOX_ALLOWED_ORIGINS",
            "http://localhost:3000,http://127.0.0.1:3000",
        ).split(",")
        if origin.strip()
    ]
    app.add_middleware(
        CORSMiddleware,
        allow_origins=allowed_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST"],
        allow_headers=["Content-Type"],
    )

    @app.get("/api/v1/health")
    async def health() -> dict[str, str]:
        return {"status": "ok"}

    @app.post("/api/v1/previews", response_class=Response)
    async def create_procedural_preview(payload: GenerationRequest) -> Response:
        if not payload.instruments:
            raise HTTPException(
                status_code=422,
                detail="Select at least one instrument for a procedural preview.",
            )
        audio = await run_in_threadpool(render_procedural_preview, payload)
        return Response(
            content=audio,
            media_type="audio/wav",
            headers={
                "Content-Disposition": f'attachment; filename="{preview_filename(payload.title)}"',
                "X-BicoX-Audio-Kind": "procedural-preview-not-ai",
                "X-BicoX-Model-Used": "none",
            },
        )

    @app.get("/api/v1/model/status", response_model=ModelStatus)
    async def model_status(request: Request) -> ModelStatus:
        active_engine: GenerationEngine | None = request.app.state.generation_engine
        if active_engine is None:
            return ModelStatus(
                status="not_ready",
                model_name=None,
                message=(
                    "BicoX inference is not configured. No song generation is "
                    "available until a trained, rights-cleared model is connected."
                ),
            )
        return ModelStatus(
            status="ready",
            model_name=active_engine.model_name,
            message="BicoX inference engine is connected.",
        )

    @app.post(
        "/api/v1/generations",
        response_model=GenerationAccepted,
        status_code=status.HTTP_202_ACCEPTED,
    )
    async def submit_generation(
        payload: GenerationRequest, request: Request
    ) -> GenerationAccepted:
        active_engine: GenerationEngine | None = request.app.state.generation_engine
        if active_engine is None:
            raise HTTPException(
                status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
                detail={
                    "code": "model_not_ready",
                    "message": (
                        "Generation is unavailable: no trained BicoX inference "
                        "engine is connected."
                    ),
                },
            )
        return await active_engine.submit(payload)

    return app


app = create_app()
