"""Final round: configured AI servers. Contract tests against MOCK servers (tests/server_mocks.py): they show
that the program speaks each protocol and fails safely, not that a real vendor or gateway was reached."""

from __future__ import annotations

import datetime
import ipaddress
import json
import socket
import ssl
import sys
import threading
import time
from dataclasses import replace

import pytest
import server_mocks as mocks

from gearinspect.ai import profiles as pf
from gearinspect.ai import remote
from gearinspect.ai.http_client import HttpClient
from gearinspect.ai.outgoing import Anonymizer
from gearinspect.ai.provider import AICancelled, AIError
from gearinspect.ai.settings import AISettings
from gearinspect.app import offline_guard, secret_store

KEY = "k-test-123456789"
SCHEMA = {"type": "object", "required": ["reply"], "properties": {
    "reply": {"type": "string", "maxLength": 50}, "ids": {"type": "array", "maxItems": 3, "items": {"type": "string"}}}}


@pytest.fixture(autouse=True)
def _clean():
    remote._REFUSED.clear()  # noqa: SLF001
    secret_store._session.clear()  # noqa: SLF001
    yield
    secret_store._session.clear()  # noqa: SLF001


@pytest.fixture
def serve():
    servers = []

    def start(handler, **kw):
        servers.append(mocks.MockServer(handler, **kw))
        return servers[-1]

    yield start
    for s in servers:
        s.close()


def profile(kind, server, **kw):
    base = {"anthropic_compatible": "", "ollama_server": ""}.get(kind, "/v1")
    values = {"name": "Mock", "base_url": f"http://127.0.0.1:{server.port}{base}", "model": "model-a",
              "context_tokens": 16384, "max_answer_tokens": 1000, "timeout_s": 10.0, "preview": False, **kw}
    return pf.check(replace(pf.new_profile(kind), **values))


def ask(p, **kw):
    return remote.build(p, KEY).generate_json("sys", "question", SCHEMA, **kw)


# -- protocols -----------------------------------------------------------------------------------------
def test_anthropic_messages_contract(serve):
    s = serve(mocks.anthropic(lambda b: {"reply": "ok"}))
    provider = remote.build(profile("anthropic_compatible", s), KEY)
    assert provider.generate_json("sys", "question", SCHEMA) == {"reply": "ok"}
    sent = s.posts[0]
    assert sent["path"] == "/v1/messages" and sent["headers"]["anthropic-version"] == "2023-06-01"
    body = sent["body"]
    assert body["system"] == "sys" and body["max_tokens"] == 1000 and "temperature" not in body
    schema = body["output_config"]["format"]["schema"]
    assert schema["additionalProperties"] is False and "maxItems" not in json.dumps(schema)
    assert "maxLength" not in json.dumps(schema)
    assert provider.last_metrics["prompt_tokens"] == 120 and provider.last_metrics["answer_tokens"] == 30
    status = provider.health()
    assert status.available and [m.name for m in status.models] == ["model-a", "model-b"]
    assert status.models[0].context_tokens == 200000 and status.models[0].max_output_tokens == 32000


@pytest.mark.parametrize("stop,code", [("max_tokens", "AI_ANSWER_TOO_LONG"), ("refusal", "AI_REFUSED"),
                                       ("schema_enforcement_failed", "AI_INVALID_RESPONSE"),
                                       ("model_context_window_exceeded", "AI_CONTEXT_FULL")])
def test_an_unfinished_anthropic_answer_is_never_used(serve, stop, code):
    s = serve(mocks.anthropic(lambda b: {"reply": "half"}, stop=stop))
    with pytest.raises(AIError) as e:
        ask(profile("anthropic_compatible", s))
    assert e.value.code == code


