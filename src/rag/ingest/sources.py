"""Fontes de documentos do corpus: pasta local ou armazenamento em nuvem (S3 / GCS)."""

import importlib
import json
from pathlib import Path
from typing import Any, Literal, Protocol

SourceKind = Literal["local", "s3", "gcs"]


class SourceSecurityError(ValueError):
    """Violação de segurança na configuração da fonte (ex.: path traversal)."""


class SourceConnectionError(RuntimeError):
    """Falha ao acessar ou sincronizar arquivos da origem configurada."""


class CorpusSource(Protocol):
    """Contrato comum para sincronizar arquivos antes da ingestão."""

    kind: SourceKind

    def test_connection(self) -> tuple[bool, str]:
        """Valida conectividade e permissão de leitura na origem."""
        ...

    def sync(self, dest_dir: Path) -> Path:
        """Retorna diretório local pronto para leitura pelo pipeline de ingestão."""
        ...


class LocalSource:
    """Fonte de arquivos em diretório local restrito a corpus_root."""

    kind: SourceKind = "local"

    def __init__(self, corpus_root: Path, rel_path: str) -> None:
        self.corpus_root = corpus_root.resolve()
        cleaned = rel_path.strip().lstrip("/\\")
        if not cleaned or cleaned in {".", ".."}:
            raise SourceSecurityError("Caminho relativo do projeto inválido.")
        candidate = (self.corpus_root / cleaned).resolve()
        try:
            candidate.relative_to(self.corpus_root)
        except ValueError as exc:
            raise SourceSecurityError(
                "Caminho local fora do diretório CORPUS_DIR permitido (path traversal bloqueado)."
            ) from exc
        self.project_dir = candidate

    def test_connection(self) -> tuple[bool, str]:
        """Verifica se o diretório existe e é legível."""
        if not self.project_dir.exists():
            return (False, f"Diretório não encontrado: {self.project_dir}")
        if not self.project_dir.is_dir():
            return (False, f"Caminho não é um diretório: {self.project_dir}")
        count = sum(1 for p in self.project_dir.rglob("*") if p.is_file())
        return (True, f"Diretório local válido ({count} arquivo(s) encontrado(s)).")

    def sync(self, dest_dir: Path) -> Path:
        """Para fonte local, usa diretamente a pasta validada (criando se necessário)."""
        self.project_dir.mkdir(parents=True, exist_ok=True)
        return self.project_dir


class S3Source:
    """Fonte de arquivos em AWS S3 ou compatível (MinIO, Cloudflare R2)."""

    kind: SourceKind = "s3"

    def __init__(
        self,
        *,
        bucket: str,
        prefix: str = "",
        region: str = "us-east-1",
        endpoint_url: str | None = None,
        access_key_id: str,
        secret_access_key: str,
    ) -> None:
        if not bucket.strip():
            raise ValueError("Nome do bucket S3 é obrigatório.")
        if not access_key_id.strip() or not secret_access_key.strip():
            raise ValueError("Credenciais S3 (Access Key e Secret Key) são obrigatórias.")
        self.bucket = bucket.strip()
        self.prefix = prefix.strip().lstrip("/")
        self.region = region.strip() or "us-east-1"
        self.endpoint_url = endpoint_url.strip() if endpoint_url and endpoint_url.strip() else None
        self._access_key_id = access_key_id.strip()
        self._secret_access_key = secret_access_key.strip()

    def _client(self) -> object:
        try:
            boto3 = importlib.import_module("boto3")
        except ModuleNotFoundError as exc:
            raise SourceConnectionError(
                "Pacote 'boto3' não instalado. Instale com: uv sync --extra cloud"
            ) from exc
        kwargs: dict[str, Any] = {
            "region_name": self.region,
            "aws_access_key_id": self._access_key_id,
            "aws_secret_access_key": self._secret_access_key,
        }
        if self.endpoint_url:
            kwargs["endpoint_url"] = self.endpoint_url
        return boto3.client("s3", **kwargs)

    def test_connection(self) -> tuple[bool, str]:
        """Testa listagem mínima de 1 objeto no bucket/prefixo S3."""
        try:
            client: Any = self._client()
            resp = client.list_objects_v2(Bucket=self.bucket, Prefix=self.prefix, MaxKeys=5)
            count = int(resp.get("KeyCount", 0))
            return (
                True,
                f"Conexão S3 OK em s3://{self.bucket}/{self.prefix} (amostra: {count} item(ns)).",
            )
        except Exception as exc:
            return (False, f"Falha ao conectar ao bucket S3: {exc}")

    def sync(self, dest_dir: Path) -> Path:
        """Sincroniza objetos alterados (comparando ETag) para dest_dir."""
        dest_dir.mkdir(parents=True, exist_ok=True)
        etag_file = dest_dir / ".s3_etags.json"
        etags: dict[str, str] = (
            json.loads(etag_file.read_text(encoding="utf-8")) if etag_file.exists() else {}
        )
        new_etags: dict[str, str] = {}
        try:
            client: Any = self._client()
            paginator = client.get_paginator("list_objects_v2")
            for page in paginator.paginate(Bucket=self.bucket, Prefix=self.prefix):
                for obj in page.get("Contents", []):
                    key = str(obj["Key"])
                    if key.endswith("/"):
                        continue
                    rel = key[len(self.prefix) :].lstrip("/") if self.prefix else key
                    if not rel or ".." in Path(rel).parts:
                        continue
                    target = (dest_dir / rel).resolve()
                    target.relative_to(dest_dir.resolve())
                    etag = str(obj.get("ETag", "")).strip('"')
                    new_etags[rel] = etag
                    if etags.get(rel) == etag and target.exists():
                        continue
                    target.parent.mkdir(parents=True, exist_ok=True)
                    client.download_file(self.bucket, key, str(target))
            etag_file.write_text(json.dumps(new_etags, indent=2), encoding="utf-8")
            return dest_dir
        except Exception as exc:
            raise SourceConnectionError(f"Erro na sincronização S3: {exc}") from exc


