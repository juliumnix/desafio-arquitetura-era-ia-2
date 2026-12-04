from . import config, db, sanitize


def search(tenant_id: str, embedding: list[float], k: int = config.RETRIEVAL_TOP_K) -> list[dict]:
    """Os k trechos da base da empresa mais próximos da pergunta."""
    vector = db.vector_literal(embedding)
    with db.connect() as conn:
        rows = conn.execute(
            "SELECT doc_id, title, content, 1 - (embedding <=> %s::vector) AS similarity FROM chunks "
            "WHERE tenant_id = %s ORDER BY embedding <=> %s::vector LIMIT %s",
            (vector, tenant_id, vector, k),
        ).fetchall()
    # Segunda camada da defesa do INC-05 (ADR-004): mesmo um trecho
    # gravado antes da correção é limpo antes de ir para o modelo.
    return [{"doc_id": r[0], "title": r[1],
             "content": sanitize.sanitize_context(r[2]), "similarity": float(r[3])}
            for r in rows]
