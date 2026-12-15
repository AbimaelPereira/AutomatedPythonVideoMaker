---
paths:
  - "studio/tests/**"
---
# studio: testes

## Fixtures e golden

- `tests/fixtures/` é uma raiz de storage em miniatura (fonte Inter da marca `default`, PNG alpha, jpg, mp4 2 s, wav); regenerar binários: `python tests/make_fixtures.py` (só áudio: `--audio`), resolved: `python tests/gen_resolved.py`.
- Golden de quadro por PSNR >= 35 dB (depende da versão do ffmpeg/libass; regravar com `--update-golden` ao trocar de versão).
- `tests/test_e2e_transitions.py`: 3 cenas, misturas dissolve e wipeleft + intro fade preto + outro fadewhite, duração = soma N - 2T, narração da cena 2 em N1-T, mux.
