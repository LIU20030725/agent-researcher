/** Browser authority comes from the literal local Host, never forwarded headers or Next's internal URL. */
export function isLocalSameOrigin(headers:Headers,method:string):boolean{
 const host=headers.get('host');
 if(!host||! /^(?:127\.0\.0\.1|localhost|\[::1\])(?::[1-9][0-9]{0,4})?$/.test(host))return false;
 let expected:string;try{expected=new URL('http://'+host).origin}catch{return false}
 if(headers.get('sec-fetch-site')==='cross-site')return false;
 const origin=headers.get('origin');
 if(origin!==null){if(origin!==expected)return false;}else if(method!=='GET'&&method!=='HEAD')return false;
 if(method!=='GET'&&method!=='HEAD'&&headers.get('content-type')?.split(';')[0].trim().toLowerCase()!=='application/json')return false;
 return true;
}
