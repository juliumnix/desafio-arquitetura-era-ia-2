import json
import logging
from contextlib import asynccontextmanager

from fastapi import FastAPI, Header, HTTPException

from . import cache, db, hr, knowledge, llm, retrieval, sanitize, telemetry
from .prompt import build_messages
from .schemas import AskRequest, AskResponse, DocumentRequest

logging.basicConfig(level=logging.INFO, format="%(asctime)s %(levelname)s %(name)s %(message)s")


@asynccontextmanager
async def lifespan(_: FastAPI):
    telemetry.setup()
    db.init()
    knowledge.seed()
    yield


app = FastAPI(title="Vereda RH - assistente", lifespan=lifespan)


def require_tenant(tenant_id: str | None) -> str:
    if not tenant_id:
        raise HTTPException(status_code=401, detail="tenant não identificado")
    return tenant_id


def require_hr(role: str | None) -> None:
    if role != "hr":
        raise HTTPException(status_code=403, detail="apenas o RH da empresa pode gerenciar documentos")


def parse_model_output(text: str) -> tuple[str, list[str]]:
    try:
        data = json.loads(text)
        return str(data["answer"]), [str(s) for s in data.get("sources", [])]
    except (ValueError, KeyError, TypeError):
        return text, []


@app.get("/health")
def health():
    return {"status": "ok"}


@app.post("/ask", response_model=AskResponse)
def ask(body: AskRequest,
        x_tenant_id: str | None = Header(default=None),
        x_employee_id: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    question = body.question
    # Pergunta sobre a situação do próprio colaborador: a resposta depende
    # de quem pergunta e muda quando o hr-fake muda, então ela nunca é
    # servida do cache nem gravada nele (ADR-001, INC-02).
    personal = hr.is_personal(question)
    capture = telemetry.capture_content()

    with telemetry.tracer.start_as_current_span("ask") as span:
        span.set_attribute("app.tenant_id", tenant_id)
        span.set_attribute("app.employee_id", x_employee_id or "")
        if capture:
            span.set_attribute("app.question", question)

        embedding = None
        with telemetry.tracer.start_as_current_span("cache") as cache_span:
            if personal:
                # Pergunta pessoal nunca usa o cache (ADR-001): a etapa
                # existe no trace, mas é registrada como pulada.
                cache_span.set_attribute("app.cache.hit", False)
                cache_span.set_attribute("app.cache.skipped", True)
            else:
                cached = cache.get_exact(tenant_id, question)
                if cached is not None:
                    cache_span.set_attribute("app.cache.hit", True)
                    cache_span.set_attribute("app.cache.type", "exact")
                    span.set_attribute("app.origin", "exact_cache")
                    return {**cached, "origin": "exact_cache"}

                embedding = llm.embed([question])[0]
                semantic = cache.get_semantic(tenant_id, embedding)
                if semantic is not None:
                    response, similarity = semantic
                    cache_span.set_attribute("app.cache.hit", True)
                    cache_span.set_attribute("app.cache.type", "semantic")
                    cache_span.set_attribute("app.semantic_similarity", similarity)
                    span.set_attribute("app.origin", "semantic_cache")
                    span.set_attribute("app.semantic_similarity", similarity)
                    return {**response, "origin": "semantic_cache"}
                cache_span.set_attribute("app.cache.hit", False)

        if embedding is None:
            embedding = llm.embed([question])[0]

        with telemetry.tracer.start_as_current_span("retrieval") as retrieval_span:
            employee = None
            if x_employee_id and personal:
                employee = hr.get_employee(tenant_id, x_employee_id)
            chunks = retrieval.search(tenant_id, embedding)
            retrieval_span.set_attribute("app.retrieval.chunks", len(chunks))

        messages = build_messages(tenant_id, question, chunks, employee)

        with telemetry.tracer.start_as_current_span("model") as model_span:
            model_span.set_attribute("gen_ai.request.model", llm.config.CHAT_MODEL)
            if capture:
                model_span.set_attribute("app.message.system", messages[0]["content"])
                model_span.set_attribute("app.message.user", messages[1]["content"])
            text, usage = llm.chat(messages)
            model_span.set_attribute("gen_ai.usage.input_tokens", usage.get("prompt_tokens", 0))
            model_span.set_attribute("gen_ai.usage.output_tokens", usage.get("completion_tokens", 0))
            model_span.set_attribute(
                "gen_ai.usage.cache_read.input_tokens",
                (usage.get("prompt_tokens_details") or {}).get("cached_tokens", 0))

        answer, cited = parse_model_output(text)
        # Terceira camada da defesa do INC-05 (ADR-004): filtro final na
        # saída do modelo. Se a limpeza esvaziar a resposta, o colaborador
        # recebe "não encontrei", sem o conteúdo hostil.
        answer = sanitize.sanitize_answer(answer)
        if not answer:
            answer, cited = "Não encontrei essa informação nos documentos da sua empresa.", []

        titles = {c["doc_id"]: c["title"] for c in chunks}
        sources = [{"document_id": doc_id, "title": titles[doc_id]} for doc_id in dict.fromkeys(cited)
                   if doc_id in titles]
        response = {"answer": answer, "sources": sources}

        if not personal:
            cache.put_exact(tenant_id, question, response)
            cache.put_semantic(tenant_id, question, embedding, response)

        span.set_attribute("app.origin", "model")
        span.set_attribute("app.total_tokens", usage.get("total_tokens", 0))
        if capture:
            span.set_attribute("app.answer", answer)
        return {**response, "origin": "model"}


@app.get("/admin/documents")
def list_documents(x_tenant_id: str | None = Header(default=None), x_role: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    require_hr(x_role)
    return knowledge.list_documents(tenant_id)


@app.post("/admin/documents")
def publish_document(body: DocumentRequest,
                     x_tenant_id: str | None = Header(default=None),
                     x_role: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    require_hr(x_role)
    knowledge.upsert_document(tenant_id, body.doc_id, body.title, body.content)
    result = {"doc_id": body.doc_id, "reindex": knowledge.reindex(tenant_id)}
    # A base mudou: nenhuma resposta derivada da versão antiga pode
    # sobreviver (ADR-002, INC-03).
    cache.invalidate_tenant(tenant_id)
    return result


@app.delete("/admin/documents/{doc_id}")
def revoke_document(doc_id: str,
                    x_tenant_id: str | None = Header(default=None),
                    x_role: str | None = Header(default=None)):
    tenant_id = require_tenant(x_tenant_id)
    require_hr(x_role)
    if not knowledge.delete_document(tenant_id, doc_id):
        raise HTTPException(status_code=404, detail="documento não encontrado")
    result = {"doc_id": doc_id, "reindex": knowledge.reindex(tenant_id)}
    cache.invalidate_tenant(tenant_id)
    return result
