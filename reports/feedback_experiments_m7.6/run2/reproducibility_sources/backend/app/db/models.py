from datetime import date, datetime, time
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (BigInteger, Boolean, CheckConstraint, Date, DateTime, Float, ForeignKey, Index,
                        ForeignKeyConstraint, Identity, Integer, MetaData, Numeric, String, Text,
                        Time, UniqueConstraint, Uuid, func, text)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class Base(DeclarativeBase):
    metadata = MetaData(naming_convention={
        'ix': 'ix_%(table_name)s_%(column_0_name)s', 'uq': 'uq_%(table_name)s_%(column_0_name)s',
        'ck': 'ck_%(table_name)s_%(constraint_name)s', 'fk': 'fk_%(table_name)s_%(column_0_name)s_%(referred_table_name)s',
        'pk': 'pk_%(table_name)s',
    })


class Created:
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class Branch(Base):
    __tablename__ = 'branches'
    branch_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    address: Mapped[str] = mapped_column(Text)
    phone: Mapped[str | None] = mapped_column(String(40))


class WorkingHours(Base):
    __tablename__ = 'working_hours'
    branch_id: Mapped[str] = mapped_column(ForeignKey('branches.branch_id', ondelete='CASCADE'), primary_key=True)
    day_of_week: Mapped[int] = mapped_column(Integer, primary_key=True)
    closed: Mapped[bool] = mapped_column(Boolean, server_default=text('false'))
    open_time: Mapped[time | None] = mapped_column(Time)
    close_time: Mapped[time | None] = mapped_column(Time)
    __table_args__ = (
        CheckConstraint('day_of_week BETWEEN 0 AND 6', name='weekday'),
        CheckConstraint('(closed AND open_time IS NULL AND close_time IS NULL) OR (NOT closed AND open_time IS NOT NULL AND close_time IS NOT NULL AND open_time < close_time)', name='hours'),
    )


class Service(Base):
    __tablename__ = 'services'
    service_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    description: Mapped[str] = mapped_column(Text)
    category: Mapped[str] = mapped_column(String(80))
    active: Mapped[bool] = mapped_column(Boolean, server_default=text('true'))


class ServicePrice(Base):
    __tablename__ = 'service_prices'
    price_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    service_id: Mapped[str] = mapped_column(ForeignKey('services.service_id'), index=True)
    branch_id: Mapped[str] = mapped_column(ForeignKey('branches.branch_id'), index=True)
    price: Mapped[Decimal] = mapped_column(Numeric(12, 0))
    currency: Mapped[str] = mapped_column(String(3), server_default='VND')
    effective_from: Mapped[date] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date)
    __table_args__ = (
        UniqueConstraint('service_id', 'branch_id', 'effective_from'),
        CheckConstraint("price >= 0 AND currency = 'VND'", name='price_currency'),
        CheckConstraint('effective_to IS NULL OR effective_to >= effective_from', name='validity'),
    )


class Promotion(Base):
    __tablename__ = 'promotions'
    promotion_id: Mapped[str] = mapped_column(String(40), primary_key=True)
    title: Mapped[str] = mapped_column(String(200))
    conditions: Mapped[str] = mapped_column(Text)
    branch_id: Mapped[str | None] = mapped_column(ForeignKey('branches.branch_id'))
    start_date: Mapped[date] = mapped_column(Date)
    end_date: Mapped[date] = mapped_column(Date)
    __table_args__ = (CheckConstraint('end_date >= start_date', name='validity'),)


class Document(Base):
    __tablename__ = 'documents'
    document_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    version: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(250))
    category: Mapped[str] = mapped_column(String(80), index=True)
    source: Mapped[str] = mapped_column(Text)
    approval_status: Mapped[str] = mapped_column(String(20), server_default='draft', index=True)
    branch_id: Mapped[str | None] = mapped_column(ForeignKey('branches.branch_id'))
    effective_from: Mapped[date] = mapped_column(Date)
    effective_to: Mapped[date | None] = mapped_column(Date)
    last_verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        CheckConstraint('version > 0', name='version'),
        CheckConstraint("approval_status IN ('draft','approved','rejected','archived')", name='approval'),
        CheckConstraint('effective_to IS NULL OR effective_to >= effective_from', name='validity'),
    )


