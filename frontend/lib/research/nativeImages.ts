import {researchFetch} from '@/lib/research/hostApp';
import {NativeSource, publicSourceUrl} from './nativeEvidence';
import {MAX_IMAGE_BYTES} from './imageProxy';
export type NativeImageCandidate = {asset_id: string; document_id: string; source_url: string; url: string; caption: string; status: string; visual_analysis: false};
export type NativeImageRequest = {image_request_id: string; task_id: string; asset_id: string; status: string; source_url: string; caption: string; visual_analysis: false; content_path: string | null; candidate: NativeImageCandidate; sha256?: string; mime_type?: string; width?: number; height?: number; bytes?: number; error?: string | null; outcome_unknown?: boolean; origin?: 'report_automatic'};
export type NativeImageInventory = {candidates: NativeImageCandidate[]; requests: NativeImageRequest[]};
export type CachedNativeImage = NativeImageRequest & {localUrl: string; sourceTitle: string};
const id = (value: unknown, length: number) => typeof value === 'string' && new RegExp('^[a-f0-9]{' + length + '}$').test(value);
export function boundImageCandidates(sources: NativeSource[], inventory: NativeImageInventory): NativeImageCandidate[] {
  return inventory.candidates.filter(candidate =>
    id(candidate.asset_id, 64) && publicSourceUrl(candidate.url) && publicSourceUrl(candidate.source_url) &&
    sources.some(source =>
      (source.platform === 'web' || source.extraction_backend === 'web') &&
      typeof source.content === 'string' && !!source.content &&
      source.document_id === candidate.document_id &&
      [source.url, source.representative_url, ...(Array.isArray(source.aliases) ? source.aliases : [])].includes(candidate.source_url)));
}
export function cachedNativeImages(taskId: string, sources: NativeSource[], inventory: NativeImageInventory): CachedNativeImage[] {
  if (!id(taskId, 32)) return [];
  const candidates = boundImageCandidates(sources, inventory), seen = new Set<string>();
  return inventory.requests.filter(record => {
    const candidate = candidates.find(item => item.asset_id === record.asset_id && item.source_url === record.source_url && item.document_id === record.candidate?.document_id && item.url === record.candidate?.url);
    const valid = !!candidate && record.task_id === taskId && record.status === 'cached' && record.visual_analysis === false && id(record.image_request_id, 32) && id(record.sha256, 64) && record.mime_type === 'image/png' && Number.isInteger(record.width) && Number.isInteger(record.height) && Number(record.width) >= 32 && Number(record.height) >= 32 && Number(record.width) * Number(record.height) <= 4000000 && record.content_path === '/api/native/images/' + record.image_request_id + '/content' && !seen.has(record.asset_id);
    if (valid) seen.add(record.asset_id);
    return valid;
  }).map(record => ({...record, localUrl: '/api/local' + record.content_path, sourceTitle: sources.find(source => source.document_id === record.candidate.document_id)?.title || record.source_url}));
}
export async function nativeImageRequest<T>(path: string, body?: unknown): Promise<T> {
  const response = await researchFetch('/api/local/api/native' + path, {method: body === undefined ? 'GET' : 'POST', headers: {'Content-Type': 'application/json'}, body: body === undefined ? undefined : JSON.stringify(body), cache: 'no-store'});
  if (!response.ok) throw Error(response.status === 409 ? '图片记录已变更或已有请求，请刷新后核对。' : response.status === 404 ? '这张图片没有可用的已保存记录。' : response.status === 403 ? '当前预览不允许读取新图片。' : '图片请求未完成，请检查本机服务。');
  return response.json();
}
export async function embedCachedImages(images: CachedNativeImage[]): Promise<{image: CachedNativeImage; dataUrl: string}[]> {
  let total = 0;
  const result: {image: CachedNativeImage; dataUrl: string}[] = [];
  for (const image of images) {
    if (image.localUrl !== '/api/local/api/native/images/' + image.image_request_id + '/content' || !id(image.image_request_id, 32)) throw Error('图片缓存地址无效。');
    const response = await researchFetch(image.localUrl, {cache: 'no-store', redirect: 'error'});
    if (!response.ok || response.headers.get('content-type')?.split(';')[0] !== 'image/png') throw Error('图片缓存暂不可读取，请刷新后再导出。');
    const blob = await response.blob(); total += blob.size;
    if (blob.size > MAX_IMAGE_BYTES || total > 32 * 1024 * 1024) throw Error('缓存图片超过本次导出大小范围，未生成不完整文件。');
    const signature = new Uint8Array(await blob.slice(0, 8).arrayBuffer());
    if (![137, 80, 78, 71, 13, 10, 26, 10].every((byte, index) => signature[index] === byte)) throw Error('图片缓存内容无效，未导出。');
    const dataUrl = await new Promise<string>((resolve, reject) => {const reader = new FileReader(); reader.onload = () => resolve(String(reader.result)); reader.onerror = () => reject(Error('无法嵌入图片缓存。')); reader.readAsDataURL(blob);});
    result.push({image, dataUrl});
  }
  return result;
}
