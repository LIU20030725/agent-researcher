import {nativeInlineCitations} from './nativeCitations';
import {sourceLookup} from './nativeEvidence';
/** Presentation of recorded facts only; source failures never imply no results. */
export type NativeRecord=Record<string,any>;
const platformNames:Record<string,string>={web:'公开网页',arxiv:'arXiv 论文',openalex:'OpenAlex',github:'GitHub'};
export function registerNativePlatformLabels(rows:{id:string;label:string}[]){for(const row of rows)if(typeof row.id==='string'&&typeof row.label==='string')platformNames[row.id]=row.label;}
export const nativePlatformName=(platform:unknown)=>typeof platform==='string'?(platformNames[platform]||platform):'来源未记录';
const depths:Record<string,string>={data_excerpt:'数据摘录（非报告全文）',claims:'权利要求及摘要',issue_text:'Issue 正文',release_notes:'发布说明',discussion_text:'Discussion 正文',partial_text:'正文节选',post_text:'帖子正文',description:'视频简介',pdf_text_layer:'PDF 文本层',claims_and_abstract:'摘要及权利要求',full_text:'正文',webpage_text:'网页正文',page_text:'网页正文',text_excerpt:'网页正文节选',snippet:'搜索摘要',abstract:'摘要',metadata:'基础信息',search_excerpt:'搜索摘要（未读取正文）',unverified_search_excerpt:'搜索线索（未读取正文）'};
export function nativeSourceDepth(source:NativeRecord){const depth=source.content_kind==='douyin_index_excerpt'?'抖音公开索引摘要 · 原页未核验':depths[source.read_depth]||'内容范围未记录';return depth+(source.content_truncated===true?' · 内容已截断':'')}
export function nativeFailure(event:NativeRecord){
 if(event.error_code==='browser_bridge_unavailable')return 'OpenCLI 浏览器扩展未连接';
 if(event.error_code==='browser_tab_unavailable')return 'OpenCLI 未能打开或接管抖音搜索页';
 if(event.error_code==='browser_results_unavailable')return '抖音搜索页未加载可读的视频卡片';
 const codes:Record<string,string>={not_implemented:'尚未接入原生研究',login_required:'需要登录',access_denied:'访问受限或需要验证',blocked:'访问受限',rate_limited:'平台限流',quota_exhausted:'该渠道免费额度已用尽',network_error:'网络连接失败',timeout:'请求超时',unconfigured:'接入尚未配置',no_content:'未取得可读取内容',unsupported_content:'暂不支持此内容格式',content_too_large:'内容超过读取范围',blocked_url:'链接不可读取',redirect_required:'页面跳转未完成',codex_quota_exhausted:'Codex 额度不足',native_search_results_unavailable:'未取得可核验的原生搜索结果',native_search_not_observed:'未观察到原生搜索执行记录',native_invalid_search_output:'搜索返回格式无效'};
 const code=typeof event.error_code==='string'?event.error_code:event.error;
 if(event.authorization_state==='rejected') return '平台拒绝授权';
 return codes[code]||(event.http_status===429?'平台限流':event.http_status===403?'访问受限':event.http_status===404?'页面不存在':event.error==='TimeoutError'?'请求超时':'请求未完成，原因未记录');
}
export function nativeModelFailure(code:unknown):{message:string;detail?:string}{
 if(code==='codex_version_unverified')return {message:'本机 Codex CLI 版本尚未通过研究兼容校验'};
 if(code==='codex_not_installed')return {message:'未找到本机 Codex CLI'};
 if(code==='chatgpt_login_required')return {message:'需要先连接已登录 ChatGPT 的 Codex'};
 if(code==='native_config_unverified'||code==='native_tools_unverified')return {message:'Codex 研究配置或工具隔离校验未通过'};
 if(code==='native_model_inventory_unavailable')return {message:'无法读取当前 Codex 模型列表，子题取证未派发'};
 if(code==='native_model_unavailable')return {message:'本次确认的模型不可用，研究已停止'};
 if(code==='native_model_routing_invalid')return {message:'主模型返回的子题分配无效，取证未派发'};
 if(code==='report_missing_core_answer')return {message:'报告缺少对核心问题的回答，未保存为完整报告'};
 const messages:Record<string,string>={research_no_usable_sources:'未获得可用资料，请查看来源记录',selected_platforms_unavailable:'所选平台均未接入或不可用',api_output_limit:'模型输出达到上限',api_empty_response:'模型未返回可用内容',empty_model_response:'模型未返回可用内容',api_request_failed:'模型接口请求失败',api_credential_echo:'模型返回了敏感内容，已停止处理',api_unknown_finish_reason:'模型返回了未知结束状态',api_content_filtered:'模型输出被接口过滤',api_unexpected_tool_call:'模型返回了不支持的工具调用',native_search_results_unavailable:'未取得可核验的原生搜索结果',native_search_not_observed:'未观察到原生搜索执行记录',native_invalid_search_output:'搜索返回格式无效',native_transport_stopped:'模型连接已停止',native_turn_failed:'Codex 模型执行失败',codex_quota_exhausted:'Codex 额度不足，研究已停止',native_tools_not_isolated:'模型工具隔离检查未通过，研究已停止',native_unexpected_tool_activity:'检测到未授权工具活动，研究已停止',native_input_too_large:'研究输入超过模型处理范围',native_worker_failed:'研究进程执行失败',native_worker_incomplete:'研究进程结束，但未生成完整报告',native_worker_cleanup_failed:'研究进程未能正常结束',outline_guidance_missing:'研究提纲规范文件不可用'};
 if(typeof code==='string'&&messages[code])return {message:messages[code]};
 const extra:Record<string,string>={report_prose_length_below_minimum:'正文或末级子题未达到本档要求，可查看已保存的研究片段并补充取证',native_transport_error:'Codex 连接异常，研究已停止',native_turn_timeout:'Codex 模型响应超时',empty_report:'模型未生成报告正文',report_missing_source_citations:'报告缺少已保存来源的引用，未作为完整报告保存',report_unknown_source_citations:'报告包含未核验的引用，未作为完整报告保存',research_context_hash_mismatch:'已保存资料校验未通过，研究已停止',api_configuration_changed:'模型配置已变化，请核对后继续',continuation_no_usable_sources:'没有可复用的有效资料，需要补充来源',continuation_retrieval_invalid:'继续调研的检索配置无效'};
 if(typeof code==='string'&&extra[code])return {message:extra[code]};
 if(typeof code==='string'&&/^api_http_\d{3}$/.test(code))return {message:'模型接口请求失败',detail:'HTTP 状态码：'+code.slice(-3)};
 return {message:'模型执行未完成'};
}
export function nativeFailureOutcome(event:NativeRecord,status:string){
 if(event.fatal===true)return '本次研究已停止。';
 if(event.fatal!==false)return '';
 if(status==='completed')return '报告已生成，该渠道仍有资料缺口。';
 if(['queued','running'].includes(status))return '该渠道未完成，调研继续。';
 if(['paused','pausing'].includes(status))return '该渠道未完成，调研已暂停或正在暂停。';
 return '该渠道未完成；本次研究已停止。';
}
export function nativeTaskFailure(task:NativeRecord):{message:string;detail?:string}{
 if(task.status==='interrupted')return {message:'服务中断，已保存资料仍可查看。'};
 const events:Array<NativeRecord>=Array.isArray(task.events)?task.events:[];
 const terminal=events.filter(event=>event.event==='failed').slice(-1)[0];
 const code=terminal?.error_code||task.error||terminal?.error;
 const failure=nativeModelFailure(code);
 const lastSource=events.filter(event=>['source_failed','source_read_failed'].includes(event.event)).slice(-1)[0];
 if(failure.message==='模型执行未完成')return {message:'研究未完成，具体失败原因未记录',...(lastSource?{detail:'最后记录的来源问题：'+nativePlatformName(lastSource.platform)+' · '+nativeFailure(lastSource)+'。'}:{})};
 return failure;
}
export function nativeReportPending(status:string){
 if(status==='failed')return '研究已失败，未生成报告。已保存资料和失败原因可在研究过程中查看。';
 if(status==='interrupted')return '研究已中断，尚未生成报告；已保存资料仍可查看。';
 if(status==='cancelled')return '研究已停止，尚未生成报告；已保存资料仍可查看。';
 if(['paused','pausing'].includes(status))return '研究已暂停或正在暂停，报告尚未生成。';
 if(status==='completed')return '任务已结束，但没有保存报告正文，请查看研究记录。';
 return '正文尚未生成，研究进展同步在左侧。';
}
export function nativeCoverage(selected:string[],events:NativeRecord[],sources:NativeRecord[],status:string,report?:string){
 const cited=typeof report==='string'&&report.trim()?nativeInlineCitations(report,sources):null;
 const findSource = sourceLookup(sources);
 const contextSources = new Set<number>();
 const sourceIndices = new Map(sources.map((source, index) => [source.url, index]));
 for (const event of events) {
   if (event.event !== 'shared_evidence_selected' || event.selection_mode !== 'explicit_saved_evidence' || !Array.isArray(event.source_inventory)) continue;
   for (const item of event.source_inventory) {
     if (!item || typeof item.url !== 'string' || typeof item.context_retained_bytes !== 'number' || item.context_retained_bytes <= 0) continue;
     const index = sourceIndices.get(item.url);
     if (index !== undefined) contextSources.add(index);
   }
 }
 const sourcePlatforms = sources.map(source => new Set([
   source.platform,
   ...(Array.isArray(source.observations) ? source.observations.map((item: NativeRecord) => item?.platform) : []),
 ].filter((id): id is string => typeof id === 'string' && !!id)));
 const observedPlatforms = events.filter(event => event.evidence_role !== 'metadata_check_only' &&
   ['source_started','source_failed','source_read_failed','search_completed','source_candidate_rejected','source_excluded'].includes(event.event)).map(event => event.platform);
 const platforms = [...new Set([...selected, ...sourcePlatforms.flatMap(ids => [...ids]), ...observedPlatforms.filter(id => typeof id === 'string' && id)])];
 return platforms.map(platform=>{
   const records=events.filter(e=>e.platform===platform);
   const count=sourcePlatforms.filter(ids=>ids.has(platform)).length;
   const failures=records.filter(e=>['source_failed','source_read_failed'].includes(e.event));
   const searches=records.filter(e=>e.event==='search_completed');
   const rejected = records.filter(e => ['source_candidate_rejected','source_excluded'].includes(e.event));
   const candidateOnly = [...new Map(records.filter(e => e.event === 'source_candidate' && typeof e.url === 'string' && findSource(e.url) === undefined)
     .map(e => [e.url, {event: e, failure: failures.findLast(failure => failure.url === e.url)}])).values()];
   const evidence = sources.flatMap((source, index) => sourcePlatforms[index].has(platform) ? [{
     source, index, cited: cited?.has(index) ?? null, inContext: contextSources.has(index),
   }] : []);
   const attempted=records.some(e=>e.event==='source_started');
   const reusedOnly=records.some(e=>e.event==='source_skipped'&&e.reason==='continuation_reuse_first')&&!attempted&&!searches.length&&!failures.length;
   const availability=records.filter(e=>e.event==='platform_status').slice(-1)[0];
   let label='未记录平台结果';
   if(count)label=failures.length?'有已存资料，另有处理受限':attempted?'已读取资料':'有已存资料';
   else if(failures.length)label='检索或读取受限';
   else if(availability?.state==='not_implemented')label='尚未接入，未执行检索';
   else if(availability?.state==='unconfigured')label='未配置，未执行检索';
   else if(availability?.state==='rate_limited')label='平台限流';
   else if(availability?.state==='login_required')label='需要登录';
   else if(searches.length&&searches.every(e=>e.count===0))label='未取得可用资料';
   else if(attempted&&['pausing','paused'].includes(status))label=status==='paused'?'已暂停，保留已有进度':'正在暂停，在途请求可能收尾';
   else if(attempted)label=['queued','running'].includes(status)?'正在检索':'未记录读取结果';
   if(reusedOnly)label=count?'沿用已存资料，本轮未补查':'本轮未补查';
   const matchesPrimary = (indices: Set<number>) => sources.filter((source, index) => source.platform === platform && indices.has(index)).length;
   const referenced = cited === null ? null : matchesPrimary(cited);
   const includedContext = matchesPrimary(contextSources);
   const searched = searches.length > 0 || records.some(event => event.event === 'source_started' && event.operation === 'search');
   const searchState: 'completed' | 'attempted' | 'unrecorded' = searches.length > 0 ? 'completed' : searched ? 'attempted' : 'unrecorded';
   const scopeRejected = searches.reduce((count, event) => count + (Number.isSafeInteger(event.scope_rejected_count) ? event.scope_rejected_count : 0), 0);
   const recordedScopeRejected = rejected.filter(event => event.event === 'source_candidate_rejected').length;
   return {platform,name:nativePlatformName(platform),selected:selected.includes(platform),count,label,failures,referenced,includedContext,searchState,latestSearch:searches.at(-1),
     evidence, rejected, additionalRejections: Math.max(0, scopeRejected - recordedScopeRejected), candidateOnly,
     citationStatus:cited!==null?'known':report===undefined?'unknown':'no_report'};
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
