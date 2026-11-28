"""Shared outline guidance for the Codex skill and native model prompts."""
from pathlib import Path


RULES_PATH = Path(__file__).resolve().parents[1] / 'skills/research/references/research-outline.md'


def outline_guidance(*, confirmed=False):
    # A missing packaged resource is a configuration error, not permission to
    # silently drop the shared planning contract before a model dispatch.
    rules = RULES_PATH.read_text(encoding='utf-8').strip()
    if not rules:
        raise ValueError('outline_guidance_missing')
    phase = ('Report execution: the saved user-confirmed outline takes precedence. '
             'Do not change its titles, hierarchy or order; apply the guidance only within those sections. '
             'Do not turn the illustrative example into a required template.' if confirmed else
             'Planning: apply this guidance while proposing an outline, preserving manual locks and explicit user requirements. '
             'Self-check within this response, without a separate model call or automatic research start.')
    return phase + '\n' + rules + '\n'