class DocumentChunk(Base):
    __tablename__ = 'document_chunks'
    chunk_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    document_id: Mapped[str] = mapped_column(String(64))
    document_version: Mapped[int] = mapped_column(Integer)
    vector_id: Mapped[UUID | None] = mapped_column(Uuid, unique=True)
    chunk_index: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)
    embedding_model_version: Mapped[str | None] = mapped_column(String(160))
    __table_args__ = (
        ForeignKeyConstraint(['document_id', 'document_version'], ['documents.document_id', 'documents.version'], ondelete='CASCADE'),
        UniqueConstraint('document_id', 'document_version', 'chunk_index'),
        CheckConstraint('chunk_index >= 0', name='chunk_index'),
    )


class Employee(Created, Base):
    __tablename__ = 'employees'
    employee_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    full_name: Mapped[str] = mapped_column(String(160))
    email: Mapped[str] = mapped_column(String(254), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(Boolean, server_default=text('true'))
    role: Mapped[str] = mapped_column(String(16), server_default='employee')
    __table_args__ = (CheckConstraint("role IN ('employee','admin')", name='role'),)


class EmployeeSession(Created, Base):
    __tablename__ = 'employee_sessions'
    session_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    employee_id: Mapped[UUID] = mapped_column(ForeignKey('employees.employee_id', ondelete='CASCADE'), index=True)
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class EmployeeLoginAttempt(Created, Base):
    __tablename__ = 'employee_login_attempts'
    attempt_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    account_hash: Mapped[str] = mapped_column(String(64), index=True)
    address_hash: Mapped[str] = mapped_column(String(64), index=True)


class Conversation(Created, Base):
    __tablename__ = 'conversations'
    conversation_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    customer_name: Mapped[str | None] = mapped_column(String(160))
    session_token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    session_expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    creation_key_hash: Mapped[str] = mapped_column(String(64), index=True)
    employee_id: Mapped[UUID | None] = mapped_column(ForeignKey('employees.employee_id', ondelete='SET NULL'))
    status: Mapped[str] = mapped_column(String(30), server_default='AI_HANDLING', index=True)
    last_message_seq: Mapped[int] = mapped_column(Integer, server_default='0')
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    __table_args__ = (
        CheckConstraint("status IN ('AI_HANDLING','WAITING_FOR_AGENT','HUMAN_HANDLING','RESOLVED')", name='status'),
        CheckConstraint('last_message_seq >= 0', name='sequence'),
    )


class Message(Created, Base):
    __tablename__ = 'messages'
    message_id: Mapped[int] = mapped_column(BigInteger, Identity(), primary_key=True)
    conversation_id: Mapped[UUID] = mapped_column(ForeignKey('conversations.conversation_id', ondelete='CASCADE'), index=True)
    sequence: Mapped[int] = mapped_column(Integer)
    sender_type: Mapped[str] = mapped_column(String(12))
    employee_id: Mapped[UUID | None] = mapped_column(ForeignKey('employees.employee_id', ondelete='SET NULL'))
    content: Mapped[str] = mapped_column(Text)
    client_message_id: Mapped[UUID | None] = mapped_column(Uuid)
    __table_args__ = (
        UniqueConstraint('conversation_id', 'sequence', name='uq_messages_conversation_sequence'),
        UniqueConstraint('conversation_id', 'client_message_id', name='uq_messages_conversation_client'),
        CheckConstraint("sender_type IN ('CUSTOMER','AI','EMPLOYEE','SYSTEM')", name='sender'),
        CheckConstraint('sequence > 0 AND char_length(content) BETWEEN 1 AND 2000', name='content_sequence'),
    )


class ConversationState(Base):
    __tablename__ = 'conversation_states'
    conversation_id: Mapped[UUID] = mapped_column(ForeignKey('conversations.conversation_id', ondelete='CASCADE'), primary_key=True)
    mode: Mapped[str] = mapped_column(String(40), server_default='QUESTION_ANSWERING')
    state: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())


