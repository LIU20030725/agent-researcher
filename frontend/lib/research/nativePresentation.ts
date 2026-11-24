/** Presentation of recorded facts only; source failures never imply no results. */
export type NativeRecord=Record<string,any>;
export const nativePlatformName=(platform:unknown)=>platform==='web'?'公开网页':platform==='arxiv'?'arXiv 论文':'来源未记录';
const depths:Record<string,string>={full_text:'正文',webpage_text:'网页正文',page_text:'网页正文',text_excerpt:'网页正文节选',snippet:'搜索摘要',abstract:'摘要',metadata:'基础信息',search_excerpt:'搜索摘要（未读取正文）',unverified_search_excerpt:'搜索线索（未读取正文）'};
export function nativeSourceDepth(source:NativeRecord){const depth=depths[source.read_depth]||'内容范围未记录';return depth+(source.content_truncated===true?' · 内容已截断':'')}
export function nativeFailure(event:NativeRecord){
 const codes:Record<string,string>={access_denied:'访问受限或需要验证',rate_limited:'平台限流',network_error:'网络连接失败',timeout:'请求超时',unconfigured:'接入尚未配置',unsupported_content:'暂不支持此内容格式',content_too_large:'内容超过读取范围',blocked_url:'链接不可读取',redirect_required:'页面跳转未完成',codex_quota_exhausted:'Codex 额度不足'};
 return codes[event.error_code]||(event.http_status===429?'平台限流':event.http_status===403?'访问受限':event.http_status===404?'页面不存在':event.error==='TimeoutError'?'请求超时':'请求未完成');
}
export function nativeModelFailure(code:unknown):{message:string;detail?:string}{
 const messages:Record<string,string>={api_output_limit:'模型输出达到上限',api_empty_response:'模型未返回可用内容',api_request_failed:'模型接口请求失败',api_credential_echo:'模型返回了敏感内容，已停止处理'};
 if(typeof code==='string'&&messages[code])return {message:messages[code]};
 if(typeof code==='string'&&/^api_http_\d{3}$/.test(code))return {message:'模型接口请求失败',detail:'HTTP 状态码：'+code.slice(-3)};
 return {message:'模型执行未完成'};
}
export function nativeCoverage(selected:string[],events:NativeRecord[],sources:NativeRecord[],status:string){
 return selected.map(platform=>{
   const records=events.filter(e=>e.platform===platform);
   const count=sources.filter(s=>s.platform===platform||(Array.isArray(s.observations)&&s.observations.some((o:NativeRecord)=>o.platform===platform))).length;
   const failures=records.filter(e=>['source_failed','source_read_failed'].includes(e.event));
   const searches=records.filter(e=>e.event==='search_completed');
   const attempted=records.some(e=>e.event==='source_started');
   let label='尚未检索';
   if(count)label=failures.length?'部分资料读取成功':'已读取资料';
   else if(failures.length)label='检索或读取受限';
   else if(searches.length&&searches.every(e=>e.count===0))label='未取得可用资料';
   else if(attempted)label=['queued','running'].includes(status)?'正在检索':'未记录读取结果';
   return {platform,name:nativePlatformName(platform),count,label,failures};
 });
}
