"""Resource limits shared by saved report visuals and PDF export."""

MAX_IMAGE = 2_000_000
LEGACY_ITEM_LIMIT = 16
LEGACY_BUNDLE_BYTES = 16_000_000
EXTENDED_BUNDLE_BYTES = 64_000_000
MAX_PDF = 32 * 1024 * 1024
EXTENDED_MAX_PDF = 80 * 1024 * 1024


def extended_visuals(report_type):
    return report_type in ('detailed_report', 'deep')


def visual_bundle_bytes(report_type):
    return EXTENDED_BUNDLE_BYTES if extended_visuals(report_type) else LEGACY_BUNDLE_BYTES