class ProcessedMessage(Created, Base):
    __tablename__ = 'processed_messages'
    message_id: Mapped[int] = mapped_column(ForeignKey('messages.message_id', ondelete='CASCADE'), primary_key=True)
    conversation_id: Mapped[UUID] = mapped_column(ForeignKey('conversations.conversation_id', ondelete='CASCADE'))
    client_message_id: Mapped[UUID] = mapped_column(Uuid)
    processing_status: Mapped[str] = mapped_column(String(20), server_default='completed')
    content_hash: Mapped[str] = mapped_column(String(64))
    response: Mapped[dict] = mapped_column(JSONB)
    __table_args__ = (
        UniqueConstraint('conversation_id', 'client_message_id'),
        CheckConstraint("processing_status IN ('processing','completed','failed')", name='status'),
    )


class HandoffRequest(Created, Base):
    __tablename__ = 'handoff_requests'
    handoff_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    conversation_id: Mapped[UUID] = mapped_column(ForeignKey('conversations.conversation_id', ondelete='CASCADE'), index=True)
    reason: Mapped[str] = mapped_column(Text)
    confidence_score: Mapped[float | None] = mapped_column(Float)
    summary: Mapped[str] = mapped_column(Text)
    collected_information: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    missing_information: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    relevant_sources: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    status: Mapped[str] = mapped_column(String(16), server_default='pending', index=True)
    source_run_id: Mapped[UUID | None] = mapped_column(ForeignKey('rag_runs.run_id', ondelete='SET NULL'))
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    accepted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    accepted_by: Mapped[UUID | None] = mapped_column(ForeignKey('employees.employee_id', ondelete='SET NULL'))
    __table_args__ = (
        CheckConstraint('confidence_score IS NULL OR confidence_score BETWEEN 0 AND 1', name='confidence'),
        CheckConstraint("status IN ('pending','accepted','resolved','cancelled')", name='status'),
        Index('uq_handoff_requests_active_conversation', 'conversation_id', unique=True,
              postgresql_where=text("status IN ('pending','accepted')")),
    )


class FeedbackCase(Created, Base):
    __tablename__ = 'feedback_cases'
    feedback_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    conversation_id: Mapped[UUID] = mapped_column(ForeignKey('conversations.conversation_id', ondelete='CASCADE'), index=True)
    category: Mapped[str] = mapped_column(String(80))
    summary: Mapped[str | None] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(20), server_default='open')
    draft_id: Mapped[UUID | None] = mapped_column(Uuid)
    categories: Mapped[list] = mapped_column(JSONB, server_default=text("'[]'::jsonb"))
    report: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    revision: Mapped[int] = mapped_column(Integer, server_default='1')
    report_sha256: Mapped[str | None] = mapped_column(String(64))
    last_run_id: Mapped[UUID | None] = mapped_column(ForeignKey('rag_runs.run_id', ondelete='SET NULL'))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    __table_args__ = (UniqueConstraint('conversation_id','draft_id',name='uq_feedback_cases_conversation_id_draft_id'),CheckConstraint('revision >= 1',name='revision'))


class FeedbackSlot(Base):
    __tablename__ = 'feedback_slots'
    slot_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    feedback_id: Mapped[UUID] = mapped_column(ForeignKey('feedback_cases.feedback_id', ondelete='CASCADE'))
    slot_name: Mapped[str] = mapped_column(String(80))
    slot_value: Mapped[dict] = mapped_column(JSONB)
    source_message_id: Mapped[int | None] = mapped_column(ForeignKey('messages.message_id', ondelete='SET NULL'))
    __table_args__ = (UniqueConstraint('feedback_id', 'slot_name'),)


class HandoffLog(Created, Base):
    __tablename__ = 'handoff_logs'
    handoff_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    conversation_id: Mapped[UUID] = mapped_column(ForeignKey('conversations.conversation_id', ondelete='CASCADE'), index=True)
    request_id: Mapped[UUID | None] = mapped_column(ForeignKey('handoff_requests.handoff_id', ondelete='SET NULL'))
    reason: Mapped[str] = mapped_column(Text)
    status: Mapped[str] = mapped_column(String(30))


