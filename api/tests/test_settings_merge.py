from app.contents.settings import deep_merge


def test_dict_recursivo():
    r = deep_merge({"a": {"x": 1, "y": 2}, "b": 1}, {"a": {"y": 3, "z": 4}})
    assert r == {"a": {"x": 1, "y": 3, "z": 4}, "b": 1}


def test_lista_substitui():
    assert deep_merge({"l": [1, 2, 3]}, {"l": [9]}) == {"l": [9]}


def test_null_remove_herdado():
    assert deep_merge({"a": 1, "b": {"c": 1}}, {"a": None, "b": {"c": None}}) == {"b": {}}


def test_null_sem_heranca_e_camadas_vazias():
    assert deep_merge(None, {"a": None, "b": 1}, {}, None) == {"b": 1}


def test_ordem_das_camadas():
    assert deep_merge({"v": 1}, {"v": 2}, {"v": 3}) == {"v": 3}


def test_nao_muta_entrada():
    base = {"a": {"x": 1}}
    deep_merge(base, {"a": {"x": 2}})
    assert base == {"a": {"x": 1}}
