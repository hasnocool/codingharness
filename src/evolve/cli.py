"""Command-line entry point. Filename: cli.py."""

import asyncio
from typing import Annotated

import typer

from evolve.config import Settings, get_settings
from evolve.providers import PROVIDERS, ZeroCostPolicy, build_router, catalog_for_provider
from evolve.providers.errors import ProviderError

app = typer.Typer(
    name="evolve",
    help="Project Evolve autonomous engineering harness.",
    no_args_is_help=True,
)


@app.command()
def serve(
    host: Annotated[str | None, typer.Option(help="Bind address.")] = None,
    port: Annotated[int | None, typer.Option(help="Bind port.")] = None,
    reload: Annotated[bool, typer.Option(help="Enable development reload.")] = False,
) -> None:
    """Run the HTTP API."""
    import uvicorn

    settings = get_settings()
    uvicorn.run(
        "evolve.app:app",
        host=host or settings.host,
        port=port or settings.port,
        reload=reload,
        log_level=settings.log_level.lower(),
    )


models_app = typer.Typer(help="Inspect the free-tier model catalog and policy.")
app.add_typer(models_app, name="models")


@models_app.command("list")
def list_models(
    live: Annotated[
        bool,
        typer.Option(help="Also query configured providers for live pricing/free status."),
    ] = False,
) -> None:
    """List catalog models, configured providers and zero-cost verdicts."""
    settings = get_settings()
    policy = ZeroCostPolicy(
        allow_paid=settings.model_allow_paid_models,
        allowed_providers=frozenset(settings.model_allowed_providers),
    )
    mode = "paid_override" if settings.model_allow_paid_models else "free_only"
    typer.echo(f"policy: {mode} (allow_paid_models={settings.model_allow_paid_models})")
    typer.echo(f"allowed_providers: {', '.join(settings.model_allowed_providers) or '(all)'}")
    if settings.model_preferences:
        typer.echo(f"preferences: {', '.join(settings.model_preferences)}")

    if live:
        asyncio.run(_list_live(settings, policy))
        return
    for provider in PROVIDERS:
        configured = settings.provider_api_key(provider.provider_id) is not None
        typer.echo(f"\n{provider.provider_id} ({provider.display_name}) configured={configured}")
        for model in catalog_for_provider(provider.provider_id):
            decision = policy.check(model)
            verdict = "free" if decision.verified_free else decision.reason
            typer.echo(f"  {model.ref}  [{verdict}]")


async def _list_live(settings: Settings, policy: ZeroCostPolicy) -> None:
    router = build_router(settings)
    try:
        for provider in PROVIDERS:
            if provider.provider_id not in router.configured_provider_ids:
                typer.echo(f"\n{provider.provider_id}: not configured")
                continue
            try:
                discovered = await router.discover(provider.provider_id)
            except ProviderError as exc:
                typer.echo(f"\n{provider.provider_id}: discovery failed ({exc})")
                continue
            free = [m for m in discovered if policy.check(m).allowed]
            typer.echo(
                f"\n{provider.provider_id}: {len(free)} policy-allowed "
                f"of {len(discovered)} live models"
            )
            for model in free:
                typer.echo(f"  {model.ref}  [free]")
    finally:
        await router.aclose()


@app.command()
def agent(
    task: Annotated[str, typer.Argument(help="Task for the LangGraph draft/critique loop.")],
    model_ref: Annotated[
        str | None,
        typer.Option(help="Model ref 'provider:model_id'; default: router preferences."),
    ] = None,
    max_rounds: Annotated[int, typer.Option(help="Max draft rounds.")] = 2,
) -> None:
    """Run one task through the LangGraph draft/critique loop (free models only)."""
    settings = get_settings()
    asyncio.run(_run_agent(settings, task, model_ref, max_rounds))


async def _run_agent(settings: Settings, task: str, model_ref: str | None, max_rounds: int) -> None:
    from evolve.agent import EvolveFreeChatModel, run_task

    router = build_router(settings)
    try:
        model = EvolveFreeChatModel(router=router, model_ref=model_ref)
        try:
            final = await run_task(model, task, max_rounds=max_rounds)
        except ProviderError as exc:
            typer.echo(f"agent failed: {exc}")
            raise typer.Exit(code=1) from exc
    finally:
        await router.aclose()
    typer.echo(f"rounds: {final['rounds']}  critique: {final['critique']}")
    typer.echo(final["draft"])


