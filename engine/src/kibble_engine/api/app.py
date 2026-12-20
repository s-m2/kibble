"""HTTP app factory.

Security model: the server binds to 127.0.0.1 only (enforced in the CLI) and
requires a per-session bearer token supplied by the launcher via KIBBLE_TOKEN.
Localhost is not a trust boundary on its own.
"""

from __future__ import annotations

import hmac
import threading
import time
import uuid
from collections.abc import Mapping
from dataclasses import dataclass, field
from enum import StrEnum
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pydantic import BaseModel, Field

from kibble_engine import __version__
from kibble_engine.core.graph import find_callers, get_dependencies, impact_of_change
from kibble_engine.core.search import SearchConfig, SearchFilters
from kibble_engine.core.session import open_session

_bearer = HTTPBearer(auto_error=False)


class Health(BaseModel):
    status: str
    version: str


class JobStatus(StrEnum):
    pending = "pending"
    running = "running"
    completed = "completed"
    failed = "failed"


@dataclass
class IndexJob:
    id: str
    repo_root: str
    status: JobStatus = JobStatus.pending
    created_at: float = field(default_factory=time.time)
    started_at: float | None = None
    completed_at: float | None = None
    progress: int = 0
    total: int = 0
    result: dict[str, Any] | None = None
    error: str | None = None


class JobStore:
    """Thread-safe in-memory job store."""

    def __init__(self) -> None:
        self._jobs: dict[str, IndexJob] = {}
        self._lock = threading.RLock()

    def create(self, repo_root: str) -> IndexJob:
        job_id = str(uuid.uuid4())[:8]
        job = IndexJob(id=job_id, repo_root=repo_root)
        with self._lock:
            self._jobs[job_id] = job
        return job

    def get(self, job_id: str) -> IndexJob | None:
        with self._lock:
            return self._jobs.get(job_id)

    def list(self) -> list[IndexJob]:
        with self._lock:
            return list(self._jobs.values())

    def update(self, job_id: str, **kwargs: Any) -> IndexJob | None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return None
            for k, v in kwargs.items():
                setattr(job, k, v)
            return job


class SessionCache:
    """Cache of open sessions per repo root.

    `_sessions` maps repo_root -> (session, last_used).
    `_ttl` is 300 seconds (5 minutes).
    """

    def __init__(self) -> None:
        self._sessions: dict[str, tuple[Any, float]] = {}
        self._lock = threading.RLock()
        self._ttl = 300

    def get(
        self, repo_root: str, config_path: str | None, environ: Mapping[str, str] | None
    ) -> Any:
        with self._lock:
            now = time.time()
            expired = [k for k, (_, t) in self._sessions.items() if now - t > self._ttl]
            for k in expired:
                sess, _ = self._sessions.pop(k)
                sess.close()

            if repo_root in self._sessions:
                sess, _ = self._sessions[repo_root]
                self._sessions[repo_root] = (sess, now)
                return sess

            sess = open_session(
                Path(repo_root),
                config_path=Path(config_path) if config_path else None,
                environ=environ,
            )
            self._sessions[repo_root] = (sess, now)
            return sess

    def close_all(self) -> None:
        with self._lock:
            for sess, _ in self._sessions.values():
                sess.close()
            self._sessions.clear()


class SearchRequest(BaseModel):
    query: str = Field(..., min_length=1, max_length=1000)
    k: int = Field(default=10, ge=1, le=50)
    mode: str = Field(default="hybrid", pattern="^(hybrid|vector|keyword)$")
    path_prefix: str | None = None
    languages: list[str] | None = None
    exclude_tags: list[str] = Field(default_factory=list)
    vector_weight: float = Field(default=1.0, ge=0.0, le=10.0)
    keyword_weight: float = Field(default=1.0, ge=0.0, le=10.0)
    shape_weighting: bool = False
    drop_stopwords: bool = True
    expand_identifiers: bool = True
    tag_weights: dict[str, float] = Field(default_factory=dict)
    max_per_file: int = Field(default=3, ge=1, le=20)
    collapse_overlaps: bool = True
    rrf_k: int = Field(default=20, ge=1, le=1000)
    fresh: bool = True
    max_refresh_files: int | None = 25