def test_openai_chat_contract_and_embeddings(serve):
    s = serve(mocks.openai_chat(lambda b: {"reply": "ok"}))
    p = profile("openai_compatible", s, sharing=pf.SHARE_PASSAGES)
    provider = remote.build(p, KEY)
    assert provider.generate_json("sys", "q", SCHEMA) == {"reply": "ok"}
    body = s.posts[0]["body"]
    assert body["response_format"]["type"] == "json_schema" and body["temperature"] == 0
    assert provider.embed(["ab", "abcd"]) == [[2.0, 1.0], [4.0, 1.0]]  # order restored by index
    assert provider.installed_models()[0].context_tokens == 16384
    with pytest.raises(AIError, match="AI_SHARING_FORBIDS"):
        remote.build(replace(p, sharing=pf.SHARE_VALUES), KEY).embed(["x"])


def test_a_missing_feature_does_not_stop_the_others(serve):
    """A server without structured output and with another name for the answer limit still answers."""
    s = serve(mocks.openai_chat(lambda b: "```json\n{\"reply\": \"ok\"}\n```", schema=False,
                                limit="max_completion_tokens"))
    provider = remote.build(profile("openai_compatible", s), KEY)
    assert provider.generate_json("sys", "q", SCHEMA) == {"reply": "ok"}
    last = s.posts[-1]["body"]
    assert "response_format" not in last and "JSON schema" in last["messages"][0]["content"]
    count = len(s.posts)
    provider.generate_json("sys", "q", SCHEMA)
    assert len(s.posts) == count + 1  # what the server refuses is remembered


def test_openai_responses_and_ollama_contracts(serve):
    s = serve(mocks.openai_responses(lambda b: {"reply": "r"}))
    assert ask(profile("corporate", s, protocol=pf.OPENAI_RESPONSES, path="/responses")) == {"reply": "r"}
    body = s.posts[0]["body"]
    assert body["store"] is False and body["text"]["format"]["type"] == "json_schema"
    o = serve(mocks.ollama(lambda b: {"reply": "o"}))
    p = profile("ollama_server", o, sharing=pf.SHARE_RECORDS)
    assert ask(p) == {"reply": "o"} and o.posts[0]["body"]["options"]["num_ctx"] == 16384
    assert remote.build(p).embed(["x"]) == [[1.0, 0.0]]


def test_every_kind_has_a_client_and_no_model_name_is_built_in():
    for kind in pf.KINDS:
        p = pf.new_profile(kind, "x")
        assert p.model == "" and p.protocol in remote.PROTOCOLS and p.auth in remote.AUTH
        assert p.sharing == pf.SHARE_RECORDS if p.place == pf.LOCAL else p.anonymize and p.preview
    assert pf.new_profile("anthropic").sharing == pf.SHARE_SUMMARY


# -- failures --------------------------------------------------------------------------------------------
def test_a_wrong_key_is_reported_without_the_key(serve):
    s = serve(mocks.anthropic(lambda b: {}))
    provider = remote.build(profile("anthropic_compatible", s), "sk-wrong-000111222333")
    with pytest.raises(AIError) as e:
        provider.generate_json("s", "q", SCHEMA)
    assert e.value.code == "AI_KEY_REJECTED" and "sk-wrong" not in str(e.value)
    assert "sk-wrong" not in json.dumps(provider.calls)
    assert provider.health().reason == "AI_KEY_REJECTED"


@pytest.mark.parametrize("answer,code", [
    ((302, {}, {"Location": "https://elsewhere.example/v1"}), "AI_REDIRECT_REFUSED"),
    ((200, b"<!DOCTYPE html><html>Sign in</html>", {"Content-Type": "text/html"}), "AI_WEB_PAGE"),
    ((403, {"error": {"message": "no"}}), "AI_ACCESS_DENIED"),
    ((404, {"error": {"message": "model x does not exist"}}), "AI_MODEL_NOT_FOUND"),
    ((404, b"nope"), "AI_PATH_NOT_FOUND"),
    ((500, {"error": "boom"}), "AI_SERVER_ERROR"),
    ((200, b"not json"), "AI_INVALID_RESPONSE"),
    ((429, {"error": "slow"}, {"Retry-After": "600"}), "AI_RATE_LIMIT"),
])
def test_server_errors_have_stable_codes(serve, answer, code):
    s = serve(lambda *_a: answer)
    with pytest.raises(AIError) as e:
        ask(profile("openai_compatible", s))
    assert e.value.code == code


