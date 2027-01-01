from app import reasoning


def test_llama_effort_prefers_max_then_xhigh():
    assert reasoning._llama_effort_from_template("{% if reasoning_effort == 'max' %}") == "max"
    assert reasoning._llama_effort_from_template("{% if reasoning_effort == 'xhigh' %}") == "xhigh"
    assert reasoning._llama_effort_from_template("{{ reasoning_effort }}") == "max"
    assert reasoning._llama_effort_from_template("no effort here") is None


def test_request_fields_modes():
    assert reasoning.request_fields({"mode": "top_level", "value": "xhigh"}) == {"reasoning_effort": "xhigh"}
    assert reasoning.request_fields({"mode": "chat_template_kwargs", "value": "max"}) == {
        "reasoning_effort": "max",
        "chat_template_kwargs": {"reasoning_effort": "max"},
    }
    assert reasoning.request_fields({"mode": "none", "value": None}) == {}


def test_merge_request_fields_preserves_existing_kwargs():
    body = {"chat_template_kwargs": {"current_date": ""}, "reasoning_effort": "low"}
    reasoning.merge_request_fields(body, {"reasoning_effort": "max", "chat_template_kwargs": {"reasoning_effort": "max"}})
    assert body["reasoning_effort"] == "max"
    assert body["chat_template_kwargs"] == {"current_date": "", "reasoning_effort": "max"}


def test_resolve_max_effort_reads_basalt_supported_efforts(monkeypatch):
    class Response:
        status_code = 200

        def json(self):
            return {"data": [{"reasoning": {"supported_efforts": ["xhigh", "high", "none"]}}]}

    class Client:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url):
            return Response()

    monkeypatch.setattr(reasoning.httpx, "Client", Client)
    result = reasoning.resolve_max_effort("basalt", "http://model/v1")
    assert result["mode"] == "top_level"
    assert result["value"] == "xhigh"


def test_resolve_max_effort_queries_router_props_with_model_alias(monkeypatch):
    requested = []

    class Response:
        def __init__(self, status_code, payload):
            self.status_code = status_code
            self._payload = payload

        def json(self):
            return self._payload

    class Client:
        def __init__(self, *args, **kwargs):
            pass

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def get(self, url):
            requested.append(url)
            if url.endswith("/v1/models"):
                return Response(200, {"data": [{"id": "local"}]})
            if url.endswith("/props?model=local"):
                return Response(200, {"chat_template": "{% if reasoning_effort == 'xhigh' %}"})
            return Response(400, {"error": "model is required"})

    monkeypatch.setattr(reasoning.httpx, "Client", Client)
    result = reasoning.resolve_max_effort("llama_cpp", "http://model:8080/v1")
    assert result["mode"] == "chat_template_kwargs"
    assert result["value"] == "xhigh"
    assert result["source"] == "llama.cpp chat template"
    assert "http://model:8080/props?model=local" in requested
