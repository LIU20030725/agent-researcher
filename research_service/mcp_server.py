"""MCP talks to the same running HTTP service/UI, never starts a second worker."""
import json
from urllib.request import Request, urlopen
from mcp.server.fastmcp import FastMCP

mcp = FastMCP('codex-research-local')
BASE = 'http://127.0.0.1:8765'


def request(path, data=None):
    payload = json.dumps(data).encode() if data is not None else None
    with urlopen(Request(BASE + path, data=payload, headers={'Content-Type': 'application/json'}), timeout=10) as response:
        content = response.read().decode('utf-8')
        return json.loads(content) if 'application/json' in response.headers.get('Content-Type', '') else content


@mcp.tool()
def create_research(query: str, hard_conditions: list[str] = [], sources: list[str] = ['bilibili'], max_source_calls: int = 3, source_queries: dict[str, str] = {}, generate_report: bool = False):
    """Start bounded public metadata research; returns persistent task ID and original UI URL."""
    return request('/api/research', dict(query=query, hard_conditions=hard_conditions, sources=sources, max_source_calls=max_source_calls, source_queries=source_queries, generate_report=generate_report))


@mcp.tool()
def get_research(task_id: str):
    """Read task state, source runs, and evidence depth."""
    return request('/api/research/' + task_id)


@mcp.tool()
def get_results(task_id: str):
    """Read collected results; metadata is not transcript evidence."""
    return get_research(task_id)


@mcp.tool()
def cancel_research(task_id: str):
    """Cancel active work, retaining already collected sources."""
    return request('/api/research/' + task_id + '/cancel', {})


@mcp.tool()
def revise_research(task_id: str, hard_conditions: list[str], exclusions: list[str] = []):
    """Append conditions while preserving old ones; reuses documents, marks assessment pending."""
    return request('/api/research/' + task_id + '/revise', dict(hard_conditions=hard_conditions, exclusions=exclusions))


@mcp.tool()
def export_results(task_id: str, format: str = 'json'):
    """Export JSON or Markdown."""
    if format not in ('json', 'markdown'):
        raise ValueError('Unsupported format')
    return request('/api/research/' + task_id + '/export?format=' + format)


@mcp.tool()
def get_source_status():
    """Read configuration status without exposing secrets."""
    return request('/api/sources')


if __name__ == '__main__':
    mcp.run(transport='stdio')
