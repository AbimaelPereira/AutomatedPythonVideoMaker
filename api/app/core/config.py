from functools import cached_property
from pathlib import Path
from urllib.parse import quote_plus

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Lê `api/.env`. Variáveis de ambiente têm prioridade sobre o arquivo."""

    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    MYSQL_HOST: str = "127.0.0.1"
    MYSQL_PORT: int = 3306
    MYSQL_USER: str
    MYSQL_PASS: str
    MYSQL_DBNAME: str

    ENVIRONMENT: str = "development"

    # Object storage local (raiz do monorepo). Assets ficam em `assets/` dentro dele.
    STORAGE_DIR: Path = Path(__file__).resolve().parents[3] / "storage"

    # Geradores (prepare). `FAKE_GENERATORS=1` troca todos por stubs determinísticos (testes/CI).
    FAKE_GENERATORS: bool = False
    # Whisper/Kokoro rodam num venv isolado (numpy 2 + torch), chamados por subprocesso.
    WHISPER_MODEL: str = "base"
    WHISPER_PYTHON: Path = Path(__file__).resolve().parents[2] / ".venv-whisper" / "bin" / "python"
    # Credenciais (todas opcionais; só o provedor usado exige a sua).
    GOOGLE_APPLICATION_CREDENTIALS: str | None = None  # service account (Google TTS e Veo/Vertex)
    GCP_PROJECT: str | None = None
    GCP_LOCATION: str = "us-central1"
    AWS_ACCESS_KEY_ID: str | None = None
    AWS_SECRET_ACCESS_KEY: str | None = None
    AWS_REGION: str = "us-east-1"
    GEMINI_API_KEY: str | None = None
    MODELSCOPE_TOKEN: str | None = None
    POLLINATIONS_API_TOKEN: str | None = None
    HTML_ANIM_WORKERS: int = 4

    # Studio (motor de render): CLI por subprocess. Vazio = `studio/.venv/bin/studio` se existir, senão
    # `uv run --project studio studio` (ver `worker/studio.py:studio_argv`). Explícito = usado sem fallback.
    # Pode ter argumentos (separados como em shell), ex.: `/opt/studio/bin/studio`.
    STUDIO_BIN: str | None = None
    STUDIO_TIMEOUT_S: int = 1800
    # Cache persistente do studio (`--work-dir`: hashes de PNG/APNG, font_scale). Limpeza no worker (`cleanup.py`).
    STUDIO_CACHE_DIR: Path = Path(__file__).resolve().parents[3] / "storage" / "_studio_cache"
    STUDIO_CACHE_MAX_AGE_D: int = 7  # arquivo sem uso há mais de N dias sai (0 = desliga)
    STUDIO_CACHE_MAX_MB: int = 2048  # acima disso, remove os mais antigos (LRU por mtime)
    # `FAKE_STUDIO=1`: executores de render gravam arquivos marcador (testes da API sem FFmpeg).
    FAKE_STUDIO: bool = False
    # `DEBUG_DUMP_INPUT=1`: grava a entrada (stdin) de cada chamada ao studio em `storage/_debug/` (só diagnóstico).
    DEBUG_DUMP_INPUT: bool = False

    # Worker: threads de jobs (cada uma com sessão própria; `--concurrency` sobrescreve).
    WORKER_CONCURRENCY: int = 1
    # Disco: espaço livre mínimo (MB) além do estimado para o próximo render/concat/mux.
    WORKER_MIN_FREE_MB: int = 500
    # Limpeza: apaga storage/contents/<uid> sem alteração há mais de N horas (0 = desliga).
    CLEANUP_MAX_AGE_H: int = 24
    CLEANUP_INTERVAL_MIN: int = 60

    # Geração IA avulsa (`/generations`): arquivo apagado N dias após terminar (0 = não expira).
    GENERATIONS_TTL_DAYS: int = 3
    # Threads do worker que processam gerações avulsas (fila = app_ai_generations).
    GENERATIONS_CONCURRENCY: int = 1

    # Publicação (YouTube pelo worker local; Instagram pelo Cloudflare Worker `publisher/`).
    # `FAKE_PUBLISHERS=1`: Google, Meta, R2 e publisher trocados por fakes em memória (testes).
    FAKE_PUBLISHERS: bool = False
    APP_SECRET_KEY: str | None = None  # Fernet: tokens das contas no MySQL
    GOOGLE_OAUTH_CLIENT_ID: str | None = None
    GOOGLE_OAUTH_CLIENT_SECRET: str | None = None
    PUBLISHER_URL: str | None = None
    PUBLISHER_API_KEY: str | None = None
    PUBLISHER_TOKEN_KEY: str | None = None  # base64 de 32 bytes; = segredo TOKEN_KEY do Worker
    PUBLISHER_WINDOW_DAYS: int = 7
    R2_ACCOUNT_ID: str | None = None
    R2_ACCESS_KEY_ID: str | None = None
    R2_SECRET_ACCESS_KEY: str | None = None
    R2_BUCKET: str = "general"
    YOUTUBE_CHUNK_MB: int = 8  # múltiplo de 256 KiB
    YOUTUBE_UPLOAD_BUDGET_S: float = 30  # por volta do worker; depois devolve a vez aos jobs de render

    @cached_property
    def database_url(self) -> str:
        return (
            f"mysql+pymysql://{quote_plus(self.MYSQL_USER)}:{quote_plus(self.MYSQL_PASS)}"
            f"@{self.MYSQL_HOST}:{self.MYSQL_PORT}/{self.MYSQL_DBNAME}?charset=utf8mb4"
        )


settings = Settings()