def test_a_busy_server_is_asked_again_and_a_redirect_is_not_followed(serve):
    answers = [(429, {"error": "slow"}, {"Retry-After": "0"}),
               (200, {"choices": [{"message": {"content": '{"reply": "ok"}'}}]})]
    s = serve(lambda *_a: answers.pop(0))
    assert ask(profile("openai_compatible", s)) == {"reply": "ok"} and len(s.requests) == 2
    other = serve(lambda *_a: (200, {}))
    r = serve(lambda *_a: (307, {}, {"Location": f"http://127.0.0.1:{other.port}/v1/chat/completions"}))
    with pytest.raises(AIError, match="AI_REDIRECT_REFUSED"):
        ask(profile("openai_compatible", r))
    assert other.requests == []


def test_timeout_cancel_and_a_dead_server(serve):
    s = serve(mocks.openai_chat(lambda b: {"reply": "late"}))
    s.delay = 3
    started = time.monotonic()
    with pytest.raises(AIError, match="AI_TIMEOUT"):
        ask(profile("openai_compatible", s), timeout=0.6)
    with pytest.raises(AICancelled):
        ask(profile("openai_compatible", s), cancel=lambda: time.monotonic() - started > 1.0)
    assert time.monotonic() - started < 2.5
    with socket.socket() as free:
        free.bind(("127.0.0.1", 0))
        port = free.getsockname()[1]
    p = replace(profile("openai_compatible", s), base_url=f"http://127.0.0.1:{port}/v1")
    with pytest.raises(AIError, match="AI_UNREACHABLE"):
        ask(p)


# -- encryption and proxy ------------------------------------------------------------------------------
@pytest.fixture(scope="module")
def certificates(tmp_path_factory):
    x509 = pytest.importorskip("cryptography.x509")
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID

    folder = tmp_path_factory.mktemp("tls")
    now = datetime.datetime.now(datetime.timezone.utc)

    def name(text):
        return x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, text)])

    ca_key, key = ec.generate_private_key(ec.SECP256R1()), ec.generate_private_key(ec.SECP256R1())

    def build(subject, public, extension, critical):
        return (x509.CertificateBuilder().subject_name(name(subject)).issuer_name(name("Synthetic CA"))
                .public_key(public).serial_number(x509.random_serial_number())
                .not_valid_before(now - datetime.timedelta(days=1)).not_valid_after(now + datetime.timedelta(days=2))
                .add_extension(extension, critical).sign(ca_key, hashes.SHA256()))

    ca = build("Synthetic CA", ca_key.public_key(), x509.BasicConstraints(True, None), True)
    leaf = build("mock", key.public_key(), x509.SubjectAlternativeName(
        [x509.IPAddress(ipaddress.ip_address("127.0.0.1")), x509.DNSName("ai.example.internal")]), False)
    pem = serialization.Encoding.PEM
    (folder / "ca.pem").write_bytes(ca.public_bytes(pem))
    (folder / "server.pem").write_bytes(leaf.public_bytes(pem) + key.private_bytes(
        pem, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()))
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    context.load_cert_chain(folder / "server.pem")
    return context, str(folder / "ca.pem")


def test_certificates_are_checked_and_a_company_ca_can_be_added(serve, certificates, tmp_path):
    context, ca = certificates
    s = serve(mocks.openai_chat(lambda b: {"reply": "ok"}), tls=context)
    p = replace(profile("openai_compatible", s), base_url=f"https://127.0.0.1:{s.port}/v1")
    with pytest.raises(AIError, match="AI_CERTIFICATE_INVALID"):
        ask(p)
    assert s.requests == []  # neither the key nor the question was sent
    assert ask(replace(p, ca_file=ca)) == {"reply": "ok"}
    bad = tmp_path / "bad.pem"
    bad.write_text("nothing")
    with pytest.raises(AIError, match="AI_CA_FILE_INVALID"):
        ask(replace(p, ca_file=str(bad)))


