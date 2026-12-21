"""Phản hồi tổng hợp để kiểm tra hợp đồng, không phải tập vàng nghiệp vụ."""
from copy import deepcopy
import json

from fb_scraper.analysis.ai.responses import catalog

TITLE = 'Ông A, Chủ tịch UBND xã X, và bộ máy hành xử trái pháp luật'
BODY = 'Bài viết nêu nhận định chung về bộ máy, chưa nêu hành vi hay quyết định cụ thể của ông.'
SEGMENTS = [{'source_id': 'title', 'text': TITLE}, {'source_id': 'post', 'text': BODY}]


def reference(segments, source):
    row = next(row for row in catalog(segments) if row['source_id'] == source)
    return {key: row[key] for key in ('source_id', 'quote_id')}


def context(post_id=None):
    return {'post_id': post_id, 'title_context': {'title_text': TITLE, 'title_origin': 'inferred'}}


def result(post_id=None):
    proof = reference(SEGMENTS, 'title')
    return {'post_id': post_id, 'summary': 'Tiêu đề quy trách nhiệm cho ông A; phần thân chưa trình bày căn cứ cụ thể.',
        'scope': 'in_scope', 'title_analysis': {'title_text': TITLE, 'title_origin': 'inferred',
            'sentiment': 'negative', 'body_support': 'not_demonstrated_in_body',
            'explanation': 'Phần thân chưa chứng minh trách nhiệm cá nhân được gợi ra ở tiêu đề.',
            'evidence': dict(proof), 'body_evidence': []},
        'targets': [{'code': 'T5', 'name_as_written': 'Ông A', 'sentiment': 'negative', 'evidence': dict(proof)}],
        'findings': [{'label': 'C5', 'target': 'Ông A', 'evidence': dict(proof), 'source_field': 'title',
            'voice': 'author_endorsed', 'reason': 'Tiêu đề gợi trách nhiệm về hành vi sai phạm.', 'certainty': 'high'}],
        'claims_to_verify': [{'claim': 'Ông A chịu trách nhiệm về hành vi nêu trong tiêu đề.',
            'kind': 'factual', 'status': 'unverified', 'evidence': dict(proof), 'sources_checked': [],
            'verification_needed': 'Cần hành vi cụ thể và tài liệu độc lập.'}],
        'alert': {'decision': 'ALERT', 'priority': 'P2', 'reason': 'Cáo buộc ở tiêu đề cần người duyệt đối chiếu.',
            'negative_content_origin': ['author_endorsed'], 'certainty': 'high'},
        'limitations': ['Chưa có tài liệu kiểm chứng độc lập.'], 'reviewer_questions': ['Căn cứ quy trách nhiệm cá nhân là gì?']}


def neutral(post_id=None):
    value = result(post_id)
    value.update(scope='out_of_scope', targets=[], findings=[], claims_to_verify=[],
                 summary='Không có nhận định tiêu cực thuộc phạm vi.')
    value['title_analysis'] = {'title_text': None, 'title_origin': 'absent', 'sentiment': 'neutral',
        'body_support': 'not_applicable', 'explanation': '', 'evidence': None, 'body_evidence': []}
    value['alert'].update(decision='NO_ALERT', priority='NONE', negative_content_origin=[], reason='Không phát hiện nội dung thuộc tiêu chí.')
    return value


def envelope(value):
    return {'model': 'test-editorial-model', 'choices': [{'finish_reason': 'stop',
            'message': {'content': json.dumps(deepcopy(value), ensure_ascii=False)}}],
            'usage': {'prompt_tokens': 120, 'completion_tokens': 80, 'total_tokens': 200}}
