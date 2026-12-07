"""LangSmith + OpenTelemetry wiring. Nothing here is claimed to work until a real trace is verified."""
import logging
import os
from app.config import get_settings

log = logging.getLogger("omnimind.obs")


def configure_langsmith() -> dict:
    s = get_settings()
    if s.langsmith_tracing and s.langsmith_api_key:
        os.environ["LANGSMITH_TRACING"] = "true"
        os.environ["LANGSMITH_API_KEY"] = s.langsmith_api_key
        os.environ["LANGSMITH_PROJECT"] = s.langsmith_project
        # legacy names still read by some langchain versions
        os.environ["LANGCHAIN_TRACING_V2"] = "true"
        os.environ["LANGCHAIN_API_KEY"] = s.langsmith_api_key
        os.environ["LANGCHAIN_PROJECT"] = s.langsmith_project
        return {"enabled": True, "project": s.langsmith_project}
    os.environ["LANGSMITH_TRACING"] = "false"
    return {"enabled": False, "reason": "LANGSMITH_TRACING=false or LANGSMITH_API_KEY missing"}


def traceable(name: str, run_type: str = "chain"):
    """langsmith.traceable if available, else a no-op decorator."""
    try:
        from langsmith import traceable as _t
        return _t(name=name, run_type=run_type)
    except Exception:
        return lambda f: f


def configure_otel(app, engine=None) -> dict:
    s = get_settings()
    if not s.otel_enabled:
        return {"enabled": False}
    try:
        from opentelemetry import trace
        from opentelemetry.sdk.resources import Resource
        from opentelemetry.sdk.trace import TracerProvider
        from opentelemetry.sdk.trace.export import BatchSpanProcessor
        provider = TracerProvider(resource=Resource.create({"service.name": "omnimind-ai"}))
        if s.otel_exporter_otlp_endpoint:
            from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
            provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter(endpoint=s.otel_exporter_otlp_endpoint)))
        trace.set_tracer_provider(provider)
        from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
        FastAPIInstrumentor.instrument_app(app)
        if engine is not None:
            from opentelemetry.instrumentation.sqlalchemy import SQLAlchemyInstrumentor
            SQLAlchemyInstrumentor().instrument(engine=engine)
        from opentelemetry.instrumentation.redis import RedisInstrumentor
        RedisInstrumentor().instrument()
        from opentelemetry.instrumentation.httpx import HTTPXClientInstrumentor
        HTTPXClientInstrumentor().instrument()
        return {"enabled": True, "exporter": "otlp" if s.otel_exporter_otlp_endpoint else "none (spans not exported)"}
    except Exception as e:
        log.warning("OpenTelemetry setup failed: %s", e)
        return {"enabled": False, "error": str(e)}