def test_the_company_proxy_gets_no_key_and_no_data(serve, certificates):
    context, ca = certificates
    s = serve(mocks.openai_chat(lambda b: {"reply": "ok"}), tls=context)
    proxy = serve(lambda *_a: (500, {}))
    proxy.tunnel = ("127.0.0.1", s.port)
    p = replace(profile("openai_compatible", s), base_url="https://ai.example.internal/v1", ca_file=ca,
                proxy=f"http://127.0.0.1:{proxy.port}", proxy_user="user")
    offline_guard.install()
    assert remote.build(p, KEY, "proxy-password").generate_json("s", "secret question", SCHEMA) == {"reply": "ok"}
    [seen] = proxy.requests
    assert seen["path"] == "ai.example.internal:443" and seen["headers"]["proxy-authorization"].startswith("Basic ")
    assert KEY not in json.dumps(seen) and "secret question" not in json.dumps(seen)
    proxy.tunnel = None
    with pytest.raises(AIError, match="AI_PROXY_AUTH"):
        ask(p)


# -- the offline guard ------------------------------------------------------------------------------------
def test_the_guard_opens_for_one_host_in_one_thread_only(request):
    offline_guard.install()
    real = dict(offline_guard._REAL)  # noqa: SLF001
    request.addfinalizer(lambda: (offline_guard._REAL.update(real), offline_guard.uninstall()))  # noqa: SLF001
    offline_guard._REAL["getaddrinfo"] = lambda host, port, *a, **k: [  # noqa: SLF001
        (socket.AF_INET, socket.SOCK_STREAM, 6, "", ("192.0.2.10", port))]
    with pytest.raises(offline_guard.NetworkBlockedError):
        socket.getaddrinfo("ai.example.internal", 443)
    with offline_guard.permitted("ai.example.internal", 443):
        assert socket.getaddrinfo("ai.example.internal", 443)
        assert offline_guard._permitted("192.0.2.10", 443)  # noqa: SLF001
        for host, port in (("ai.example.internal", 80), ("other.example", 443)):
            with pytest.raises(offline_guard.NetworkBlockedError):
                socket.getaddrinfo(host, port)
        with pytest.raises(offline_guard.NetworkBlockedError):
            socket.create_connection(("192.0.2.11", 443), timeout=0.1)
        seen = []
        thread = threading.Thread(target=lambda: seen.append(
            offline_guard._permitted("ai.example.internal", 443)))  # noqa: SLF001
        thread.start()
        thread.join()
        assert seen == [False]
    assert not offline_guard._permitted("ai.example.internal", 443)  # noqa: SLF001


def test_proxy_variables_of_the_computer_are_ignored(serve, monkeypatch):
    s = serve(mocks.openai_chat(lambda b: {"reply": "ok"}))
    monkeypatch.setenv("HTTP_PROXY", "http://192.0.2.1:9")
    monkeypatch.setenv("HTTPS_PROXY", "http://192.0.2.1:9")
    assert ask(profile("openai_compatible", s)) == {"reply": "ok"}


