from openjarvis.engine.ollama import _is_ollama_cloud_tag


def test_cloud_proxied_tags_are_not_local_models():
    assert _is_ollama_cloud_tag(
        {"name": "gpt-oss:120b-cloud", "remote_model": "gpt-oss:120b"}
    )
    assert _is_ollama_cloud_tag({"name": "qwen3-coder:480b-cloud"})
    assert _is_ollama_cloud_tag(
        {"name": "x:1b", "remote_host": "https://ollama.com:443"}
    )


def test_local_tags_are_kept():
    assert not _is_ollama_cloud_tag({"name": "llama3.2:3b", "size": 2019393189})
