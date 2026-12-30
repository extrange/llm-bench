import pytest

from app import hf_inspect


def test_parse_hf_url():
    repo, quant, selected, revision = hf_inspect.parse_hf_url("https://huggingface.co/ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF")
    assert repo == "ISTA-DASLab/Qwen4-35B-A3B-GSQ-RCO-GGUF"
    assert quant is None and selected is None and revision == "main"
    repo, quant, selected, revision = hf_inspect.parse_hf_url("owner/repo:Q4_K_M")
    assert (repo, quant) == ("owner/repo", "Q4_K_M")
    repo, quant, selected, revision = hf_inspect.parse_hf_url(
        "https://huggingface.co/owner/repo/blob/main/model-Q4_K_M.gguf"
    )
    assert repo == "owner/repo" and selected == "model-Q4_K_M.gguf" and revision == "main"
    with pytest.raises(hf_inspect.HFInspectError):
        hf_inspect.parse_hf_url("https://example.com/owner/repo")


def test_inspect_gguf_groups_quants_and_selects_from_url(monkeypatch):
    def fake_fetch(url, token=""):
        if "/tree/main" in url:
            return [
                {"type": "file", "path": "model-Q4_K_M-00001-of-00002.gguf", "size": 1000},
                {"type": "file", "path": "model-Q4_K_M-00002-of-00002.gguf", "size": 500},
                {"type": "file", "path": "model-Q8_0.gguf", "size": 3000},
                {"type": "file", "path": "mmproj-F16.gguf", "size": 100},
            ]
        if url.endswith("/api/models/acme/Qwen4-35B-A3B-GGUF"):
            return {"id": "acme/Qwen4-35B-A3B-GGUF", "sha": "abc123", "siblings": []}
        if url.endswith("/config.json"):
            return {"max_position_embeddings": 262144}
        raise AssertionError(url)

    monkeypatch.setattr(hf_inspect, "_fetch_json", fake_fetch)
    result = hf_inspect.inspect_hf_repo(
        "https://huggingface.co/acme/Qwen4-35B-A3B-GGUF/blob/main/model-Q8_0.gguf"
    )
    assert result["engine"] == "llama_cpp"
    assert result["model"]["family"] == "Qwen4-35B-A3B"
    assert result["model"]["params_total_b"] == 35.0
    assert result["model"]["params_active_b"] == 3.0
    assert result["model"]["quant"] == "Q8_0"
    assert result["model"]["file_size_bytes"] == 3000
    assert result["provider"]["id"] == "qwen"
    quants = {o["quant"]: o for o in result["quant_options"]}
    assert set(quants) == {"Q4_K_M", "Q8_0"}
    assert quants["Q4_K_M"]["size_bytes"] == 1500
    assert quants["Q4_K_M"]["hf_repo"] == "acme/Qwen4-35B-A3B-GGUF:Q4_K_M"
    assert result["payload"]["preset"]["hf-repo"] == "acme/Qwen4-35B-A3B-GGUF:Q8_0"
    assert result["payload"]["preset"]["ctx-size"] == 262144
    assert result["context_size"] == 262144


def test_inspect_basalt_detects_engine_and_quant(monkeypatch):
    def fake_fetch(url, token=""):
        if "/tree/main" in url:
            return [
                {"type": "file", "path": "Qwen4-35B-A3B-abliterated-MXFP8.basalt", "size": 5000},
                {"type": "file", "path": "Qwen4-35B-A3B-abliterated-NVFP4.basalt", "size": 2000},
            ]
        if url.endswith("/api/models/SC117/Qwen4-35B-A3B-abliterated-Basalt"):
            return {"id": "SC117/Qwen4-35B-A3B-abliterated-Basalt", "sha": "def456", "siblings": []}
        if url.endswith("/config.json"):
            raise hf_inspect.HFInspectError("not found")
        raise AssertionError(url)

    monkeypatch.setattr(hf_inspect, "_fetch_json", fake_fetch)
    result = hf_inspect.inspect_hf_repo("https://huggingface.co/SC117/Qwen4-35B-A3B-abliterated-Basalt")
    assert result["engine"] == "basalt"
    assert result["model"]["family"] == "Qwen4-35B-A3B"
    assert result["provider"]["id"] == "qwen"
    assert result["model"]["quant"] == "NVFP4"
    assert result["model"]["file_path"] == "/var/lib/basalt/models/Qwen4-35B-A3B-abliterated-NVFP4.basalt"
    assert result["payload"]["models"][0]["model"] == result["model"]["file_path"]
    assert any("Basalt pack must exist on atlas" in w for w in result["warnings"])
