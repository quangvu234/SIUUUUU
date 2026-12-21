"""Đối chiếu tham chiếu nguồn và tính cảnh báo nội dung; không chấm điểm tài khoản."""
import json

from . import contracts, responses
from .editorial_inputs import source_field


def fail(message, code='response_schema'):
    from .client import AIError
    raise AIError(message+' Chưa lưu kết quả.', code)


def resolve(reference, segments, *, kb=False):
    if reference is None:
        return None
    value = reference.model_dump() if hasattr(reference, 'model_dump') else reference
    if value['source_id'].startswith('kb:') != kb:
        fail('Loại nguồn trích dẫn không đúng vai trò.', 'evidence_source')
    wrapper = {'intent': 'other', 'topics': ['other'], 'suggested_label': 'no_claims', 'claims': [],
               'reason': 'Đối chiếu nguồn.', 'evidence': [value], 'missing_information': []}
    try:
        checked = contracts.validate(json.dumps(wrapper, ensure_ascii=False), segments)['evidence'][0]
    except contracts.ResponseValidationError as error:
        fail(str(error), error.code)
    return {**checked, 'quote_id': value['quote_id']}


def checked(parsed, segments, context, plan):
    value, rules = parsed.model_dump(), plan['rules']
    if value['post_id'] != context.get('post_id'):
        fail('AI trả post_id không khớp bài đang phân tích.')
    for item in [*value['limitations'], *value['reviewer_questions']]:
        if not isinstance(item, str) or not 1 <= len(item) <= 1000:
            fail('Giới hạn hoặc câu hỏi người duyệt không hợp lệ.')
    evidence = []

    def proof(reference, kb=False):
        result = resolve(reference, segments, kb=kb)
        if result:
            evidence.append(result)
        return result

    targets = {}
    for target in value['targets']:
        checked_proof = proof(target['evidence'])
        if responses.source_quote(target['name_as_written'], checked_proof['quote']) is None:
            fail('Tên đối tượng không xuất hiện nguyên văn trong bằng chứng.', 'evidence_reference')
        if target['name_as_written'] in targets:
            fail('AI trả nhiều đối tượng cùng tên, cần làm rõ ngữ cảnh.')
        target.update(evidence=checked_proof['quote'], source_id=checked_proof['source_id'], proof=checked_proof)
        targets[target['name_as_written']] = target
    title = value['title_analysis']
    expected = context.get('title_context', {'title_text': None, 'title_origin': 'absent'})
    if title['title_text'] != expected['title_text'] or title['title_origin'] != expected['title_origin']:
        fail('AI tự tạo hoặc sửa tiêu đề so với đầu vào.')
    title['evidence'] = proof(title['evidence'])
    title['body_evidence'] = [proof(ref) for ref in title['body_evidence']]
    if expected['title_origin'] == 'absent':
        if title['evidence'] or title['body_support'] != 'not_applicable':
            fail('Bài không có tiêu đề nhưng AI tự đánh giá bằng chứng tiêu đề.')
    elif not title['evidence'] or title['evidence']['source_id'] != 'title':
        fail('Tiêu đề cần bằng chứng từ nguồn title.', 'evidence_reference')
    if any(source_field(item['source_id']) != 'text' for item in title['body_evidence']):
        fail('Căn cứ phần thân phải trích từ phần thân, không từ tiêu đề hay KB.', 'evidence_reference')
    if title['body_support'] in {'supported_in_body', 'partially_supported'} and not title['body_evidence']:
        fail('Nhận định phần thân có căn cứ nhưng thiếu trích dẫn phần thân.', 'evidence_reference')
    limitations = []
    if context.get('truncated'):
        limitations.append('Đầu vào đã bị cắt. Kết quả chỉ áp dụng cho phần nội dung được gửi.')
        if title['body_support'] == 'not_demonstrated_in_body':
            title['body_support'] = 'unclear'
            title['explanation'] = 'Đầu vào đã bị cắt; chưa thể đánh giá đầy đủ căn cứ trong phần thân.'
    shared = (context.get('post_context') or {}).get('is_shared')
    if shared:
        limitations.append('Chưa tách chắc chắn lời dẫn của người chia sẻ và nội dung bài gốc.')
    for finding in value['findings']:
        if finding['target'] not in targets:
            fail('Phát hiện tham chiếu đối tượng không tồn tại.', 'evidence_reference')
        checked_proof = proof(finding['evidence'])
        if source_field(checked_proof['source_id']) != finding['source_field']:
            fail('Phát hiện gán sai loại nguồn bằng chứng.', 'evidence_source')
        if shared and finding['voice'] == 'author_endorsed' and finding['source_field'] != 'author_comment_on_share':
            finding['voice'] = 'unclear'
        if finding['label'] == 'C9' and finding['voice'] in {'quoted_only', 'reported_event', 'rejected_by_author'}:
            fail('C9 không được dùng cho nội dung chỉ trích dẫn, đưa tin hoặc phản bác.')
        finding.update(evidence=checked_proof['quote'], source_id=checked_proof['source_id'], proof=checked_proof)
    references = {item['source_id']: item for item in context.get('kb_snapshot', {}).get('items', [])}
    claims = []
    for item in value['claims_to_verify']:
        checked_proof = proof(item['evidence'])
        verified = []
        for reference in item['sources_checked']:
            source = proof(reference, kb=True)
            metadata = references.get(source['source_id'])
            if not metadata or not metadata.get('approval_id'):
                fail('Nguồn kiểm chứng chưa được nhập, duyệt và gửi cho model.', 'evidence_reference')
            verified.append({**source, **{key: metadata.get(key) for key in
                ('title', 'source_url', 'revision', 'content_sha256', 'approval_id', 'approved_by')}})
        if item['status'] in {'supported', 'contradicted'} and not verified:
            fail('AI xác nhận hỗ trợ/bác bỏ nhưng chưa trích nguồn đối chiếu đã đọc.', 'evidence_reference')
        item.update(evidence=checked_proof['quote'], source_id=checked_proof['source_id'],
                    proof=checked_proof, sources_checked=verified)
        claims.append({**checked_proof, 'statement': item['claim'], 'claim_type': item['kind'],
                       'verification_status': item['status'], 'sources_checked': verified})
    alert = value['alert']
    relevant = [item for item in value['findings'] if targets[item['target']]['code'] != 'T0'
                and targets[item['target']]['sentiment'] in {'negative', 'mixed'}]
    if alert['decision'] == 'ALERT' and (not relevant or value['scope'] != 'in_scope'):
        fail('ALERT cần phát hiện tiêu cực có bằng chứng gắn với T1–T5.')
    if alert['decision'] == 'NO_ALERT' and (value['findings'] or alert['priority'] != 'NONE'):
        fail('NO_ALERT phải có findings rỗng và priority=NONE.')
    if alert['decision']=='NO_ALERT' and any(target['code']!='T0' and target['sentiment'] in {'negative','mixed'} for target in value['targets']):
        fail('NO_ALERT mâu thuẫn với nhận định tiêu cực đã gắn rõ với đối tượng trong phạm vi.')
    if alert['decision'] != 'NO_ALERT' and alert['priority'] == 'NONE':
        fail('Cảnh báo hoặc yêu cầu ngữ cảnh cần một mức ưu tiên.')
    if value['scope'] == 'in_scope' and not any(item['code'] != 'T0' for item in value['targets']):
        fail('Phạm vi in_scope cần đối tượng công vụ có bằng chứng.')
    voices = list(dict.fromkeys(item['voice'] for item in value['findings']))
    if any(voice in {'quoted_only', 'rejected_by_author'} and voice not in alert['negative_content_origin'] for voice in voices):
        fail('Cảnh báo thiếu thông tin phân biệt trích dẫn/phản bác.')
    proposed_priority = alert['priority']
    priority = 'NONE' if alert['decision'] == 'NO_ALERT' else 'P3'
    if alert['decision'] == 'ALERT':
        if any(item['label'] == 'C9' and item['voice'] == 'author_endorsed'
               and item['certainty'] in {'high', 'medium'} for item in relevant):
            priority = 'P1'
        elif any(item['label'] == 'C5' and item['certainty'] in {'high', 'medium'} for item in relevant):
            priority = 'P2'
    alert.update(priority=priority, negative_content_origin=voices)
    if context.get('truncated') or shared:
        alert['certainty'] = 'low'
    if any(row.get('location') for row in segments):
        limitations.append('Ảnh/video được đọc qua OCR hoặc phiên âm; chưa xác nhận danh tính hay toàn bộ cảnh quay.')
    if context.get('media_coverage',{}).get('without_text'):
        limitations.insert(0,'Còn video/âm thanh chưa có văn bản; nhận định chỉ dựa trên caption và phần nguồn đã trích xuất được.')
    value['limitations'] = list(dict.fromkeys([*limitations, *value['limitations']]))[:rules['max_limitations']]
    flat, seen = [], set()
    for item in evidence:
        key = (item['source_id'], item['quote'])
        if key not in seen:
            seen.add(key)
            flat.append(item)
    return {**value, 'analysis_version': plan['protocol'], 'intent': 'other',
            'topics': ['public_policy' if value['scope'] == 'in_scope' else 'other'],
            'suggested_label': rules['label_to_suggested'][alert['decision']],
            'reason': value['summary']+'\n'+alert['reason'], 'claims': claims, 'evidence': flat,
            'missing_information': value['reviewer_questions'],
            'priority_policy': {'version': plan['protocol'], 'rules_sha256': plan['rules_sha256'],
                                'model_proposal': proposed_priority, 'computed_by': 'backend'}}