# -- profiles, modes, policy ---------------------------------------------------------------------------------
@pytest.mark.parametrize("change,code", [
    ({"base_url": "http://ai.example.internal/v1"}, "AI_HTTPS_REQUIRED"),
    ({"base_url": "ftp://x"}, "AI_ADDRESS_INVALID"),
    ({"base_url": "https://user:pw@ai.example.internal"}, "AI_ADDRESS_INVALID"),
    ({"headers": {"X-Api-Token": "abc"}}, "AI_HEADER_SECRET"),
    ({"headers": {"X-A": "a\r\nB: c"}}, "AI_HEADER_INVALID"),
    ({"path": "v1"}, "AI_PATH_INVALID"), ({"name": " "}, "AI_PROFILE_NAME_MISSING"),
    ({"protocol": "bedrock"}, "AI_PROTOCOL_UNSUPPORTED"), ({"proxy": "socks5://x"}, "AI_PROXY_INVALID"),
    ({"place": "LOCAL"}, "AI_ENDPOINT_NOT_LOCAL"), ({"ca_file": "/missing.pem"}, "AI_CA_FILE_MISSING"),
    ({"max_answer_tokens": 30000}, "AI_ANSWER_LIMIT_INVALID"),
])
def test_unsafe_or_unclear_profiles_are_refused(change, code):
    good = replace(pf.new_profile("corporate", "Kurum"), base_url="https://ai.example.internal/v1", model="m")
    assert pf.check(good).host == "ai.example.internal"
    with pytest.raises(AIError) as e:
        pf.check(replace(good, **change))
    assert e.value.code == code


def test_the_mode_and_the_company_policy_decide(tmp_path):
    internal = replace(pf.new_profile("corporate", "K"), base_url="https://ai.example.internal/v1")
    external = replace(pf.new_profile("anthropic", "C"), sharing=pf.SHARE_RECORDS, preview=False, anonymize=False)
    free = pf.Policy()
    for p, mode in ((internal, "LOCAL"), (external, "LOCAL"), (external, "INTERNAL")):
        with pytest.raises(AIError, match="AI_MODE_FORBIDS"):
            pf.usable(p, mode, free)
    assert pf.usable(internal, "INTERNAL", free) and pf.usable(external, "EXTERNAL", free)
    file = tmp_path / "ai_policy.json"
    file.write_text(json.dumps({"allow_external": False, "allowed_hosts": ["ai.example.internal"]}))
    policy = pf.load_policy([file])
    assert pf.usable(internal, "INTERNAL", policy)
    with pytest.raises(AIError, match="AI_POLICY_FORBIDS"):
        pf.usable(external, "EXTERNAL", policy)
    with pytest.raises(AIError, match="AI_POLICY_FORBIDS_HOST"):
        pf.usable(replace(internal, base_url="https://other.example"), "INTERNAL", policy)
    file.write_text(json.dumps({"max_sharing": "values", "require_preview": True, "require_anonymize": True}))
    limited = pf.usable(external, "EXTERNAL", pf.load_policy([file]))
    assert (limited.sharing, limited.preview, limited.anonymize) == ("values", True, True)
    for broken in ("{", json.dumps({"allow_externl": False}), json.dumps({"allow_external": "no"}), "[]"):
        file.write_text(broken)
        policy = pf.load_policy([file])
        assert policy.broken and not policy.allow_internal and not policy.allow_external
    assert pf.usable(pf.new_profile("lm_studio", "L"), "LOCAL", policy)  # this computer is never affected


# -- keys ------------------------------------------------------------------------------------------------------
def test_a_key_belongs_to_one_host_and_is_never_written_to_the_data_folder(s2_context, serve):
    ctx, service = s2_context
    s = serve(mocks.anthropic(lambda b: {"reply": "ok"}))
    p = profile("anthropic_compatible", s)
    service.save_ai_profile(p, secret=KEY)
    try:
        assert service.has_ai_key(p.id) and service.ai_profiles() == [p]
        service.save_ai_settings(AISettings(enabled=True, mode="INTERNAL", chat_profile=p.id))
        assert service.ai_provider().generate_json("s", "q", SCHEMA) == {"reply": "ok"}
        backup = service.create_backup()
        for root in (ctx.paths.root, backup.path):
            for file in root.rglob("*"):
                if file.is_file():
                    assert KEY.encode() not in file.read_bytes(), file
        service.save_ai_profile(replace(p, base_url="https://other.example"))
        assert service.ai_status().reason == "AI_KEY_FOR_OTHER_HOST"
    finally:
        service.delete_ai_profile(p.id)
    assert not service.has_ai_key(p.id) and service.ai_settings().chat_profile == ""


