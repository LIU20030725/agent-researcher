"""Pure public-domain scope normalization and dot-boundary matching."""
import ipaddress
import re
from urllib.parse import urlsplit


def normalize_domains(values):
    if not isinstance(values, (list, tuple)) or len(values) > 10:
        raise ValueError('Provide at most 10 bare public domain names.')
    result = []
    for value in values:
        if not isinstance(value, str) or value != value.strip() or not value or any(c in value for c in '/:@?#%\\*'):
            raise ValueError('Domains must be bare hostnames, without scheme, path, credentials, port or wildcard.')
        try:
            host = value.encode('idna').decode('ascii').lower()
        except UnicodeError:
            raise ValueError('Invalid domain encoding.') from None
        if (len(host) > 253 or '.' not in host or host.endswith('.') or host.endswith(('.local','.localhost','.internal','.lan','.home','.test','.invalid'))
                or any(not re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label) for label in host.split('.'))):
            raise ValueError('Only public DNS domain names are supported.')
        try:
            ipaddress.ip_address(host)
        except ValueError:
            pass
        else:
            raise ValueError('Domain scope does not accept IP literals.')
        if host not in result:result.append(host)
    return result


def matches_domains(url, domains):
    if not domains:return True
    try:
        host = (urlsplit(url).hostname or '').encode('idna').decode('ascii').lower()
    except (ValueError,UnicodeError,TypeError):
        return False
    return any(host == domain or host.endswith('.' + domain) for domain in domains)