class SearchHit(BaseModel):
    chunk_id: int
    path: str
    start_line: int
    end_line: int
    kind: str
    symbol: str | None = None
    parent_symbol: str | None = None
    language: str
    tags: list[str]
    content: str
    score: float
    vector_rank: int | None = None
    keyword_rank: int | None = None


class SearchResponse(BaseModel):
    query: str
    hits: list[SearchHit]
    freshness: dict[str, Any] | None = None
    degraded: list[str] = Field(default_factory=list)
    query_shape: str
    weights: dict[str, float]
    keyword_query: str
    timings_ms: dict[str, float]


class TraversalNodeModel(BaseModel):
    symbol: str
    kind: str
    file_path: str
    start_line: int
    end_line: int
    depth: int
    via: str | None = None


class TraversalEdgeModel(BaseModel):
    source: str
    target: str
    kind: str


class TraversalResponse(BaseModel):
    root: str
    nodes: list[TraversalNodeModel]
    edges: list[TraversalEdgeModel]
    truncated: bool
    max_depth: int
    max_nodes: int


class IndexRequest(BaseModel):
    repo: str = Field(..., description="Repository root path")
    config: str | None = Field(default=None, description="Path to embedder config TOML")
    max_files: int | None = Field(default=None, description="Max files to index in this job")


class IndexJobResponse(BaseModel):
    id: str
    status: JobStatus
    repo: str
    progress: int
    total: int
    created_at: float
    started_at: float | None = None
    completed_at: float | None = None
    result: dict[str, Any] | None = None
    error: str | None = None


class IndexStatusResponse(BaseModel):
    jobs: list[IndexJobResponse]