class CustomerRating(Created, Base):
    __tablename__ = 'customer_ratings'
    rating_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    conversation_id: Mapped[UUID] = mapped_column(ForeignKey('conversations.conversation_id', ondelete='CASCADE'), unique=True)
    score: Mapped[int] = mapped_column(Integer)
    comment: Mapped[str | None] = mapped_column(Text)
    __table_args__ = (CheckConstraint('score BETWEEN 1 AND 5', name='score'),)


class RagRun(Created, Base):
    __tablename__ = 'rag_runs'
    run_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    conversation_id: Mapped[UUID | None] = mapped_column(ForeignKey('conversations.conversation_id', ondelete='SET NULL'), index=True)
    query: Mapped[str] = mapped_column(Text)
    answer: Mapped[str | None] = mapped_column(Text)
    latency_ms: Mapped[int | None] = mapped_column(Integer)
    __table_args__ = (CheckConstraint('latency_ms IS NULL OR latency_ms >= 0', name='latency'),)


class RetrievalLog(Base):
    __tablename__ = 'retrieval_logs'
    retrieval_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    run_id: Mapped[UUID] = mapped_column(ForeignKey('rag_runs.run_id', ondelete='CASCADE'), index=True)
    source: Mapped[str] = mapped_column(String(80))
    document_id: Mapped[str | None] = mapped_column(String(64))
    document_version: Mapped[int | None] = mapped_column(Integer)
    rank: Mapped[int] = mapped_column(Integer)
    score: Mapped[float] = mapped_column(Float)
    __table_args__ = (
        ForeignKeyConstraint(['document_id', 'document_version'], ['documents.document_id', 'documents.version'], ondelete='SET NULL'),
        CheckConstraint('rank > 0', name='rank'),
        CheckConstraint('(document_id IS NULL) = (document_version IS NULL)', name='document_reference'),
    )


class ConfidenceScore(Base):
    __tablename__ = 'confidence_scores'
    run_id: Mapped[UUID] = mapped_column(ForeignKey('rag_runs.run_id', ondelete='CASCADE'), primary_key=True)
    relevance: Mapped[float | None] = mapped_column(Float)
    coverage: Mapped[float | None] = mapped_column(Float)
    grounding: Mapped[float | None] = mapped_column(Float)
    reliability: Mapped[float | None] = mapped_column(Float)
    freshness: Mapped[float | None] = mapped_column(Float)
    overall: Mapped[float | None] = mapped_column(Float)
    status: Mapped[str] = mapped_column(String(20), server_default='assessed')
    policy_version: Mapped[str] = mapped_column(String(80), server_default='legacy-unversioned')
    details: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    __table_args__ = (
        CheckConstraint(' AND '.join(f'{name} BETWEEN 0 AND 1' for name in ('relevance','coverage','grounding','reliability','freshness','overall')), name='range'),
        CheckConstraint("status IN ('assessed','unknown','not_applicable')",name='status'),
        CheckConstraint("(status = 'assessed' AND relevance IS NOT NULL AND coverage IS NOT NULL AND grounding IS NOT NULL AND reliability IS NOT NULL AND freshness IS NOT NULL AND overall IS NOT NULL) OR (status = 'unknown' AND overall IS NULL) OR (status = 'not_applicable' AND relevance IS NULL AND coverage IS NULL AND grounding IS NULL AND reliability IS NULL AND freshness IS NULL AND overall IS NULL)",name='assessment_shape'),
    )


class KnowledgeGap(Created, Base):
    __tablename__ = 'knowledge_gaps'
    gap_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    run_id: Mapped[UUID | None] = mapped_column(ForeignKey('rag_runs.run_id', ondelete='SET NULL'))
    conversation_id: Mapped[UUID | None] = mapped_column(ForeignKey('conversations.conversation_id', ondelete='SET NULL'))
    question: Mapped[str] = mapped_column(Text)
    gap_type: Mapped[str | None] = mapped_column(String(40))
    details: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    revision: Mapped[int] = mapped_column(Integer, server_default='1')
    status: Mapped[str] = mapped_column(String(20), server_default='open')
    __table_args__ = (CheckConstraint("gap_type IN ('MISSING_KNOWLEDGE','RETRIEVAL_FAILURE','OUTDATED_KNOWLEDGE','CONFLICTING_KNOWLEDGE','INSUFFICIENT_CONTEXT','OUT_OF_SCOPE')", name='type'),)