@pytest.mark.skipif(sys.platform != "win32", reason="Windows Credential Manager")
def test_windows_credential_manager_keeps_the_key():
    name = "test/pytest"
    try:
        assert secret_store.save(name, "gizli-ığü-123", host="A.example") is True
        assert not secret_store._session  # noqa: SLF001
        assert secret_store.load(name, host="a.example") == "gizli-ığü-123"
        with pytest.raises(secret_store.SecretError):
            secret_store.load(name, host="b.example")
        with pytest.raises(secret_store.SecretError):
            secret_store.save(name, "x" * 3000, host="a.example")
    finally:
        secret_store.delete(name)
    assert not secret_store.exists(name)


def test_error_texts_are_scrubbed():
    client = HttpClient("https://x.example", secrets=("abc-secret-key",))
    assert client.scrub("bad abc-secret-key and sk-ant-0123456789abcdef") == "bad *** and ***"


# -- names --------------------------------------------------------------------------------------------------------
def test_names_are_replaced_and_restored_and_numbers_stay():
    a = Anonymizer([("PARCA", "AB-1234-01"), ("PARCA", "AB-1234"), ("MUSTERI", "Örnek Havacılık"), ("SERI", "124")])
    text = "ab-1234-01 (AB-1234), Örnek Havacılık; 12.4 µm, 124.5, 1240, S/N 124, rapor_7.pdf, a.b@example.com"
    hidden = a.hide(text)
    for name in ("1234", "Havacılık", "rapor_7", "example.com", "S/N 124"):
        assert name not in hidden
    assert "12.4 µm" in hidden and "124.5" in hidden and "1240" in hidden
    assert a.restore({"x": [hidden]}) == {"x": [text]}


# -- service ---------------------------------------------------------------------------------------------------------
def _choose(service, p, mode="INTERNAL", **kw):
    service.save_ai_profile(p, secret=KEY)
    service.save_ai_settings(AISettings(enabled=True, mode=mode, chat_profile=p.id, **kw))


def test_a_failing_server_is_never_replaced_by_another_one(s2_context, serve, write_report):
    from test_ai import FakeOllama

    _ctx, service = s2_context
    fake = FakeOllama()
    try:
        run = service.analyze_pdf(write_report("nok", "tr")).run
        s = serve(lambda *_a: (500, {"error": "down"}))
        p = profile("openai_compatible", s)
        _choose(service, p, endpoint=fake.endpoint, model="qwen-test:4b")
        answer = service.ask_assistant("Bu parça neden uygunsuz?", "tr", scope_run=str(run.id))
        assert answer.origin == "DETERMINISTIC" and answer.fallback_reason.startswith("AI_SERVER_ERROR")
        assert not [r for r in fake.requests if r["path"] == "/api/chat"]
        service.save_ai_settings(replace(service.ai_settings(), chat_profile=""))
        assert type(service.ai_provider()).__name__ == "OllamaProvider"
    finally:
        fake.close()


