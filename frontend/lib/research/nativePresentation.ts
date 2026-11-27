import {nativeInlineCitations} from './nativeCitations';
/** Presentation of recorded facts only; source failures never imply no results. */
export type NativeRecord=Record<string,any>;
const platformNames:Record<string,string>={web:'公开网页',arxiv:'arXiv 论文',openalex:'OpenAlex',github:'GitHub'};
export function registerNativePlatformLabels(rows:{id:string;label:string}[]){for(const row of rows)if(typeof row.id==='string'&&typeof row.label==='string')platformNames[row.id]=row.label;}
export const nativePlatformName=(platform:unknown)=>typeof platform==='string'?(platformNames[platform]||platform):'来源未记录';
const depths:Record<string,string>={data_excerpt:'数据摘录（非报告全文）',claims:'权利要求及摘要',issue_text:'Issue 正文',release_notes:'发布说明',discussion_text:'Discussion 正文',partial_text:'正文节选',post_text:'帖子正文',description:'视频简介',pdf_text_layer:'PDF 文本层',claims_and_abstract:'摘要及权利要求',full_text:'正文',webpage_text:'网页正文',page_text:'网页正文',text_excerpt:'网页正文节选',snippet:'搜索摘要',abstract:'摘要',metadata:'基础信息',search_excerpt:'搜索摘要（未读取正文）',unverified_search_excerpt:'搜索线索（未读取正文）'};
export function nativeSourceDepth(source:NativeRecord){const depth=depths[source.read_depth]||'内容范围未记录';return depth+(source.content_truncated===true?' · 内容已截断':'')}
export function nativeFailure(event:NativeRecord){
 const codes:Record<string,string>={not_implemented:'尚未接入原生研究',login_required:'需要登录',access_denied:'访问受限或需要验证',rate_limited:'平台限流',network_error:'网络连接失败',timeout:'请求超时',unconfigured:'接入尚未配置',unsupported_content:'暂不支持此内容格式',content_too_large:'内容超过读取范围',blocked_url:'链接不可读取',redirect_required:'页面跳转未完成',codex_quota_exhausted:'Codex 额度不足'};
 return codes[event.error_code]||(event.http_status===429?'平台限流':event.http_status===403?'访问受限':event.http_status===404?'页面不存在':event.error==='TimeoutError'?'请求超时':'请求未完成');
}
export function nativeModelFailure(code:unknown):{message:string;detail?:string}{
 const messages:Record<string,string>={research_no_usable_sources:'未获得可用资料，请查看来源记录',selected_platforms_unavailable:'所选平台均未接入或不可用',api_output_limit:'模型输出达到上限',api_empty_response:'模型未返回可用内容',api_request_failed:'模型接口请求失败',api_credential_echo:'模型返回了敏感内容，已停止处理',api_unknown_finish_reason:'模型返回了未知结束状态',api_content_filtered:'模型输出被接口过滤',api_unexpected_tool_call:'模型返回了不支持的工具调用'};
 if(typeof code==='string'&&messages[code])return {message:messages[code]};
 if(typeof code==='string'&&/^api_http_\d{3}$/.test(code))return {message:'模型接口请求失败',detail:'HTTP 状态码：'+code.slice(-3)};
 return {message:'模型执行未完成'};
}
export function nativeCoverage(selected:string[],events:NativeRecord[],sources:NativeRecord[],status:string,report?:string){
 const cited=typeof report==='string'&&report.trim()?nativeInlineCitations(report,sources):null;
 return selected.map(platform=>{
   const records=events.filter(e=>e.platform===platform);
   const count=sources.filter(s=>s.platform===platform||(Array.isArray(s.observations)&&s.observations.some((o:NativeRecord)=>o.platform===platform))).length;
   const failures=records.filter(e=>['source_failed','source_read_failed'].includes(e.event));
   const searches=records.filter(e=>e.event==='search_completed');
   const attempted=records.some(e=>e.event==='source_started');
   const availability=records.filter(e=>e.event==='platform_status').slice(-1)[0];
   let label='尚未检索';
   if(count)label=failures.length?'部分资料读取成功':'已读取资料';
   else if(failures.length)label='检索或读取受限';
   else if(availability?.state==='not_implemented')label='尚未接入，未执行检索';
   else if(availability?.state==='unconfigured')label='未配置，未执行检索';
   else if(availability?.state==='rate_limited')label='平台限流';
   else if(availability?.state==='login_required')label='需要登录';
   else if(searches.length&&searches.every(e=>e.count===0))label='未取得可用资料';
   else if(attempted&&['pausing','paused'].includes(status))label=status==='paused'?'已暂停，保留已有进度':'正在暂停，在途请求可能收尾';
   else if(attempted)label=['queued','running'].includes(status)?'正在检索':'未记录读取结果';
   const referenced=cited===null?null:sources.filter((source,index)=>cited.has(index)&&(source.platform===platform||(Array.isArray(source.observations)&&source.observations.some((o:NativeRecord)=>o.platform===platform)))).length;
   return {platform,name:nativePlatformName(platform),count,label,failures,referenced,citationStatus:cited!==null?'known':report===undefined?'unknown':'no_report'};
 });
}

export function nativeSourceScope(source:NativeRecord):string|null {
 const scope=source.scope?.date;
 if(!scope||scope.status==='unrestricted')return null;
 const labels:Record<string,string>={unknown:'发布日期不明，已保留',in_range:'发布日期在所选范围内',overlap:'发布日期仅精确到年或月，与所选范围重叠',out_of_range:'发布日期超出所选范围'};
 return labels[scope.status]||null;
}

export function nativeMetadataNote(source:NativeRecord):string|null {
 const status=source.crossref_check?.status;
 if(!status)return null;
 const labels:Record<string,string>={matched:'Crossref 书目信息已核对；不代表正文或研究结论已核实。',metadata_mismatch:'Crossref 书目信息与已存记录存在差异，请核对原始来源。',not_found:'Crossref 未找到对应记录；不能据此判断资料不存在。',invalid_doi:'DOI 格式不足以进行 Crossref 核对。',rate_limited:'Crossref 核对受限：平台限流。',unconfigured:'Crossref 核对尚未配置。',network_error:'Crossref 核对未完成：网络连接失败。',failed:'Crossref 书目信息核对未完成。'};
 return labels[status]||'Crossref 书目信息核对状态待确认。';
}