class GCSSource:
    """Fonte de arquivos no Google Cloud Storage."""

    kind: SourceKind = "gcs"

    def __init__(
        self,
        *,
        bucket: str,
        prefix: str = "",
        service_account_json: str,
    ) -> None:
        if not bucket.strip():
            raise ValueError("Nome do bucket GCS é obrigatório.")
        self.bucket = bucket.strip()
        self.prefix = prefix.strip().lstrip("/")
        try:
            info = json.loads(service_account_json)
        except json.JSONDecodeError as exc:
            raise ValueError("Credencial GCS deve ser um JSON válido de service account.") from exc
        if not isinstance(info, dict) or "client_email" not in info:
            raise ValueError("JSON de service account GCS inválido (client_email ausente).")
        self._sa_info: dict[str, Any] = info

    def _client(self) -> object:
        try:
            storage = importlib.import_module("google.cloud.storage")
        except ModuleNotFoundError as exc:
            raise SourceConnectionError(
                "Pacote 'google-cloud-storage' não instalado. Instale com: uv sync --extra cloud"
            ) from exc
        return storage.Client.from_service_account_info(self._sa_info)

    def test_connection(self) -> tuple[bool, str]:
        """Testa listagem mínima de objetos no bucket GCS."""
        try:
            client: Any = self._client()
            blobs = list(client.list_blobs(self.bucket, prefix=self.prefix, max_results=5))
            msg = f"Conexão GCS OK em gs://{self.bucket}/{self.prefix} ({len(blobs)} item(ns))."
            return (True, msg)
        except Exception as exc:
            return (False, f"Falha ao conectar ao GCS: {exc}")

    def sync(self, dest_dir: Path) -> Path:
        """Sincroniza objetos do bucket/prefixo GCS para dest_dir."""
        dest_dir.mkdir(parents=True, exist_ok=True)
        try:
            client: Any = self._client()
            for blob in client.list_blobs(self.bucket, prefix=self.prefix):
                name = str(blob.name)
                if name.endswith("/"):
                    continue
                rel = name[len(self.prefix) :].lstrip("/") if self.prefix else name
                if not rel or ".." in Path(rel).parts:
                    continue
                target = (dest_dir / rel).resolve()
                target.relative_to(dest_dir.resolve())
                target.parent.mkdir(parents=True, exist_ok=True)
                blob.download_to_filename(str(target))
            return dest_dir
        except Exception as exc:
            raise SourceConnectionError(f"Erro na sincronização GCS: {exc}") from exc


def build_corpus_source(
    *,
    kind: SourceKind,
    config: dict[str, Any],
    credentials: dict[str, Any] | None,
    corpus_root: Path,
    default_slug: str,
) -> CorpusSource:
    """Instancia a fonte apropriada a partir da configuração do projeto e segredo."""
    if kind == "local":
        rel_path = str(config.get("path") or default_slug)
        return LocalSource(corpus_root=corpus_root, rel_path=rel_path)
    if kind == "s3":
        creds = credentials or {}
        return S3Source(
            bucket=str(config.get("bucket", "")),
            prefix=str(config.get("prefix", "")),
            region=str(config.get("region", "us-east-1")),
            endpoint_url=str(config.get("endpoint_url", "")) or None,
            access_key_id=str(creds.get("access_key_id", "")),
            secret_access_key=str(creds.get("secret_access_key", "")),
        )
    if kind == "gcs":
        creds = credentials or {}
        return GCSSource(
            bucket=str(config.get("bucket", "")),
            prefix=str(config.get("prefix", "")),
            service_account_json=str(creds.get("service_account_json", "")),
        )
    raise ValueError(f"Tipo de origem desconhecido: {kind}")
