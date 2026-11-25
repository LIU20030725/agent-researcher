const distDir=process.env.RESEARCH_UI_DIST_DIR||'.next';
if(!['.next','.next-verify','.next-codex027','.next-native','.next-canvas045','.next-agent046'].includes(distDir))throw new Error('RESEARCH_UI_DIST_DIR must be .next, .next-verify, .next-codex027 or .next-native or .next-canvas045 or .next-agent046');
export default { distDir, poweredByHeader:false, experimental:{cpus:2}, async headers(){return [{source:"/:path*",headers:[{key:"Content-Security-Policy",value:"connect-src 'self'; img-src 'self' data:; font-src 'self' data:; object-src 'none'; base-uri 'self'"}]}]}};
