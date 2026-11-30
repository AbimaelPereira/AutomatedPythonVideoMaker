import shlex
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

    # Studio (motor de render): CLI por subprocess. Default = `uv run` no projeto `studio/` do repo.
    # Pode ter argumentos (separados como em shell), ex.: `/opt/studio/bin/studio`.
    STUDIO_BIN: str = "uv run --quiet --project " + shlex.quote(str(Path(__file__).resolve().parents[3] / "studio")) + " studio"
    STUDIO_TIMEOUT_S: int = 1800
    # `FAKE_STUDIO=1`: executores de render gravam arquivos marcador (testes da API sem FFmpeg).
    FAKE_STUDIO: bool = False
    # `DEBUG_DUMP_INPUT=1`: grava a entrada (stdin) de cada chamada ao studio em `storage/_debug/` (só diagnóstico).
    DEBUG_DUMP_INPUT: bool = False

    @cached_property
    def database_url(self) -> str:
        return (
            f"mysql+pymysql://{quote_plus(self.MYSQL_USER)}:{quote_plus(self.MYSQL_PASS)}"
            f"@{self.MYSQL_HOST}:{self.MYSQL_PORT}/{self.MYSQL_DBNAME}?charset=utf8mb4"
        )


settings = Settings()
