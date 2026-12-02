export function openReview(filters = {}) {
  const params=new URLSearchParams();
  for (const [key,value] of Object.entries(filters)) {
    if (value!==undefined && value!==null && value!=='') params.set(key,Array.isArray(value) ? value.join(',') : value);
  }
  location.assign('/analysis/review'+(params.size ? '?'+params : ''));
}
