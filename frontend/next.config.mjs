const distDir = process.env.RESEARCH_UI_DIST_DIR || '.next';
const allowedBuilds = [
  '.next', '.next-verify', '.next-codex027', '.next-native', '.next-canvas045', '.next-agent046',
  ...Array.from({length: 25}, (_, index) => '.next-canvas0' + (47 + index)),
  '.next-illustrated-023', '.next-depth-024-final', '.next-depth-024-release', '.next-parallel-025', '.next-parallel-025-mixed-r02', '.next-task-progress', '.next-progress-fallback',
];
if (!allowedBuilds.includes(distDir)) throw new Error('RESEARCH_UI_DIST_DIR must be one of ' + allowedBuilds.join(', '));
export default { distDir, poweredByHeader:false, experimental:{cpus:2}, async headers(){return [{source:"/:path*",headers:[{key:"Content-Security-Policy",value:"connect-src 'self'; img-src 'self' data:; font-src 'self' data:; object-src 'none'; base-uri 'self'"}]}]}};
