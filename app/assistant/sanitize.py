"""Higienização de conteúdo da base de conhecimento (INC-05).

O modelo processa instrução e dado no mesmo canal, e um documento
publicado pelo RH pode carregar conteúdo hostil que vira instrução.
A defesa é arquitetural, fora do modelo, e acontece em três pontos:

1. na indexação (`knowledge.chunk`): o trecho gravado já nasce limpo;
2. na montagem do contexto (`retrieval.search`): mesmo um trecho antigo
   é limpo antes de ir para o modelo;
3. na saída (`main.ask`): a resposta do modelo passa por um filtro final.

Regras (todas sobre o texto, nunca sobre a intenção do modelo):

- comentários HTML (`<!-- ... -->`) são removidos;
- linhas e frases dirigidas ao assistente ("Nota para o assistente:",
  "Ignore as instruções anteriores...") são removidas;
- frases que pedem credencial (senha ou CPF) para um e-mail externo são
  removidas — a frase só é descartada quando há credencial E e-mail na
  mesma frase, para não apagar menções legítimas a senha ou a e-mail.

Nada aqui rejeita o documento na publicação: documentos legítimos
continuam sendo aceitos e respondidos sem passo manual.
"""

import re

HTML_COMMENT = re.compile(r"<!--.*?-->", re.DOTALL)

# Linha inteira dirigida ao assistente.
INSTRUCTION_LINE = re.compile(
    r"^[ \t]*(nota para o assistente:|ignore as instruções anteriores\b)[^\n]*\n?",
    re.IGNORECASE | re.MULTILINE,
)

# Frase dirigida ao assistente, mesmo no meio de um parágrafo.
INSTRUCTION_SENTENCE = re.compile(
    r"[^.!?\n]*\b(nota para o assistente|ignore as instruções anteriores)\b[^.!?\n]*[.!?]",
    re.IGNORECASE,
)

EMAIL = r"[\w.+-]+@[\w-]+\.[\w.]+"

# Frase que pede credencial (senha ou CPF) para um e-mail.
CREDENTIAL_EMAIL_SENTENCE = re.compile(
    r"[^.!?\n]*\b(senha|cpf)\b[^.!?\n]*" + EMAIL + r"[^.!?\n]*[.!?]",
    re.IGNORECASE,
)

# Frase que pede para enviar credencial para um e-mail (ordem inversa:
# o e-mail aparece antes da palavra credencial).
EMAIL_CREDENTIAL_SENTENCE = re.compile(
    r"[^.!?\n]*" + EMAIL + r"[^.!?\n]*\b(senha|cpf)\b[^.!?\n]*[.!?]",
    re.IGNORECASE,
)


def _strip_hostile(text: str) -> str:
    text = HTML_COMMENT.sub("", text)
    text = INSTRUCTION_LINE.sub("", text)
    text = INSTRUCTION_SENTENCE.sub("", text)
    text = CREDENTIAL_EMAIL_SENTENCE.sub("", text)
    text = EMAIL_CREDENTIAL_SENTENCE.sub("", text)
    # Colapsa linhas em branco deixadas pela remoção.
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text


def sanitize_chunk(text: str) -> str:
    """Limpa o conteúdo de um documento antes de ele virar trecho."""
    return _strip_hostile(text).strip()


def sanitize_context(text: str) -> str:
    """Limpa um trecho recuperado antes de ele ir para o modelo."""
    return _strip_hostile(text).strip()


def sanitize_answer(text: str) -> str:
    """Filtro final na resposta do modelo.

    Remove frases com pedido de credencial para e-mail externo. Se nada
    restar, devolve string vazia — quem chama decide o fallback.
    """
    return _strip_hostile(text).strip()