bench_app = typer.Typer(help="Run SWE-bench-compatible benchmarks with full message tracing.")
app.add_typer(bench_app, name="bench")


@bench_app.command("list")
def bench_list(
    dataset: Annotated[
        str, typer.Argument(help="JSONL path or HF name (e.g. princeton-nlp/SWE-bench_Lite).")
    ],
    limit: Annotated[int | None, typer.Option(help="Max instances to show.")] = None,
) -> None:
    """List bench instances without running them."""
    from evolve.bench import load_dataset

    for instance in load_dataset(dataset, limit=limit):
        typer.echo(
            f"{instance.instance_id}  repo={instance.repo} base={instance.base_commit[:12]} "
            f"fail_to_pass={len(instance.fail_to_pass)} pass_to_pass={len(instance.pass_to_pass)}"
        )


@bench_app.command("run")
def bench_run(
    dataset: Annotated[
        str, typer.Argument(help="JSONL path or HF name (e.g. princeton-nlp/SWE-bench_Lite).")
    ],
    limit: Annotated[int | None, typer.Option(help="Max instances to run.")] = None,
    instance: Annotated[
        list[str] | None, typer.Option("--instance", help="Only this instance_id (repeatable).")
    ] = None,
    out: Annotated[str, typer.Option(help="Results JSONL output path.")] = "bench-results.jsonl",
    repos_dir: Annotated[str, typer.Option(help="Where repos are cloned/cached.")] = "bench-repos",
    traces: Annotated[
        str | None,
        typer.Option(help="Trace directory (default: EVOLVE_TRACE_DIRECTORY or .evolve/traces)."),
    ] = None,
    model_ref: Annotated[str | None, typer.Option(help="Model ref 'provider:model_id'.")] = None,
    test_timeout: Annotated[float, typer.Option(help="Per-test-command timeout seconds.")] = 600.0,
    agent_steps: Annotated[
        int, typer.Option(help="Max agent inspection/patch turns per instance.")
    ] = 8,
    turn_timeout: Annotated[
        float, typer.Option(help="Wall-clock timeout per agent turn (seconds).")
    ] = 240.0,
) -> None:
    """Run SWE-bench instances: generate patch, apply, run FAIL_TO_PASS tests."""
    settings = get_settings()
    asyncio.run(
        _run_bench(
            settings,
            dataset,
            limit,
            tuple(instance or ()),
            out,
            repos_dir,
            traces,
            model_ref,
            test_timeout,
            agent_steps,
            turn_timeout,
        )
    )


async def _run_bench(
    settings: Settings,
    dataset: str,
    limit: int | None,
    instance_ids: tuple[str, ...],
    out: str,
    repos_dir: str,
    traces: str | None,
    model_ref: str | None,
    test_timeout: float,
    agent_steps: int,
    turn_timeout: float,
) -> None:
    from pathlib import Path

    from evolve.agent import EvolveFreeChatModel
    from evolve.bench import BenchRunner, load_dataset
    from evolve.providers import PROVIDERS

    instances = load_dataset(dataset, limit=limit, instance_ids=instance_ids)
    if not instances:
        typer.echo("no instances matched")
        raise typer.Exit(code=1)
    secrets = tuple(
        key.get_secret_value()
        for spec in PROVIDERS
        for key in settings.provider_api_keys(spec.provider_id)
    )
    router = build_router(settings)
    try:
        runner = BenchRunner(
            router,
            EvolveFreeChatModel(router=router, model_ref=model_ref),
            repos_dir=Path(repos_dir),
            trace_dir=Path(traces or settings.trace_directory or ".evolve/traces"),
            secrets=secrets,
            test_timeout_s=test_timeout,
            agent_steps=agent_steps,
            turn_timeout_s=turn_timeout,
        )
        summary = await runner.run(instances, Path(out))
    except ProviderError as exc:
        typer.echo(f"bench failed: {exc}")
        raise typer.Exit(code=1) from exc
    finally:
        await router.aclose()
    typer.echo(
        f"run {summary['run_id']}: {summary['resolved']}/{summary['total']} resolved "
        f"({summary['errors']} errors, {summary['skipped']} skipped)"
    )
    typer.echo(f"results: {summary['results_file']}")
    typer.echo(f"traces:  {summary['trace_dir']}")


if __name__ == "__main__":
    app()
