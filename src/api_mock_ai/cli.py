"""Command-line interface: ``api-mock-ai serve | generate | validate``."""

import json
import logging
import socket
import sys
from pathlib import Path
from typing import Optional

import typer
from rich.console import Console
from rich.panel import Panel
from rich.table import Table

from api_mock_ai import __version__
from api_mock_ai.config import MockConfig
from api_mock_ai.errors import ApiMockError
from api_mock_ai.spec.loader import load_spec, resolve_refs
from api_mock_ai.spec.model import ApiModel, build_model

app = typer.Typer(
    name="api-mock-ai",
    help="Realistic, stateful mock APIs from any OpenAPI spec.",
    no_args_is_help=True,
    add_completion=False,
    rich_markup_mode="rich",
)
console = Console()
err_console = Console(stderr=True)

SpecArg = typer.Argument(..., help="Path or URL of an OpenAPI 3.x spec (YAML or JSON).")
CountOpt = typer.Option(10, "--count", "-n", min=0, help="Records generated per resource.")
SeedOpt = typer.Option(42, "--seed", help="Random seed. Same seed = same data.")
LocaleOpt = typer.Option(
    "en_US",
    "--locale",
    "-l",
    help="Country or region for names, phones, banks and currency: a Faker locale (de_DE), "
    "a country (pk, in, us, uk, de, fr) or a region (eu, south_asia).",
)
AiOpt = typer.Option(False, "--ai", help="Generate data with an LLM instead of Faker.")
ModelOpt = typer.Option(
    None,
    "--model",
    "-m",
    envvar="API_MOCK_AI_MODEL",
    help="LiteLLM model for --ai, e.g. ollama/llama3.1 or anthropic/claude-haiku-5-5.",
)
CacheOpt = typer.Option(
    Path(".api-mock-ai"), "--cache-dir", help="Where AI-generated data is cached."
)
RefreshOpt = typer.Option(False, "--refresh", help="Ignore the cache and regenerate AI data.")
BaseOpt = typer.Option(
    None, "--base-path", help="Route prefix, e.g. /v1. Default: taken from the spec's servers."
)


def _version_callback(value: bool) -> None:
    if value:
        console.print(f"api-mock-ai {__version__}")
        raise typer.Exit()


@app.callback()
def main_callback(
    version: bool = typer.Option(
        False,
        "--version",
        "-V",
        callback=_version_callback,
        is_eager=True,
        help="Show the version and exit.",
    ),
) -> None:
    """Realistic, stateful mock APIs from any OpenAPI spec."""


@app.command()
def serve(
    spec: str = SpecArg,
    host: str = typer.Option("127.0.0.1", "--host", help="Interface to bind to."),
    port: int = typer.Option(8000, "--port", "-p", help="Port to listen on."),
    count: int = CountOpt,
    seed: int = SeedOpt,
    locale: str = LocaleOpt,
    ai: bool = AiOpt,
    model: Optional[str] = ModelOpt,
    latency: str = typer.Option(
        "0", "--latency", help="Artificial delay in ms: a value (200) or a range (100-500)."
    ),
    error_rate: float = typer.Option(
        0.0, "--error-rate", min=0.0, max=1.0, help="Share of requests that fail with a 5xx."
    ),
    cors: bool = typer.Option(True, "--cors/--no-cors", help="Allow cross-origin requests."),
    validate_requests: bool = typer.Option(
        True, "--validate/--no-validate", help="Reject request bodies that don't match the spec."
    ),
    cache_dir: Path = CacheOpt,
    refresh: bool = RefreshOpt,
    base_path: Optional[str] = BaseOpt,
) -> None:
    """Start a mock server for SPEC."""
    import uvicorn

    from api_mock_ai.server import create_app

    config = _config(
        count=count,
        seed=seed,
        locale=locale,
        ai=ai,
        model=model,
        latency=latency,
        error_rate=error_rate,
        cors=cors,
        validate_requests=validate_requests,
        cache_dir=cache_dir,
        refresh=refresh,
        base_path=base_path,
    )
    _setup_logging()
    if not _port_free(host, port):
        _fail(ValueError(f"Port {port} is already in use. Try another one, e.g. --port {port + 1}"))
    try:
        with console.status("Reading the spec and generating data..."):
            fastapi_app = create_app(spec, config)
    except ApiMockError as exc:
        _fail(exc)

    api: ApiModel = fastapi_app.state.api
    url = f"http://{'localhost' if host in ('127.0.0.1', '0.0.0.0') else host}:{port}"
    _print_banner(api, url, fastapi_app.state.docs_url, config)
    uvicorn.run(fastapi_app, host=host, port=port, log_level="warning")


