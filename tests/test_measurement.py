from app import measurement
from app.atlas import MockAtlas


class FakeResponse:
    def __init__(self, data):
        self._data = data
        self.status_code = 200

    def raise_for_status(self):
        return None

    def json(self):
        return self._data


class FakeClient:
    bodies = []
    decode_tokens = None

    def __init__(self, *args, **kwargs):
        self.kwargs = kwargs

    def __enter__(self):
        return self

    def __exit__(self, *args):
        return False

    def post(self, url, json=None):
        FakeClient.bodies.append(json)
        if json.get("max_tokens") == 1:
            return FakeResponse(
                {
                    "choices": [{"finish_reason": "length"}],
                    "usage": {"prompt_tokens": 1500, "completion_tokens": 1},
                    "timings": {"prompt_n": 1500, "prompt_ms": 1500.0, "predicted_n": 1, "predicted_ms": 10.0},
                }
            )
        generated = FakeClient.decode_tokens if FakeClient.decode_tokens is not None else json.get("max_tokens")
        return FakeResponse(
            {
                "choices": [
                    {
                        "finish_reason": "length" if generated == json.get("max_tokens") else "stop",
                        "message": {"content": "working"},
                    }
                ],
                "usage": {"prompt_tokens": 800, "completion_tokens": generated},
                "timings": {
                    "prompt_n": 800,
                    "prompt_ms": 800.0,
                    "predicted_n": generated,
                    "predicted_ms": 51200.0,
                },
            }
        )


def test_profile_probe_uses_random_prefill_and_fixed_arc_decode(monkeypatch):
    monkeypatch.setattr(measurement.httpx, "Client", FakeClient)
    FakeClient.bodies = []
    FakeClient.decode_tokens = None
    atlas = MockAtlas()
    results = []
    for _ in range(2):
        result = measurement.measure_recipe(
            atlas,
            "http://model/v1",
            "llama_cpp",
            {"preset": {"ctx-size": 4096}},
            1,
            kind="profile",
            label="profile",
        )
        results.append(result)
    assert len(FakeClient.bodies) == 4
    prefill_a, decode_a, prefill_b, decode_b = FakeClient.bodies
    # Prefill probes use different random characters each time.
    assert prefill_a["max_tokens"] == 1
    assert prefill_b["max_tokens"] == 1
    prefill_text_a = prefill_a["messages"][0]["content"]
    prefill_text_b = prefill_b["messages"][0]["content"]
    assert prefill_text_a != prefill_text_b
    assert len(prefill_text_a) >= 1000
    # Decode probes use the same fixed ARC-AGI-2 puzzle prompt and a 10k token cap.
    assert decode_a["max_tokens"] == 10000
    assert "ignore_eos" not in decode_a
    assert decode_a["messages"][0]["content"] == decode_b["messages"][0]["content"]
    assert "puzzle solving competition" in decode_a["messages"][0]["content"]
    assert "exhaustive detail" in decode_a["messages"][0]["content"]
    assert results[0]["decode_tps"] == 10000 / 51.2
    assert results[0]["prefill_tps"] == 1000.0
    assert results[0]["raw"]["request"]["decode"]["decode_tokens"] == 10000
    assert results[0]["raw"]["request"]["decode"]["max_tokens_requested"] == 10000
    assert results[0]["raw"]["request"]["decode"]["arc_task"] == measurement.DECODE_ARC_TASK_SLUG
    assert measurement.DECODE_ARC_TASK_SLUG in results[0]["notes"]


def test_decode_probe_uses_actual_generated_tokens_without_eos_override(monkeypatch):
    monkeypatch.setattr(measurement.httpx, "Client", FakeClient)
    FakeClient.bodies = []
    FakeClient.decode_tokens = 1234
    tps, info = measurement._decode_probe("http://model/v1", 10000)
    assert tps == 1234 / 51.2
    assert info["decode_tokens"] == 1234
    assert info["max_tokens_requested"] == 10000
    assert info["finish_reason"] == "stop"
    assert "ignore_eos" not in FakeClient.bodies[0]
    assert FakeClient.bodies[0]["max_tokens"] == 10000
    FakeClient.decode_tokens = None


def test_decode_probe_caps_requested_tokens(monkeypatch):
    monkeypatch.setattr(measurement.httpx, "Client", FakeClient)
    FakeClient.bodies = []
    FakeClient.decode_tokens = None
    measurement._decode_probe("http://model/v1", 25000)
    assert FakeClient.bodies[0]["max_tokens"] == 10000
    assert "ignore_eos" not in FakeClient.bodies[0]


def test_max_context_measurement_skips_throughput_probe(monkeypatch):
    def fail_client(*args, **kwargs):
        raise AssertionError("max_context measurement should not probe throughput")

    monkeypatch.setattr(measurement.httpx, "Client", fail_client)
    result = measurement.measure_recipe(
        MockAtlas(),
        "http://model/v1",
        "llama_cpp",
        {"preset": {"ctx-size": 4096}},
        1,
        kind="max_context",
        label="max-context",
    )
    assert result["prefill_tps"] is None
    assert result["decode_tps"] is None
    assert "VRAM/load captured" in result["notes"]
