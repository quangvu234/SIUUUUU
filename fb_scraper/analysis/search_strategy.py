"""Phạm vi tìm kiếm trung lập, phiên bản hóa; không suy ra độ thật/giả từ chủ đề."""
import hashlib
import json
from pathlib import Path
import re
import unicodedata
from fb_scraper.common.paths import PROJECT_ROOT


def fold(text):
    return ' '.join(''.join(char for char in unicodedata.normalize('NFD',text.casefold().replace('đ','d'))
                            if not unicodedata.combining(char)).split())


def load(path=None):
    import yaml
    value = yaml.safe_load(Path(path or PROJECT_ROOT/'config/lexicon.yaml').read_text(encoding='utf-8'))
    if not isinstance(value,dict) or type(value.get('version')) is not int or value['version']<1:
        raise ValueError('Lexicon cần version nguyên dương.')
    if value.get('mode','shadow') not in {'shadow','disabled'}:
        raise ValueError('Gate ngữ nghĩa chỉ chạy shadow cho đến khi có tập vàng và nghiệm thu recall.')
    groups = value.get('groups',{})
    if not isinstance(groups,dict) or len(groups)>50:
        raise ValueError('Tối đa 50 nhóm truy hồi.')
    for group in groups.values():
        if not isinstance(group,dict) or not isinstance(group.get('terms'),list) or len(group['terms'])>100:
            raise ValueError('Nhóm cần danh sách tối đa 100 cụm từ.')
        if any(not isinstance(term,str) or not 1<=len(term)<=200 for term in group['terms']):
            raise ValueError('Cụm từ không hợp lệ.')
    for name in ('negative','phrases'):
        if not isinstance(value.get(name,[]),list) or any(not isinstance(term,str) for term in value.get(name,[])):
            raise ValueError(name+' phải là danh sách chuỗi.')
    value['fingerprint'] = hashlib.sha256(json.dumps(value,ensure_ascii=False,sort_keys=True).encode()).hexdigest()
    return value


def queries(lexicon):
    output, seen = [], set()
    abbreviations = lexicon.get('abbreviations',{})
    if not isinstance(abbreviations,dict):
        raise ValueError('abbreviations phải là ánh xạ cụm từ sang danh sách.')
    for group, settings in lexicon.get('groups',{}).items():
        for term in settings['terms']:
            variants = [term,fold(term)]
            extra = abbreviations.get(term,[])
            if not isinstance(extra,list) or any(not isinstance(word,str) or len(word)>200 for word in extra):
                raise ValueError('Biến thể viết tắt không hợp lệ.')
            variants.extend(extra)
            for variant in variants:
                if variant and variant not in seen:
                    output.append({'query':variant,'group':group,'lexicon_version':lexicon['version'],
                                   'lexicon_hash':lexicon['fingerprint'],'not_a_verdict':True})
                    seen.add(variant)
    return {'queries':output[:200], 'truncated':len(output)>200,
            'note':'Khớp chủ đề chỉ là liên quan truy hồi, không phải dấu hiệu sai lệch.'}


def shadow(text, lexicon, embedder=None):
    normalized = ' '+fold(text)+' '
    tokens = set(re.findall(r'\w+',normalized))
    terms = [term for group in lexicon.get('groups',{}).values() for term in group['terms']]
    matched = [term for term in terms if len(re.findall(r'\w+',fold(term)))>=2 and ' '+fold(term)+' ' in normalized]
    result = {'mode':'shadow','lexicon_version':str(lexicon['version']), 'lexicon_hash':lexicon['fingerprint'],
              'matched_terms':matched,'negative_hits':[term for term in lexicon.get('negative',[]) if ' '+fold(term)+' ' in normalized],
              'embedding_status':'not_configured','relevance':None,'enforced':False,'not_a_verdict':True}
    if embedder is None and lexicon.get('embedding_model_path'):
        model_path = Path(lexicon['embedding_model_path'])
        if not model_path.is_dir():
            result['embedding_status']='model_unavailable'
            return result
        try:
            from sentence_transformers import SentenceTransformer
            model = SentenceTransformer(str(model_path),local_files_only=True,trust_remote_code=False,device='cpu')
            embedder = lambda values:model.encode(values,normalize_embeddings=True)
        except (ImportError,OSError,RuntimeError,ValueError):
            result['embedding_status']='embedding_unavailable'
            return result
    if embedder and terms:
        import numpy as np
        vectors = np.asarray(embedder([text,*terms]),dtype=float)
        if vectors.ndim!=2 or len(vectors)!=len(terms)+1 or not np.isfinite(vectors).all():
            raise ValueError('Embedding không hợp lệ.')
        norms = np.linalg.norm(vectors,axis=1)
        normalized_vectors = vectors/np.maximum(norms[:,None],1e-12)
        result.update(embedding_status='measured',relevance=float(np.max(normalized_vectors[1:]@normalized_vectors[0])))
    return result
