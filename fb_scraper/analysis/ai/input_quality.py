"""Cắt đầu/cuối thành hai nguồn liên tục, không nối giả một đoạn trích dẫn."""
import re


def select(records,budget):
    output=[];truncated=False
    for record in records:
        text=record['text']
        if not text:continue
        if budget<=0:truncated=True;continue
        if len(text)<=budget:
            output.append(dict(record));budget-=len(text);continue
        truncated=True
        head=max(1,budget*2//3);tail=budget-head
        output.append({**record,'text':text[:head],'source_span':[0,head],'omitted_middle':True})
        if tail:
            output.append({**record,'source_id':record['source_id']+':tail','text':text[-tail:],
                           'original_source_id':record['source_id'],'source_span':[len(text)-tail,len(text)],'omitted_middle':True})
        budget=0
    return output,truncated


def preflight(records,empty_reason='missing_context'):
    text='\n'.join(row['text'] for row in records if not row['source_id'].startswith('kb:'))
    if not text.strip():return empty_reason
    words=re.findall(r'[^\W\d_]+',text.casefold(),re.UNICODE)
    # Chỉ chuyển sang LLM, không gán cờ: lời đe dọa ngắn không được tự loại vì độ dài.
    short_review_terms={'giết','đánh','đâm','đập','bắn'}
    return 'too_short' if len(words)<3 and not set(words)&short_review_terms else None