class KnowledgeCandidate(Created, Base):
    __tablename__ = 'knowledge_candidates'
    candidate_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    gap_id: Mapped[UUID] = mapped_column(ForeignKey('knowledge_gaps.gap_id', ondelete='CASCADE'))
    proposed_content: Mapped[str] = mapped_column(Text)
    revision: Mapped[int] = mapped_column(Integer, server_default='1')
    submitted_by: Mapped[UUID | None] = mapped_column(ForeignKey('employees.employee_id', ondelete='SET NULL'))
    reviewed_by: Mapped[UUID | None] = mapped_column(ForeignKey('employees.employee_id', ondelete='SET NULL'))
    details: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    approval_status: Mapped[str] = mapped_column(String(20), server_default='draft')
    __table_args__ = (CheckConstraint("approval_status IN ('draft','approved','rejected')", name='approval'),)


class VerifiedResolution(Created, Base):
    __tablename__ = 'verified_resolutions'
    resolution_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    conversation_id: Mapped[UUID] = mapped_column(ForeignKey('conversations.conversation_id', ondelete='CASCADE'), unique=True)
    employee_id: Mapped[UUID] = mapped_column(ForeignKey('employees.employee_id'))
    revision: Mapped[int] = mapped_column(Integer, server_default='1')
    content: Mapped[str] = mapped_column(Text)
    evidence: Mapped[str] = mapped_column(Text)
    verified: Mapped[bool] = mapped_column(Boolean, server_default=text('false'))


class KnowledgeAudit(Created, Base):
    __tablename__ = 'knowledge_audits'
    audit_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    actor_id: Mapped[UUID | None] = mapped_column(ForeignKey('employees.employee_id', ondelete='SET NULL'))
    entity_id: Mapped[UUID] = mapped_column(Uuid, index=True)
    action: Mapped[str] = mapped_column(String(40))
    details: Mapped[dict] = mapped_column(JSONB)


class KnowledgePublication(Created, Base):
    __tablename__ = 'knowledge_publications'
    publication_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    candidate_id: Mapped[UUID] = mapped_column(ForeignKey('knowledge_candidates.candidate_id'))
    revision: Mapped[int] = mapped_column(Integer)
    status: Mapped[str] = mapped_column(String(16), server_default='queued', index=True)
    gate_active: Mapped[bool] = mapped_column(Boolean, server_default=text('false'))
    payload: Mapped[dict] = mapped_column(JSONB)
    progress: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), onupdate=func.now())
    __table_args__ = (UniqueConstraint('candidate_id','revision'),
        CheckConstraint("status IN ('queued','running','failed','completed')", name='status'),
        Index('uq_knowledge_publication_gate', 'gate_active', unique=True, postgresql_where=text('gate_active = true')))


class EvaluationRun(Created, Base):
    __tablename__ = 'evaluation_runs'
    evaluation_id: Mapped[UUID] = mapped_column(Uuid, primary_key=True, default=uuid4)
    configuration: Mapped[dict] = mapped_column(JSONB)
    metrics: Mapped[dict] = mapped_column(JSONB, server_default=text("'{}'::jsonb"))
    status: Mapped[str] = mapped_column(String(20), server_default='pending')
    completed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (CheckConstraint("status IN ('pending','running','completed','failed')", name='status'),)


class KnowledgeIngestionState(Base):
    __tablename__ = 'knowledge_ingestion_state'
    owner: Mapped[str] = mapped_column(String(100), primary_key=True)
    active_job_id: Mapped[str] = mapped_column(String(64))
    snapshot: Mapped[dict] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class KnowledgeIngestionRun(Base):
    __tablename__ = 'knowledge_ingestion_runs'
    run_id: Mapped[str] = mapped_column(String(64), primary_key=True)
    owner: Mapped[str] = mapped_column(String(100), index=True)
    target_job_id: Mapped[str] = mapped_column(String(64))
    phase: Mapped[str] = mapped_column(String(20))
    plan: Mapped[dict] = mapped_column(JSONB)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    __table_args__ = (CheckConstraint("phase IN ('prepared','sql_committed','completed')", name='phase'),)