def test_the_comment_through_a_server_is_anonymous_approved_and_remembers_its_model(s2_context, serve, write_report):
    _ctx, service = s2_context
    run = service.analyze_pdf(write_report("nok", "tr")).run

    def answer(body):
        prompt = json.dumps(body, ensure_ascii=False)
        assert "report_" not in prompt  # the file name never leaves
        ids = body["output_config"]["format"]["schema"]["properties"]["select"]["items"]["enum"]
        return {"select": ids[:1], "assessment": [
            {"topic": "observation", "text": "Ölçümlerin bir bölümü sınırın dışında kalıyor."},
            {"topic": "possible_cause", "text": "Diş 77 kesinlikle takım aşınmasından bozulmuş."},
            {"topic": "check", "text": "Parça kabul edilebilir."}]}

    s = serve(mocks.anthropic(answer))
    p = profile("anthropic_compatible", s, preview=True, sharing=pf.SHARE_VALUES)
    _choose(service, p)
    automatic = service.comment_on_run(str(run.id), "tr", trigger="AUTO", author="automatic")
    assert automatic.status == "SKIPPED" and automatic.reason.startswith("AI_APPROVAL_REQUIRED")
    assert s.posts == []
    shown = []
    service.approve_outgoing = lambda item: shown.append(item) or False
    refused = service.comment_on_run(str(run.id), "tr", trigger="MANUAL", author="Test")
    assert refused.reason.startswith("AI_NOT_APPROVED") and s.posts == []
    service.approve_outgoing = lambda item: shown.append(item) or True
    done = service.comment_on_run(str(run.id), "tr", trigger="MANUAL", author="Test")
    assert done.status == "DONE" and done.model == "model-a"
    assert done.settings["provider"] == "Mock" and done.settings["protocol"] == "anthropic"
    assert done.run_id == str(run.id) and KEY not in json.dumps(done.settings)
    assert s.posts[0]["body"]["messages"][0]["content"][0]["text"] == shown[-1].prompt  # sent as shown
    view = dict(done.sections)["model_view"]
    assert view == ("Değerlendirme: Ölçümlerin bir bölümü sınırın dışında kalıyor.",)  # the rest was rejected
    # changing the model keeps the earlier comments
    service.delete_ai_profile(p.id)
    assert [c.id for c in service.run_commentaries(str(run.id))][-1] == done.id


def test_only_what_the_profile_allows_is_sent(s2_context, serve, write_report):
    _ctx, service = s2_context
    run = service.analyze_pdf(write_report("nok", "tr")).run
    s = serve(mocks.anthropic(lambda b: {"select": [], "assessment": []}))
    p = profile("anthropic_compatible", s, sharing=pf.SHARE_SUMMARY)
    _choose(service, p)
    service.ask_assistant("Raporu detaylı yorumla", "tr", scope_run=str(run.id))
    summary = s.posts[-1]["body"]["messages"][0]["content"][0]["text"]
    assert "RESULTS OF THE PROGRAM" not in summary
    service.save_ai_profile(replace(p, sharing=pf.SHARE_VALUES))
    service.ask_assistant("Raporu detaylı yorumla", "tr", scope_run=str(run.id))
    assert "RESULTS OF THE PROGRAM" in s.posts[-1]["body"]["messages"][0]["content"][0]["text"]


def test_the_default_is_offline_and_old_settings_load_unchanged(s2_context):
    ctx, service = s2_context
    assert AISettings().mode == "LOCAL" and service.ai_profiles() == []
    file = ctx.paths.root / "settings" / "ai.json"  # as build 88 wrote it
    file.parent.mkdir(exist_ok=True)
    file.write_text(json.dumps({"enabled": True, "endpoint": "http://127.0.0.1:11434", "model": "qwen3.5:4b",
                                "embedding_model": "bge-m3"}))
    s = service.ai_settings()
    assert (s.enabled, s.model, s.embedding_model, s.mode, s.chat_profile) == (
        True, "qwen3.5:4b", "bge-m3", "LOCAL", "")
    with pytest.raises(AIError, match="AI_PROFILE_MISSING"):
        service.save_ai_settings(replace(s, chat_profile="gone"))


def test_labels_with_two_digits_are_turned_back_to_the_right_name():
    codes = [f"XY-{n}00" for n in range(1, 13)]
    a = Anonymizer([("PARCA", c) for c in codes])
    hidden = a.hide(" ".join(codes))
    assert "[PARCA-1]" in hidden and "[PARCA-12]" in hidden and "XY-" not in hidden
    assert a.restore(hidden) == " ".join(codes)
    assert a.restore(hidden.replace("[", "").replace("]", "")) == " ".join(codes)  # a model may drop the brackets
    assert a.restore("[PARCA-99]") == "[PARCA-99]"  # a label nobody gave stays visible
