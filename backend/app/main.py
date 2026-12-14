from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse

from app.gemini import GeminiCheckError, check_gemini_connection
from app.scm.api import router as scm_router
from app.scm.store import ConversationError
from app.middleware import ApiMiddleware
from sqlalchemy.exc import SQLAlchemyError
from app.rag.api import router as rag_router
from app.rag.retrieval import RagError
from contextlib import asynccontextmanager

@asynccontextmanager
async def lifespan(application):
    from app.config import environment_value
    worker=None
    if environment_value('KNOWLEDGE_WORKER_ENABLED','true').lower()=='true':
        from app.knowledge.publisher import start_worker
        worker=start_worker()
    yield
    if worker:
        stop,thread=worker;stop.set();thread.join(timeout=1)

app = FastAPI(title="CareConnect AI",lifespan=lifespan)
app.include_router(scm_router)
app.include_router(rag_router)
from app.employees.api import router as employee_router
app.include_router(employee_router)
from app.knowledge.api import router as knowledge_router
app.include_router(knowledge_router)
from app.feedback.case_api import router as feedback_case_router
app.include_router(feedback_case_router)
from app.customer_site.catalog import router as customer_site_router
app.include_router(customer_site_router)
app.add_middleware(ApiMiddleware)


@app.exception_handler(RagError)
async def rag_error(request:Request,error:RagError)->JSONResponse:
    return JSONResponse(status_code=error.status,content={'detail':{'code':error.code,'message':str(error)}})


@app.exception_handler(SQLAlchemyError)
async def database_error(request: Request, error: SQLAlchemyError) -> JSONResponse:
    return JSONResponse(status_code=503, content={'detail': {'code': 'database_unavailable',
        'message': 'Database hiện chưa sẵn sàng. Kiểm tra PostgreSQL và migration rồi thử lại.'}})


@app.get('/health/ready')
def readiness() -> dict:
    from app.db.check import check_databases
    try:
        return check_databases()
    except Exception:
        raise HTTPException(503, detail={'code': 'database_unavailable', 'message': 'Kiểm tra PostgreSQL, Qdrant và migrations.'}) from None


@app.exception_handler(ConversationError)
async def conversation_error(request: Request, error: ConversationError) -> JSONResponse:
    headers = {"Retry-After": "60"} if error.status == 429 else {}
    return JSONResponse(status_code=error.status, content={"detail": {"code": error.code, "message": str(error)}}, headers=headers)


@app.get("/health")
def health() -> dict[str, str]:
    return {"status": "ok"}


@app.get('/health/rag')
def rag_health():
    from app.config import gemini_settings
    from app.config import environment_value
    from app.rag.engine import rag_engine
    from app.db.models import KnowledgeIngestionState
    from app.ingestion.indexing import OWNER
    from sqlalchemy import select
    engine=rag_engine();embedding=engine.retriever.embedding
    with engine.retriever.engine.connect() as connection:
        state=connection.execute(select(KnowledgeIngestionState.__table__).where(KnowledgeIngestionState.owner==OWNER)).mappings().first()
    key,model=gemini_settings()
    return dict(status='ok' if state and key else 'not_ready',embedding_model=embedding.settings.model_id,
                dimension=embedding.dimension,embedding_loaded=embedding._model is not None,
                gemini_configured=bool(key),gemini_model=model,active_vectors=len(state['snapshot']['points']) if state else 0,
                chat_engine=environment_value('RAG_ENGINE','feedback_decision_v1'))


@app.get('/health/retrieval')
def retrieval_health():
    from app.config import environment_value
    if environment_value('RAG_ENGINE','feedback_decision_v1')=='feedback_decision_v1':
        from app.feedback.case_engine import feedback_case_engine
        engine=feedback_case_engine();pipeline='feedback-decision-m53-v1'
    elif environment_value('RAG_ENGINE','feedback_decision_v1')=='information_collection_v1':
        from app.feedback.collection_engine import collection_engine
        engine=collection_engine();pipeline='information-collection-m52-v1'
    elif environment_value('RAG_ENGINE','feedback_decision_v1')=='feedback_router_v1':
        from app.feedback.engine import feedback_engine
        engine=feedback_engine();pipeline='feedback-router-m51-v1'
    elif environment_value('RAG_ENGINE','feedback_decision_v1')=='decision_engine_v1':
        from app.decision.engine import decision_engine
        engine=decision_engine();pipeline='decision-engine-m42-v1'
    elif environment_value('RAG_ENGINE','feedback_decision_v1')=='confidence_estimation_v1':
        from app.confidence.engine import confidence_engine
        engine=confidence_engine();pipeline='confidence-estimation-m41-v1'
    elif environment_value('RAG_ENGINE','feedback_decision_v1')=='corrective_rag_v1':
        from app.corrective.engine import corrective_engine
        engine=corrective_engine();pipeline='corrective-v1'
    else:
        from app.multisource.engine import multisource_engine
        engine=multisource_engine();pipeline='multi-source-v1'
    reranker=engine.reranker
    # Poll only an existing worker; a read-only health request never starts a model.
    if reranker.process is not None and not reranker.info.get('ready'):
        with reranker._lock:reranker.warm(0)
    return dict(pipeline=pipeline,bm25_collection=engine.retriever.bm25.collection,
                reranker=reranker.info or {'ready':False,'reason':'not_started'})