@app.command()
def generate(
    spec: str = SpecArg,
    output: Optional[Path] = typer.Option(
        None, "--output", "-o", help="Write JSON to this file instead of printing it."
    ),
    count: int = CountOpt,
    seed: int = SeedOpt,
    locale: str = LocaleOpt,
    ai: bool = AiOpt,
    model: Optional[str] = ModelOpt,
    cache_dir: Path = CacheOpt,
    refresh: bool = RefreshOpt,
) -> None:
    """Generate mock data for SPEC and output it as JSON (no server)."""
    from api_mock_ai.generate import load_or_build_seed

    config = _config(
        count=count,
        seed=seed,
        locale=locale,
        ai=ai,
        model=model,
        cache_dir=cache_dir,
        refresh=refresh,
    )
    _setup_logging()
    try:
        raw = resolve_refs(load_spec(spec))
        api = build_model(raw)
        seed_data = load_or_build_seed(api, raw, config)
    except ApiMockError as exc:
        _fail(exc)

    # Two resources can share a name (/orders and /users/{id}/orders): keep both.
    names = [resource.name for resource in api.resources.values()]
    result = {
        (resource.name if names.count(resource.name) == 1 else key): [
            entry["data"] for entry in seed_data.get(key, [])
        ]
        for key, resource in api.resources.items()
    }
    text = json.dumps(result, indent=2, ensure_ascii=False)
    if output:
        output.write_text(text + "\n", encoding="utf-8")
        total = sum(len(records) for records in result.values())
        console.print(f"[green]Wrote {total} records for {len(result)} resources to {output}")
    else:
        typer.echo(text)


@app.command()
def validate(spec: str = SpecArg) -> None:
    """Check SPEC and show how each route will be mocked."""
    try:
        raw = resolve_refs(load_spec(spec))
        api = build_model(raw)
    except ApiMockError as exc:
        _fail(exc)

    console.print(f"[green]OK[/] [bold]{api.title}[/] {api.version} is a valid spec.\n")
    routes = Table(title="Routes", show_lines=False)
    routes.add_column("Method", style="bold cyan")
    routes.add_column("Path")
    routes.add_column("Behaviour")
    routes.add_column("Status", justify="right")
    order = {"GET": 0, "POST": 1, "PUT": 2, "PATCH": 3, "DELETE": 4}
    for op in sorted(api.operations, key=lambda o: (o.path, order.get(o.method, 9))):
        behaviour = f"{op.kind} [dim]{op.resource.name}[/]" if op.resource else "generated"
        routes.add_row(op.method, api.base_path + op.path, behaviour, str(op.response_status))
    console.print(routes)

    if api.resources:
        table = Table(title="Stateful resources")
        table.add_column("Resource", style="bold")
        table.add_column("Collection")
        table.add_column("Id field")
        table.add_column("Belongs to")
        for resource in api.resources_by_depth():
            table.add_row(
                resource.name,
                api.base_path + resource.key,
                resource.id_field,
                resource.parent.name if resource.parent else "-",
            )
        console.print(table)


def main() -> None:
    # Windows consoles default to a legacy code page; make non-ASCII data printable.
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure") and (stream.encoding or "").lower() != "utf-8":
            stream.reconfigure(encoding="utf-8", errors="replace")
    app()


# ---------------------------------------------------------------------- helpers


def _config(**options: object) -> MockConfig:
    latency = _parse_latency(str(options.pop("latency", "0")))
    ai = bool(options.pop("ai"))
    try:
        return MockConfig(use_ai=ai, latency_ms=latency, **options)  # type: ignore[arg-type]
    except ValueError as exc:
        _fail(exc)


def _port_free(host: str, port: int) -> bool:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as probe:
        try:
            probe.bind((host if host != "localhost" else "127.0.0.1", port))
        except OSError:
            return False
    return True


def _parse_latency(value: str) -> tuple[int, int]:
    text = value.lower().replace("ms", "").replace(" ", "")
    try:
        if "-" in text:
            low, high = (int(part) for part in text.split("-", 1))
        else:
            low = high = int(text)
    except ValueError:
        raise typer.BadParameter(
            "Use milliseconds like 200 or a range like 100-500.", param_hint="--latency"
        ) from None
    if low < 0 or high < low:
        raise typer.BadParameter("Use a range like 100-500.", param_hint="--latency")
    return low, high


def _fail(exc: Exception) -> None:
    err_console.print(f"[bold red]Error:[/] {exc}")
    raise typer.Exit(code=1)


def _setup_logging() -> None:
    logging.basicConfig(level=logging.INFO, format="%(message)s")
    for noisy in ("LiteLLM", "litellm", "httpx"):
        logging.getLogger(noisy).setLevel(logging.WARNING)


def _print_banner(api: ApiModel, url: str, docs: str, config: MockConfig) -> None:
    from api_mock_ai.generate.locales import describe_locale

    lines = [
        f"[bold]{api.title}[/] {api.version}  |  mocked by api-mock-ai {__version__}",
        "",
        f"API     [cyan]{url}{api.base_path}[/]",
        f"Docs    [cyan]{url}{docs}[/]   (interactive API documentation)",
        f"Admin   [cyan]{url}/__mock__/resources[/]   (POST /__mock__/reset to restore data)",
        "",
        f"Data    {'AI | ' + str(config.model) if config.use_ai else 'Faker'}"
        f"  |  {config.count} per resource  |  seed {config.seed}",
        f"Locale  {config.locale}: {describe_locale(config.locale)}",
    ]
    if config.latency_ms[1] or config.error_rate:
        lines.append(
            f"Chaos   latency {config.latency_ms[0]}-{config.latency_ms[1]} ms"
            f"  |  error rate {config.error_rate:.0%}"
        )
    if api.resources:
        lines += [
            "",
            "Resources: " + ", ".join(api.base_path + r.key for r in api.resources_by_depth()),
        ]
    console.print(Panel("\n".join(lines), title="api-mock-ai", border_style="green", expand=False))
    console.print("[dim]Press Ctrl+C to stop.[/]")
