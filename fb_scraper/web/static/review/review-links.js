// Bộ lọc chung được giữ khi mở chi tiết; đường quay lại luôn là URL cục bộ.
export function listParams(input){
 const output=new URLSearchParams();
 for(const key of ['review','level','analysis','source','q','offset','limit','ids','priority','verdict','stale','period','origin','from','to'])if(input.get(key))output.set(key,input.get(key));
 return output;
}
export function listURL(input){const params=listParams(input);if(params.get('offset')==='0')params.delete('offset');if(params.get('limit')==='10')params.delete('limit');return '/posts'+(params.size?'?'+params:'');}
export function detailURL(row,input){const params=listParams(input);params.set('post_id',String(row.post_id));if(row.assessment_id)params.set('selected',String(row.assessment_id));return '/posts/detail?'+params;}
