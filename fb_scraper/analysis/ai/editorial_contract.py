"""Hợp đồng cảnh báo nội dung; tiêu chí/prompt được đóng băng trong từng lượt."""
import hashlib
import json
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, create_model

from fb_scraper.common.paths import PROJECT_ROOT

PROMPT_VERSION = 'editorial-alert-v1'
FILES = ('editorial_rules.json', 'editorial_system_prompt.txt', 'editorial_post_prompt.txt')


class Strict(BaseModel):
    model_config = ConfigDict(extra='forbid', strict=True)


class Reference(Strict):
    source_id: str = Field(min_length=1, max_length=100)
    quote_id: str = Field(min_length=1, max_length=100)


def load():
    try:
        raw = [(PROJECT_ROOT / 'config' / name).read_text(encoding='utf-8-sig') for name in FILES]
        rules = json.loads(raw[0])
        expected = {'targets': {'T'+str(i) for i in range(6)}, 'labels': {'C'+str(i) for i in range(1, 10)},
                    'decisions': {'ALERT', 'CONTEXT_REVIEW', 'NO_ALERT'}, 'priorities': {'P1', 'P2', 'P3', 'NONE'}}
        if rules['version'] != PROMPT_VERSION or any(set(rules[key]) != value for key, value in expected.items()):
            raise ValueError()
        if set(rules['label_to_suggested']) != expected['decisions'] or set(rules['label_to_suggested'].values()) != {'needs_verification','insufficient_data','no_claims'}:
            raise ValueError()
        for name in ('summary_max_characters', 'reason_max_characters', 'max_targets', 'max_findings',
                     'max_claims', 'max_limitations', 'max_questions'):
            if type(rules[name]) is not int or not 1 <= rules[name] <= 4000:
                raise ValueError()
        if any(not value.strip() for value in raw[1:]):
            raise ValueError()
        model(rules)
    except (OSError, ValueError, KeyError, TypeError):
        raise ValueError('Thiếu hoặc sai bộ tiêu chí editorial trong config/. Chưa gọi AI.') from None
    return {'protocol': PROMPT_VERSION, 'rules': rules, 'system_prompt': raw[1], 'post_prompt': raw[2],
            'rules_sha256': hashlib.sha256(raw[0].encode()).hexdigest(), 'temperature': 0,
            'max_tokens': 6500, 'max_requests': 1, 'evidence_validator': 'media-registry-v1'}


def model(rules):
    enum = lambda name: Literal[tuple(rules[name])]
    bounded = lambda maximum: Field(min_length=1, max_length=maximum)
    target = create_model('EditorialTarget', __base__=Strict,
        code=(enum('targets'), ...), name_as_written=(str, Field(min_length=1, max_length=300,
            description='Chép một chuỗi con nguyên văn từ câu có quote_id được chọn trong evidence của chính đối tượng này; không đổi cách viết, không thêm tên hoặc chức vụ từ trí nhớ.')),
        sentiment=(enum('sentiments'), ...), evidence=(Reference, ...))
    finding = create_model('EditorialFinding', __base__=Strict,
        label=(enum('labels'), ...), target=(str, Field(min_length=1,max_length=300,
            description='Chép chính xác targets[i].name_as_written của một đối tượng đã khai báo; không dùng mã T0–T5 hoặc tên khác.')),
        evidence=(Reference, ...),
        source_field=(enum('source_fields'), ...), voice=(enum('voices'), ...),
        reason=(str, bounded(rules['reason_max_characters'])), certainty=(enum('certainty'), ...))
    claim = create_model('EditorialClaim', __base__=Strict,
        claim=(str, bounded(1000)), kind=(enum('claim_kinds'), ...), status=(enum('claim_status'), ...),
        evidence=(Reference, ...), sources_checked=(list[Reference], Field(max_length=5)),
        verification_needed=(str, Field(max_length=1000)))
    title = create_model('EditorialTitle', __base__=Strict,
        title_text=(str | None, Field(max_length=1000)), title_origin=(enum('title_origin'), ...),
        sentiment=(enum('sentiments'), ...), body_support=(enum('body_support'), ...),
        explanation=(str, Field(max_length=rules['reason_max_characters'])),
        evidence=(Reference | None, ...), body_evidence=(list[Reference], Field(max_length=5)))
    alert = create_model('EditorialAlert', __base__=Strict,
        decision=(enum('decisions'), ...), priority=(enum('priorities'), ...),
        reason=(str, bounded(rules['reason_max_characters'])),
        negative_content_origin=(list[enum('voices')], Field(max_length=5)), certainty=(enum('certainty'), ...))
    return create_model('EditorialResult', __base__=Strict,
        post_id=(int | None, ...), summary=(str, bounded(rules['summary_max_characters'])),
        scope=(enum('scope'), Field(description='in_scope chỉ hợp lệ khi targets có ít nhất một T1–T5 với bằng chứng. Nếu targets rỗng hoặc toàn T0, dùng out_of_scope hoặc unclear theo nội dung.')),
        title_analysis=(title, ...),
        targets=(list[target], Field(max_length=rules['max_targets'])),
        findings=(list[finding], Field(max_length=rules['max_findings'])),
        claims_to_verify=(list[claim], Field(max_length=rules['max_claims'])), alert=(alert, ...),
        limitations=(list[str], Field(max_length=rules['max_limitations'])),
        reviewer_questions=(list[str], Field(max_length=rules['max_questions'])))


def response_format(plan):
    schema = model(plan['rules']).model_json_schema()
    return {'type': 'json_schema', 'json_schema': {'name': 'editorial_alert', 'strict': True, 'schema': schema}}