@app.get('/health/confidence')
def confidence_health():
    from app.confidence.engine import confidence_engine
    from app.config import environment_value
    selected=environment_value('RAG_ENGINE','feedback_decision_v1')
    if selected in {'decision_engine_v1','feedback_router_v1','information_collection_v1','feedback_decision_v1'}:
        from app.decision.engine import decision_engine
        p=decision_engine().assessor.policy
    else:p=confidence_engine().assessor.policy
    return dict(stage='M4.1',policy_version=p['version'],policy_sha256=p['sha256'],weights=p['weights'],
        active=selected in {'confidence_estimation_v1','decision_engine_v1','feedback_router_v1','information_collection_v1','feedback_decision_v1'},
        max_grounding_http_calls_per_draft=p['max_grounding_http_calls_per_draft'],grounding_timeout_seconds=p['grounding_timeout_seconds'],
        calibrated_probability=False,answer_threshold=None,decision_threshold_selected=False)


@app.get('/health/decision')
def decision_health():
    from app.decision.engine import decision_engine
    from app.config import environment_value
    p=decision_engine().decider.policy
    return dict(stage='M4.2',active=environment_value('RAG_ENGINE','feedback_decision_v1') in {'decision_engine_v1','feedback_router_v1','information_collection_v1','feedback_decision_v1'},
        policy_version=p['version'],policy_sha256=p['sha256'],answer_threshold=p['answer_threshold'],
        strategy_switch_threshold=p['strategy_switch_threshold'],threshold_status=p['threshold_status'],
        max_retrieval_rounds=p['max_retrieval_rounds'],retrieval_budget_seconds=p['retrieval_budget_seconds'],
        max_generation_calls=p['max_generation_calls'],max_grounding_calls=p['max_grounding_calls'],
        calibrated_probability=False,validation_threshold_selected=False)


@app.post("/api/v1/integrations/gemini/check", tags=["Integrations"])
def check_gemini() -> dict[str, str]:
    """Send one fixed test prompt to Gemini. Each call consumes API quota."""
    try:
        return check_gemini_connection()
    except GeminiCheckError as exc:
        raise HTTPException(
            status_code=exc.status_code,
            detail={"code": exc.code, "message": str(exc)},
        ) from None


@app.get('/health/feedback')
def feedback_health():
    from app.feedback.schema import taxonomy
    from app.config import environment_value
    p=taxonomy()
    return dict(stage='M5.1',active=environment_value('RAG_ENGINE','feedback_decision_v1') in {'feedback_router_v1','information_collection_v1','feedback_decision_v1'},
        policy_version=p['version'],policy_sha256=p['sha256'],categories=list(p['categories']),
        max_classifier_http_calls=p['max_http_calls'],timeout_seconds=p['timeout_seconds'],
        creates_feedback_cases=False,customer_reports_verified=False)


@app.get('/health/collection')
def collection_health():
    from app.feedback.collection_schema import collection_policy
    from app.config import environment_value
    p=collection_policy()
    return dict(stage='M5.2',active=environment_value('RAG_ENGINE','feedback_decision_v1') in {'information_collection_v1','feedback_decision_v1'},
        policy_version=p['version'],policy_sha256=p['sha256'],max_followup_turns=p['max_followup_turns'],
        max_extraction_http_calls=p['max_extraction_http_calls'],max_question_http_calls=p['max_question_http_calls'],timeout_seconds=p['timeout_seconds'],
        creates_feedback_cases=False,computes_completeness_score=False)


@app.get('/health/feedback-decision')
def feedback_decision_health():
    from app.feedback.completeness import decision_policy
    from app.config import environment_value
    p=decision_policy()
    return dict(stage='M5.3',active=environment_value('RAG_ENGINE','feedback_decision_v1')=='feedback_decision_v1',policy_version=p['version'],
        policy_sha256=p['sha256'],ics_threshold=p['ics_threshold'],threshold_status=p['threshold_status'],
        max_policy_lookups=p['max_policy_lookups'],max_summary_http_calls=p['max_summary_http_calls'],
        actual_employee_takeover=False)
