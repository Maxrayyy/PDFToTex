"""Kimi must use the configured OpenAI-compatible client in every stage."""
from types import SimpleNamespace

import openai
import pytest

from lexoid.core.utils import get_api_provider_for_model
from lexoid.cli import resolve_api_provider
from lexoid.core.parse_type.llm_parser import create_response
from texopt.optimization.syntax_repair import LLMSyntaxRepairer


@pytest.mark.parametrize('model', ['kimi-k3.1-pro', 'kimi/kimi-k3.1-pro'])
def test_kimi_recognition_uses_openai_client(monkeypatch, model):
    monkeypatch.setenv('KIMI_THINKING', 'disabled')
    requests = []

    def complete(**kwargs):
        requests.append(kwargs)
        return SimpleNamespace(usage=None, choices=[SimpleNamespace(
            message=SimpleNamespace(content='recognized'), finish_reason='stop')])

    monkeypatch.setattr(openai, 'OpenAI', lambda **kwargs: SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=complete))))
    provider = resolve_api_provider(model)
    assert provider == get_api_provider_for_model(model)
    response = create_response(
        provider, model, user_prompt='Recognize this page',
        image_url='data:image/png;base64,test', max_tokens=8192)
    assert response['response'] == 'recognized'
    assert requests[0]['model'] == model
    assert requests[0]['max_tokens'] == 8192
    assert 'max_completion_tokens' not in requests[0]
    assert requests[0]['extra_body'] == {'thinking': {'type': 'disabled'}}


@pytest.mark.parametrize('model', ['kimi-k3.1-pro', 'kimi/kimi-k3.1-pro'])
def test_kimi_syntax_repair_uses_openai_transport(tmp_path, monkeypatch, model):
    monkeypatch.setenv('OPENAI_API_KEY', 'openai-test-key')
    monkeypatch.delenv('ANTHROPIC_API_KEY', raising=False)
    repairer = LLMSyntaxRepairer(tmp_path / 'cache.json', model, max_retries=0)
    called = []
    monkeypatch.setattr(repairer, '_call_openai',
                        lambda prompt: called.append('openai') or '{"edits": []}')
    monkeypatch.setattr(repairer, '_call_anthropic',
                        lambda prompt: pytest.fail('Kimi routed to Anthropic'))
    repairer._call(1, 1, 1, 'text\n')
    assert called == ['openai']
    assert repairer.api_key == 'openai-test-key'


def test_kimi_syntax_request_uses_compatible_token_parameter(tmp_path, monkeypatch):
    import json
    from texopt.optimization import syntax_repair

    def respond(request, timeout, **kwargs):
        body = json.loads(request.data)
        assert body['max_tokens'] == 30000
        assert 'max_completion_tokens' not in body
        return {'choices': [{'message': {'content': '{"edits": []}'}}]}

    monkeypatch.setattr(syntax_repair, 'request_json', respond)
    repairer = LLMSyntaxRepairer(tmp_path / 'cache.json', 'kimi-k3.1-pro', api_key='test')
    assert repairer._call_openai('repair') == '{"edits": []}'


@pytest.mark.parametrize('model', ['kimi-k3.1-pro', 'gpt-6-sol'])
def test_profile_thinking_option_reaches_only_kimi_raw_requests(monkeypatch, model):
    import io
    import json
    import urllib.request
    from texopt.core.model_telemetry import request_json

    monkeypatch.setenv('KIMI_THINKING', 'disabled')

    def respond(request, timeout):
        body = json.loads(request.data)
        assert body['model'] == model
        assert body['max_tokens'] == 8192
        if model.startswith('kimi'):
            assert body['thinking'] == {'type': 'disabled'}
        else:
            assert 'thinking' not in body
        return io.BytesIO(b'{"choices": []}')

    monkeypatch.setattr(urllib.request, 'urlopen', respond)
    request = urllib.request.Request('https://provider.example/v1/chat/completions',
        data=json.dumps({'model': model, 'max_tokens': 8192}).encode())
    request_json(request, 60, stage='reconcile', model=model)


def test_kimi_output_controls_reach_actual_request(monkeypatch):
    monkeypatch.setenv('KIMI_TEMPERATURE', '0.6')
    monkeypatch.setenv('KIMI_OUTPUT_INSTRUCTION', 'Output final TeX only.')
    requests = []

    def complete(**kwargs):
        requests.append(kwargs)
        return SimpleNamespace(usage=None, choices=[SimpleNamespace(
            message=SimpleNamespace(content='recognized'), finish_reason='stop')])

    monkeypatch.setattr(openai, 'OpenAI', lambda **kwargs: SimpleNamespace(
        chat=SimpleNamespace(completions=SimpleNamespace(create=complete))))
    create_response('openai', 'kimi-k3.1-pro', system_prompt='Recognize.',
                    user_prompt='page', max_tokens=8192)
    extra = requests[0]['extra_body']
    assert extra['temperature'] == 0.6
    assert extra['messages'][0]['content'].endswith('Output final TeX only.')
    from lexoid.core.model_config import openai_extra_body
    assert openai_extra_body('gpt-6-sol', requests[0]['messages']) == {}