def create_app(token: str | None = None) -> FastAPI:
    """Build the app. `token=None` disables auth (tests and `--no-auth` dev only)."""
    app = FastAPI(title="Kibble engine", version=__version__)

    def require_token(
        creds: Annotated[HTTPAuthorizationCredentials | None, Depends(_bearer)],
    ) -> None:
        if token is None:
            return
        supplied = creds.credentials if creds else ""
        if not hmac.compare_digest(supplied.encode(), token.encode()):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, detail="invalid or missing token")

    session_cache = SessionCache()
    job_store = JobStore()

    @app.get("/health", response_model=Health, dependencies=[Depends(require_token)])
    def health() -> Health:
        return Health(status="ok", version=__version__)

    def _get_session(repo: str, config: str | None):
        """Get or create a session for the repo."""
        try:
            return session_cache.get(repo, config, environ=None)
        except Exception as e:
            raise HTTPException(
                status.HTTP_400_BAD_REQUEST, detail=f"Failed to open session: {e}"
            ) from e

    def _config_to_search_config(req: SearchRequest) -> SearchConfig:
        return SearchConfig(
            k=req.k,
            mode=req.mode,  # type: ignore
            vector_weight=req.vector_weight,
            keyword_weight=req.keyword_weight,
            shape_weighting=req.shape_weighting,
            drop_stopwords=req.drop_stopwords,
            expand_identifiers=req.expand_identifiers,
            tag_weights=req.tag_weights,
            max_per_file=req.max_per_file,
            collapse_overlaps=req.collapse_overlaps,
            rrf_k=req.rrf_k,
        )

    def _filters_from_req(req: SearchRequest) -> SearchFilters:
        return SearchFilters(
            path_prefix=req.path_prefix,
            languages=frozenset(req.languages) if req.languages else None,
            exclude_tags=frozenset(req.exclude_tags),
        )

    @app.post("/search", response_model=SearchResponse, dependencies=[Depends(require_token)])
    def search(
        req: SearchRequest,
        x_kibble_repo: Annotated[str | None, Header(alias="X-Kibble-Repo")] = None,
        x_kibble_config: Annotated[str | None, Header(alias="X-Kibble-Config")] = None,
    ) -> SearchResponse:
        if not x_kibble_repo:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Missing X-Kibble-Repo header")

        session = _get_session(x_kibble_repo, x_kibble_config)

        try:
            search_config = _config_to_search_config(req)
            filters = _filters_from_req(req)
            response = session.searcher.search(
                req.query,
                config=search_config,
                filters=filters,
                fresh=req.fresh,
                max_refresh_files=req.max_refresh_files,
            )
        except Exception as e:
            raise HTTPException(
                status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Search failed: {e}"
            ) from e

        return SearchResponse(
            query=response.query,
            hits=[SearchHit(**h.to_dict()) for h in response.hits],
            freshness=response.freshness,
            degraded=response.degraded,
            query_shape=response.shape,
            weights={"vector": response.weights[0], "keyword": response.weights[1]},
            keyword_query=response.keyword_query,
            timings_ms=response.timings_ms,
        )

    @app.post("/index", response_model=IndexJobResponse, dependencies=[Depends(require_token)])
    def index_start(req: IndexRequest) -> IndexJobResponse:
        repo_root = str(Path(req.repo).resolve())
        job = job_store.create(repo_root)

        def run_index_job(job_id: str) -> None:
            job_store.update(job_id, status=JobStatus.running, started_at=time.time())
            try:
                session = _get_session(repo_root, req.config)

                def progress(done: int, total: int) -> None:
                    job_store.update(job_id, progress=done, total=total)

                report = session.refresher.refresh(max_files=req.max_files, on_progress=progress)
                job_store.update(
                    job_id,
                    status=JobStatus.completed,
                    completed_at=time.time(),
                    progress=len(report.refreshed),
                    total=len(report.refreshed) + len(report.pending) + len(report.failed),
                    result=report.freshness(),
                )
            except Exception as e:
                job_store.update(
                    job_id,
                    status=JobStatus.failed,
                    completed_at=time.time(),
                    error=str(e),
                )

        thread = threading.Thread(target=run_index_job, args=(job.id,), daemon=True)
        thread.start()

        return IndexJobResponse(
            id=job.id,
            status=job.status,
            repo=repo_root,
            progress=job.progress,
            total=job.total,
            created_at=job.created_at,
            started_at=job.started_at,
            completed_at=job.completed_at,
            result=job.result,
            error=job.error,
        )

    @app.get(
        "/index/{job_id}",
        response_model=IndexJobResponse,
        dependencies=[Depends(require_token)],
    )
    def index_status(job_id: str) -> IndexJobResponse:
        job = job_store.get(job_id)
        if job is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, detail="Job not found")
        return IndexJobResponse(
            id=job.id,
            status=job.status,
            repo=job.repo_root,
            progress=job.progress,
            total=job.total,
            created_at=job.created_at,
            started_at=job.started_at,
            completed_at=job.completed_at,
            result=job.result,
            error=job.error,
        )

    @app.get("/index", response_model=IndexStatusResponse, dependencies=[Depends(require_token)])
    def index_list() -> IndexStatusResponse:
        jobs = job_store.list()
        return IndexStatusResponse(
            jobs=[
                IndexJobResponse(
                    id=j.id,
                    status=j.status,
                    repo=j.repo_root,
                    progress=j.progress,
                    total=j.total,
                    created_at=j.created_at,
                    started_at=j.started_at,
                    completed_at=j.completed_at,
                    result=j.result,
                    error=j.error,
                )
                for j in jobs
            ]
        )

    @app.get(
        "/graph/callers/{symbol}",
        response_model=TraversalResponse,
        dependencies=[Depends(require_token)],
    )
    def graph_callers(
        symbol: str,
        x_kibble_repo: Annotated[str | None, Header(alias="X-Kibble-Repo")] = None,
        x_kibble_config: Annotated[str | None, Header(alias="X-Kibble-Config")] = None,
        max_depth: int = 3,
        max_nodes: int = 100,
    ) -> TraversalResponse:
        if not x_kibble_repo:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Missing X-Kibble-Repo header")

        session = _get_session(x_kibble_repo, x_kibble_config)
        try:
            result = find_callers(session.store, symbol, max_depth=max_depth, max_nodes=max_nodes)
        except Exception as e:
            raise HTTPException(
                status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Graph traversal failed: {e}"
            ) from e

        return TraversalResponse(
            root=result.root.name,
            nodes=[
                TraversalNodeModel(
                    symbol=n.symbol.name,
                    kind=n.symbol.kind,
                    file_path=n.symbol.file_path,
                    start_line=n.symbol.start_line,
                    end_line=n.symbol.end_line,
                    depth=n.depth,
                    via=n.via,
                )
                for n in result.nodes
            ],
            edges=[
                TraversalEdgeModel(
                    source=e.source.name,
                    target=e.target.name,
                    kind=e.kind,
                )
                for e in result.edges
            ],
            truncated=result.truncated,
            max_depth=result.max_depth,
            max_nodes=result.max_nodes,
        )

    @app.get(
        "/graph/dependencies/{symbol}",
        response_model=TraversalResponse,
        dependencies=[Depends(require_token)],
    )
    def graph_dependencies(
        symbol: str,
        x_kibble_repo: Annotated[str | None, Header(alias="X-Kibble-Repo")] = None,
        x_kibble_config: Annotated[str | None, Header(alias="X-Kibble-Config")] = None,
        max_depth: int = 3,
        max_nodes: int = 100,
    ) -> TraversalResponse:
        if not x_kibble_repo:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Missing X-Kibble-Repo header")

        session = _get_session(x_kibble_repo, x_kibble_config)
        try:
            result = get_dependencies(
                session.store, symbol, max_depth=max_depth, max_nodes=max_nodes
            )
        except Exception as e:
            raise HTTPException(
                status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Graph traversal failed: {e}"
            ) from e

        return TraversalResponse(
            root=result.root.name,
            nodes=[
                TraversalNodeModel(
                    symbol=n.symbol.name,
                    kind=n.symbol.kind,
                    file_path=n.symbol.file_path,
                    start_line=n.symbol.start_line,
                    end_line=n.symbol.end_line,
                    depth=n.depth,
                    via=n.via,
                )
                for n in result.nodes
            ],
            edges=[
                TraversalEdgeModel(
                    source=e.source.name,
                    target=e.target.name,
                    kind=e.kind,
                )
                for e in result.edges
            ],
            truncated=result.truncated,
            max_depth=result.max_depth,
            max_nodes=result.max_nodes,
        )

    @app.get(
        "/graph/impact/{symbol}",
        response_model=TraversalResponse,
        dependencies=[Depends(require_token)],
    )
    def graph_impact(
        symbol: str,
        x_kibble_repo: Annotated[str | None, Header(alias="X-Kibble-Repo")] = None,
        x_kibble_config: Annotated[str | None, Header(alias="X-Kibble-Config")] = None,
        max_depth: int = 3,
        max_nodes: int = 100,
    ) -> TraversalResponse:
        if not x_kibble_repo:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, detail="Missing X-Kibble-Repo header")

        session = _get_session(x_kibble_repo, x_kibble_config)
        try:
            result = impact_of_change(
                session.store, symbol, max_depth=max_depth, max_nodes=max_nodes
            )
        except Exception as e:
            raise HTTPException(
                status.HTTP_500_INTERNAL_SERVER_ERROR, detail=f"Graph traversal failed: {e}"
            ) from e

        return TraversalResponse(
            root=result.root.name,
            nodes=[
                TraversalNodeModel(
                    symbol=n.symbol.name,
                    kind=n.symbol.kind,
                    file_path=n.symbol.file_path,
                    start_line=n.symbol.start_line,
                    end_line=n.symbol.end_line,
                    depth=n.depth,
                    via=n.via,
                )
                for n in result.nodes
            ],
            edges=[
                TraversalEdgeModel(
                    source=e.source.name,
                    target=e.target.name,
                    kind=e.kind,
                )
                for e in result.edges
            ],
            truncated=result.truncated,
            max_depth=result.max_depth,
            max_nodes=result.max_nodes,
        )

    @app.on_event("shutdown")
    def shutdown() -> None:
        session_cache.close_all()

    return app
