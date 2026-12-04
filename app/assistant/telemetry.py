"""Traces da aplicação, exportados por OTLP/HTTP para o Collector.

A captura de conteúdo é decidida pelo ambiente, numa configuração só
(ADR-005): em `production` nenhum conteúdo vai para o trace; em
`development` as mensagens enviadas ao modelo vão, para o suporte
investigar. CPF e salário nunca chegam ao Jaeger em nenhum ambiente:
a aplicação não os captura em produção, e o Collector os redige antes
de exportar (ver `otel/config.yaml`).
"""

from opentelemetry import trace
from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
from opentelemetry.sdk.resources import Resource
from opentelemetry.sdk.trace import TracerProvider
from opentelemetry.sdk.trace.export import BatchSpanProcessor

from . import config


def setup() -> None:
    resource = Resource.create({"service.name": config.OTEL_SERVICE_NAME,
                                "deployment.environment.name": config.APP_ENV})
    provider = TracerProvider(resource=resource)
    exporter = OTLPSpanExporter(endpoint=f"{config.OTEL_EXPORTER_OTLP_ENDPOINT}/v1/traces")
    provider.add_span_processor(BatchSpanProcessor(exporter, schedule_delay_millis=1000))
    trace.set_tracer_provider(provider)


tracer = trace.get_tracer("assistant")


def capture_content() -> bool:
    """Conteúdo (pergunta, mensagens ao modelo, resposta) vai para o trace?

    Só em `development`, para o suporte investigar reclamações. Em
    `production`, os spans carregam só metadados (tenant, origem, uso).
    """
    return config.APP_ENV == "development"
