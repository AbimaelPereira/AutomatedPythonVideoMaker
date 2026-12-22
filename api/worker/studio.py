"""Chamada à CLI do studio (subprocess). stdout = uma linha JSON; código de saída mapeia o erro."""

import json
import os
import shlex
import signal
import subprocess
from pathlib import Path

from app.core.config import settings

# Sem retry: entrada inválida (2), arquivo faltando (3), recurso não suportado (5).
NO_RETRY_CODES = {2, 3, 5}

STUDIO_PROJECT = Path(__file__).resolve().parents[2] / "studio"  # raiz do repo / studio


def studio_argv() -> list[str]:
    """Prefixo do comando do studio. `STUDIO_BIN` explícito tem prioridade (sem fallback); senão o venv
    `studio/.venv/bin/studio` (rápido, sem `uv` a cada chamada) se existir; senão `uv run` no projeto."""
    if settings.STUDIO_BIN:
        return shlex.split(settings.STUDIO_BIN)
    venv = STUDIO_PROJECT / ".venv" / "bin" / "studio"
    if venv.is_file():
        return [str(venv)]
    return ["uv", "run", "--quiet", "--project", str(STUDIO_PROJECT), "studio"]


class StudioError(RuntimeError):
    def __init__(self, cmd: str, code: int, message: str, error: str | None = None):
        # o estouro de texto precisa ser reconhecível no `scene.error`, e a `message` do studio não repete o nome
        detail = f"{error}: {message}" if error == "text_overflow" and not message.startswith(error) else message
        super().__init__(f"studio {cmd} exit {code}: {detail}")
        self.cmd, self.code, self.error, self.message = cmd, code, error, message

    @property
    def retryable(self) -> bool:
        return self.code not in NO_RETRY_CODES


def run_studio(cmd: str, args: list[str], stdin: dict | None = None) -> dict:
    """Roda `studio <cmd> <args>` (`stdin` = JSON de entrada, p/ `--input -`); devolve o JSON do stdout (`ok: true`) ou levanta `StudioError`.
    Toda chamada leva `--work-dir STUDIO_CACHE_DIR` (cache persistente de hashes entre jobs)."""
    settings.STUDIO_CACHE_DIR.mkdir(parents=True, exist_ok=True)
    argv = [*studio_argv(), cmd, "--work-dir", str(settings.STUDIO_CACHE_DIR), *args]
    try:
        proc = subprocess.Popen(
            argv, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, start_new_session=True,
            stdin=subprocess.PIPE if stdin is not None else None,
        )
    except OSError as e:
        raise StudioError(cmd, 1, f"não foi possível executar {argv[0]!r}: {e}") from e
    try:
        payload = json.dumps(stdin, ensure_ascii=False) if stdin is not None else None
        out, err = proc.communicate(input=payload, timeout=settings.STUDIO_TIMEOUT_S)
    except subprocess.TimeoutExpired:
        os.killpg(proc.pid, signal.SIGKILL)
        proc.communicate()
        raise StudioError(cmd, 4, f"timeout após {settings.STUDIO_TIMEOUT_S}s", "timeout") from None
    data = None
    for line in reversed(out.strip().splitlines()):
        try:
            data = json.loads(line)
            break
        except ValueError:
            continue
    if proc.returncode == 0 and isinstance(data, dict) and data.get("ok"):
        return data
    if isinstance(data, dict) and not data.get("ok", True):
        raise StudioError(cmd, proc.returncode or int(data.get("code", 1)), data.get("message", ""), data.get("error"))
    tail = (err or out).strip()[-500:]
    raise StudioError(cmd, proc.returncode or 1, f"saída inesperada do studio: {tail}", "internal")
