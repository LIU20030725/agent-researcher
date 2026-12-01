"""Private, launch-scoped adapter configuration shared by probes and the worker."""
from contextlib import contextmanager
from contextvars import ContextVar


_CONFIGS = ContextVar('native_platform_configurations', default={})
UNBOUND = object()


def bound_configuration(platform):
    return _CONFIGS.get().get(platform, UNBOUND)


@contextmanager
def use_platform_configurations(configurations):
    token = _CONFIGS.set(configurations)
    try:
        yield
    finally:
        _CONFIGS.reset(token)
