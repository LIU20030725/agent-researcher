export const MAX_IMAGE_BYTES=2_000_000;
/** Bounded binary pass-through for already cached PNGs; never follows an external URL. */
export async function cachedImageResponse(upstream:Response):Promise<Response>{
 const reject=(status:number)=>Response.json({detail:'Cached image is unavailable or invalid.'},{status});
 if(upstream.headers.get('content-type')?.split(';')[0].trim().toLowerCase()!=='image/png')return reject(502);
 const declared=Number(upstream.headers.get('content-length'));
 if(declared>MAX_IMAGE_BYTES)return reject(413);
 const reader=upstream.body?.getReader();if(!reader)return reject(502);
 const chunks:Uint8Array[]=[];let size=0;
 try{for(;;){const item=await reader.read();if(item.done)break;size+=item.value.length;if(size>MAX_IMAGE_BYTES){await reader.cancel();return reject(413)}chunks.push(item.value)}}catch{return reject(502)}finally{reader.releaseLock()}
 const bytes=new Uint8Array(size);let offset=0;for(const chunk of chunks){bytes.set(chunk,offset);offset+=chunk.length}
 if(![137,80,78,71,13,10,26,10].every((n,i)=>bytes[i]===n))return reject(502);
 return new Response(bytes,{status:200,headers:{'Content-Type':'image/png','Content-Length':String(size),'X-Content-Type-Options':'nosniff','Cache-Control':'no-store'}});
}
