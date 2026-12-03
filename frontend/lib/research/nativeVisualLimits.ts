export const extendedVisuals = (type?: string) => type === 'detailed_report' || type === 'deep';
export const MAX_NATIVE_PDF_BYTES = 80 * 1024 * 1024;
export const nativePdfByteLimit = (type?: string) => extendedVisuals(type) ? MAX_NATIVE_PDF_BYTES : 32 * 1024 * 1024;
