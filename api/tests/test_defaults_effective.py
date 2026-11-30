from app.contents.defaults import output_size, system_defaults
from app.contents.settings import effective

OUT = {"ratio": "9:16", "quality": "high"}


def test_output_size():
    assert output_size("9:16", "high") == (1080, 1920)
    assert output_size("16:9", "medium") == (1280, 720)
    assert output_size("1:1", "low") == (480, 480)
    assert output_size("4:5", "high") == (1080, 1350)
    assert output_size("2:3", "high") == (1080, 1620)


def test_safe_area_por_ratio():
    assert system_defaults({"ratio": "9:16"})["placement"]["safe_area"]["bottom"] == 240
    assert system_defaults({"ratio": "16:9"})["placement"]["safe_area"]["bottom"] == 40


def test_imagem_sem_tts_subtitle_transitions():
    assert set(system_defaults(OUT, "image")) == {"placement"}  # sem audio também


def test_ordem_das_camadas():
    st, sc, _ = effective(
        {"subtitle": {"font_size": 70}, "output": OUT},  # marca + pedido
        OUT,
        {"subtitle": {"font_size": 80, "color": "#111111"}},  # capítulo
        {"subtitle": {"font_size": 90}, "narration": "oi", "duration": 2},  # cena
    )
    assert st["subtitle"]["font_size"] == 90 and st["subtitle"]["color"] == "#111111"
    assert st["subtitle"]["stroke_width"] == 4  # default do sistema
    assert sc == {"narration": "oi", "duration": 2}  # config separada da cena


def test_tts_default_sem_voz():
    st, _, _ = effective({}, OUT, None, {"narration": "x"})
    assert st["tts"] == {"provider": "edge", "rate": "+15%", "pitch": "+0Hz"}


def test_troca_de_provider_nao_herda_campos_do_outro():
    st, _, _ = effective({"tts": {"provider": "edge", "voice": "a", "rate": "+5%"}}, OUT, None,
                      {"tts": {"provider": "polly", "voice": "Camila"}})
    assert st["tts"] == {"provider": "polly", "voice": "Camila", "engine": "neural"}


def test_nao_muta_entrada():
    content = {"subtitle": {"font_size": 70}}
    effective(content, OUT, None, {"subtitle": {"font_size": 1}})
    assert content == {"subtitle": {"font_size": 70}}


def test_subtitle_style_max_words_default_e_merge():
    st, _, _ = effective({}, OUT, None, {"narration": "x"})
    assert st["subtitle"]["style"] == "classic" and st["subtitle"]["max_words"] == 3
    st, _, _ = effective({"subtitle": {"style": "karaoke"}}, OUT, {"subtitle": {"max_words": 5}}, {"narration": "x"})
    assert st["subtitle"]["style"] == "karaoke" and st["subtitle"]["max_words"] == 5


def test_transitions_default_desligado_e_sem_junction():
    st, _, _ = effective({}, OUT, None, {"narration": "x"})
    assert st["transitions"]["duration"] == 0 and st["transitions"]["intro"]["duration"] == 0
    assert "junction" not in st
