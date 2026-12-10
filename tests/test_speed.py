"""Speed fixes measured on Kali (i5-8500 VM, 6 vCPU, qwen2.5-coder:1.5b): Ollama's default thread count gave
3.3 tok/s, half the CPUs 22.7 tok/s. OMNI therefore sends num_thread = half the CPUs unless told otherwise."""
from agent.llm import ChatReply, OllamaClient, is_local
from agent.loop import Agent
from agent.tools import Toolbox


def sent_options(monkeypatch, **kw):
    kw.setdefault("base_url", "http://127.0.0.1:11434")
    client = OllamaClient(model="m:1", **kw)
    seen = {}

    def fake_post(path, payload):
        seen.update(payload)
        return {"message": {"content": "ok"}, "eval_count": 2, "eval_duration": 10**8}
    monkeypatch.setattr(client, "_post", fake_post)
    client.chat([{"role": "user", "content": "hi"}], [])
    return seen["options"]


def test_num_thread_defaults_to_half_the_cpus(monkeypatch):
    monkeypatch.delenv("OMNI_NUM_THREAD", raising=False)
    monkeypatch.setattr("os.cpu_count", lambda: 6)
    assert sent_options(monkeypatch)["num_thread"] == 3


def test_num_thread_env_override_and_zero_means_ollama_default(monkeypatch):
    monkeypatch.setenv("OMNI_NUM_THREAD", "4")
    assert sent_options(monkeypatch)["num_thread"] == 4
    monkeypatch.setenv("OMNI_NUM_THREAD", "0")
    assert "num_thread" not in sent_options(monkeypatch)


def test_single_cpu_still_gets_one_thread(monkeypatch):
    monkeypatch.delenv("OMNI_NUM_THREAD", raising=False)
    monkeypatch.setattr("os.cpu_count", lambda: 1)
    assert sent_options(monkeypatch)["num_thread"] == 1


def test_tokens_per_second_not_absurd_for_one_token(tmp_path):
    events = []
    agent = Agent(None, Toolbox(tmp_path), sink=events.append)
    reply = ChatReply(content="x")
    reply.usage = {"gen_tokens": 1, "prompt_tokens": 900, "gen_ns": 1}
    agent._metrics(3, reply, 1.22)
    rate = [e for e in events if e.kind == "metrics"][0].data["tokens_per_s"]
    assert rate < 1000


def test_remote_ollama_gets_no_guessed_thread_count(monkeypatch):
    monkeypatch.delenv("OMNI_NUM_THREAD", raising=False)
    monkeypatch.setattr("os.cpu_count", lambda: 16)
    assert "num_thread" not in sent_options(monkeypatch, base_url="http://192.168.1.50:11434")
    assert "num_thread" not in sent_options(monkeypatch, base_url="http://kali.lan:11434")


def test_env_override_applies_to_remote_too(monkeypatch):
    monkeypatch.setenv("OMNI_NUM_THREAD", "3")
    assert sent_options(monkeypatch, base_url="http://192.168.1.50:11434")["num_thread"] == 3


def test_loopback_address_forms():
    for url in ("http://localhost:11434", "http://127.0.0.1:11434", "127.0.0.1:11434", "http://[::1]:11434",
                "http://127.0.0.2", "HTTP://LOCALHOST"):
        assert is_local(url), url
    for url in ("http://192.168.1.5:11434", "http://10.0.0.2", "http://example.com", "http://[2001:db8::1]:11434",
                "http://localhost.evil.com", ""):
        assert not is_local(url), url
