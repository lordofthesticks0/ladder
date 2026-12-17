"""Typer CLI for openplc discovery, Omron USB inspection, probing, and PLC I/O."""

from __future__ import annotations

import json
from pathlib import Path

import typer
from rich.console import Console
from rich.table import Table

import openplc.drivers  # noqa: F401 - ensures built-in drivers register
from openplc.core.driver import PlcDriverError
from openplc.core.models import PlcMode
from openplc.core.registry import registry
from openplc.drivers.easycon.fx3ue import EasyconFX3UEDriver
from openplc.drivers.easycon.transport import DEFAULT_EASYCON_HOST, DEFAULT_EASYCON_PORT
from openplc.drivers.omron.cp1e import OmronCP1EDriver
from openplc.drivers.omron.usb_transport import OMRON_CP1E_PID, OMRON_VID, inspect_usb_device

app = typer.Typer(
    name="openplc",
    help="Universal PLC interface for humans and AI agents.",
    no_args_is_help=True,
)
omron_app = typer.Typer(
    name="omron",
    help="Omron CP1E / SYSMAC USB & FINS commands.",
    no_args_is_help=True,
)
app.add_typer(omron_app, name="omron")
easycon_app = typer.Typer(
    name="easycon",
    help="Easycon FX3UE / FX3U Ethernet (TCP 5556) commands.",
    no_args_is_help=True,
)
app.add_typer(easycon_app, name="easycon")

console = Console()


def _parse_int(token: str) -> int:
    return int(token, 0)


@app.command()
def discover(
    as_json: bool = typer.Option(False, "--json", help="Emit JSON output for automation."),
) -> None:
    """Discover connected PLCs and report driver readiness."""
    devices = registry.discover_all()
    if as_json:
        typer.echo(json.dumps([d.model_dump(mode="json") for d in devices], indent=2))
        return

    if not devices:
        console.print("[yellow]No supported PLC devices found.[/yellow]")
        return

    table = Table(title="Discovered PLC Devices")
    table.add_column("Driver", style="cyan")
    table.add_column("Name", style="bold")
    table.add_column("VID:PID / Target")
    table.add_column("Service")
    table.add_column("Ready")
    table.add_column("Diagnostics")

    for dev in devices:
        vid_pid = (
            f"{dev.vid:04X}:{dev.pid:04X}"
            if dev.vid is not None and dev.pid is not None
            else dev.identifier
        )
        ready_str = "[green]YES[/green]" if dev.ready else "[red]NO[/red]"
        table.add_row(
            dev.driver_name,
            dev.friendly_name,
            vid_pid,
            dev.driver_service or "-",
            ready_str,
            dev.diagnostics or "-",
        )

    console.print(table)
    for dev in devices:
        for note in dev.notes:
            console.print(f"[dim]- {note}[/dim]")


@omron_app.command("inspect")
def omron_inspect(
    vid: str = typer.Option(f"0x{OMRON_VID:04X}", help="USB Vendor ID (hex or decimal)."),
    pid: str = typer.Option(f"0x{OMRON_CP1E_PID:04X}", help="USB Product ID (hex or decimal)."),
    as_json: bool = typer.Option(False, "--json", help="Emit JSON output."),
) -> None:
    """Inspect USB descriptors, endpoints, and libusb/WinUSB readiness."""
    desc = inspect_usb_device(vid=_parse_int(vid), pid=_parse_int(pid))
    if as_json:
        typer.echo(json.dumps(desc.model_dump(mode="json"), indent=2))
        return

    table = Table(title=f"Omron USB Inspection ({desc.vendor_hex}:{desc.product_hex})")
    table.add_column("Field", style="cyan")
    table.add_column("Value")
    table.add_row("Backend Available", str(desc.backend_available))
    table.add_row("Accessible (libusb)", "[green]True[/green]" if desc.accessible else "[red]False[/red]")
    table.add_row("Manufacturer", desc.manufacturer or "-")
    table.add_row("Product", desc.product or "-")
    table.add_row("Serial Number", desc.serial_number or "-")
    table.add_row(
        "Config / Interface",
        f"cfg={desc.configuration_value}, intf={desc.interface_number}, alt={desc.alternate_setting}"
        if desc.configuration_value is not None
        else "-",
    )
    table.add_row(
        "Endpoints",
        ", ".join(
            f"0x{ep.address:02X} ({ep.direction} {ep.transfer_type} {ep.max_packet_size}B)"
            for ep in desc.endpoints
        )
        or "-",
    )
    table.add_row("Diagnosis / Error", desc.error or "None")
    console.print(table)


@omron_app.command("probe")
def omron_probe(
    captures_dir: Path = typer.Option(Path("captures"), help="Directory to store JSON probe logs."),
    timeout: int = typer.Option(300, "--timeout", min=50, help="USB read timeout per probe (ms)."),
    stop_on_reply: bool = typer.Option(
        True,
        "--stop-on-reply/--no-stop-on-reply",
        help="Stop immediately as soon as the PLC returns any bytes.",
    ),
) -> None:
    """Run read-only USB framing probes against a connected CP1E."""
    try:
        with OmronCP1EDriver() as plc:
            attempts = plc.probe_framing(
                capture_dir=captures_dir,
                timeout_ms=timeout,
                extended=True,
                stop_on_reply=stop_on_reply,
            )
    except PlcDriverError as exc:
        console.print(f"[red]Probe aborted:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    table = Table(title="Omron CP1E Read-Only USB Framing Probe")
    table.add_column("Profile", style="cyan")
    table.add_column("Success")
    table.add_column("Reply Hex")
    table.add_column("Summary / Error")
    for attempt in attempts:
        status = "[green]YES[/green]" if attempt.success else "[red]NO[/red]"
        reply_hex = attempt.response_hex or "-"
        detail = attempt.parsed_summary or attempt.error or "-"
        table.add_row(attempt.profile_name, status, reply_hex, detail)
    console.print(table)


@omron_app.command("info")
def omron_info() -> None:
    """Read Omron CP1E controller identification (FINS 05 01)."""
    try:
        with OmronCP1EDriver() as plc:
            info = plc.get_info()
    except PlcDriverError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    typer.echo(json.dumps(info.model_dump(mode="json"), indent=2))


@omron_app.command("status")
def omron_status() -> None:
    """Read Omron CP1E CPU mode and error flags (FINS 06 01)."""
    try:
        with OmronCP1EDriver() as plc:
            status = plc.get_status()
    except PlcDriverError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    typer.echo(json.dumps(status.model_dump(mode="json"), indent=2))


@omron_app.command("ladder")
def omron_ladder(
    as_json: bool = typer.Option(False, "--json", help="Emit JSON output."),
    raw: bool = typer.Option(False, "--raw", help="Include raw 32-bit UM instruction table."),
) -> None:
    """Read and inspect the current ladder program from Omron CP1E User Memory (FINS 03 06)."""
    try:
        with OmronCP1EDriver() as plc:
            prog = plc.read_ladder()
    except PlcDriverError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    if as_json:
        typer.echo(json.dumps(prog.model_dump(mode="json"), indent=2))
        return

    console.print(
        f"[bold cyan]Program:[/bold cyan] {prog.program_name}  "
        f"[dim]({prog.total_bytes} bytes / {prog.total_words} words, magic={prog.magic_hex})[/dim]"
    )
    console.print("\n[bold]Ladder Diagram:[/bold]")
    if prog.ladder_diagram:
        console.print(prog.ladder_diagram, markup=False, highlight=False)
    else:
        console.print("[dim](empty)[/dim]")

    console.print("\n[bold]Mnemonics:[/bold]")
    for step_idx, mnem in enumerate(prog.mnemonics):
        console.print(f"  {step_idx:03d}: {mnem}")

    if raw:
        table = Table(title="CP1E UM Compiled 32-Bit Words")
        table.add_column("Word", style="dim")
        table.add_column("Offset", style="dim")
        table.add_column("Raw Hex", style="cyan")
        table.add_column("Kind")
        table.add_column("Decoded")
        for insn in prog.instructions:
            decoded = f"{insn.mnemonic} {insn.operand}".strip() if insn.operand else insn.mnemonic
            table.add_row(
                str(insn.word_index),
                f"0x{insn.byte_offset:04X}",
                insn.raw_hex,
                insn.kind,
                decoded,
            )
        console.print(table)

    for note in prog.notes:
        console.print(f"\n[dim]Note: {note}[/dim]")


@omron_app.command("backup")
def omron_backup(
    path: Path = typer.Argument(..., help="Output path for the UM binary backup (.bin)."),
) -> None:
    """Back up CP1E User Memory (.bin + .json sidecar) via FINS 03 06."""
    try:
        with OmronCP1EDriver() as plc:
            meta = plc.backup_um(path)
    except PlcDriverError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    typer.echo(json.dumps(meta, indent=2))


@omron_app.command("restore")
def omron_restore(
    path: Path = typer.Argument(..., help="Path to UM binary backup (.bin)."),
    monitor: bool = typer.Option(False, "--monitor", help="Resume in MONITOR mode instead of RUN."),
    yes: bool = typer.Option(False, "--yes", help="Confirm live UM write to the PLC."),
) -> None:
    """Restore a backed-up UM image to the CP1E (requires --yes)."""
    if not yes:
        console.print("[yellow]Dry-run safety check: pass --yes to restore UM to the PLC.[/yellow]")
        raise typer.Exit(code=1)
    resume = PlcMode.MONITOR if monitor else PlcMode.RUN
    try:
        with OmronCP1EDriver() as plc:
            status = plc.restore_um(path, resume_mode=resume)
    except PlcDriverError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    typer.echo(json.dumps(status.model_dump(mode="json"), indent=2))


@omron_app.command("stop")
def omron_stop(
    yes: bool = typer.Option(False, "--yes", help="Confirm switching PLC to PROGRAM mode."),
) -> None:
    """Switch the CP1E CPU to PROGRAM mode (FINS 04 02)."""
    if not yes:
        console.print("[yellow]Refusing CPU mode change without --yes.[/yellow]")
        raise typer.Exit(code=1)
    try:
        with OmronCP1EDriver() as plc:
            status = plc.stop()
    except PlcDriverError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    typer.echo(json.dumps(status.model_dump(mode="json"), indent=2))


@omron_app.command("run")
def omron_run(
    monitor: bool = typer.Option(False, "--monitor", help="Start in MONITOR mode instead of RUN."),
    yes: bool = typer.Option(False, "--yes", help="Confirm switching PLC to RUN/MONITOR mode."),
) -> None:
    """Switch the CP1E CPU to RUN or MONITOR mode (FINS 04 01)."""
    if not yes:
        console.print("[yellow]Refusing CPU mode change without --yes.[/yellow]")
        raise typer.Exit(code=1)
    target = PlcMode.MONITOR if monitor else PlcMode.RUN
    try:
        with OmronCP1EDriver() as plc:
            status = plc.run(mode=target)
    except PlcDriverError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    typer.echo(json.dumps(status.model_dump(mode="json"), indent=2))


@omron_app.command("read")
def omron_read(
    area: str = typer.Argument(..., help="Memory area (CIO, DM, WR, HR, AR, TIM, CNT)."),
    address: int = typer.Argument(..., help="Starting word address."),
    count: int = typer.Option(1, "--count", "-c", min=1, help="Number of words to read."),
) -> None:
    """Read word registers from the Omron CP1E."""
    try:
        with OmronCP1EDriver() as plc:
            result = plc.read_memory(area=area, address=address, count=count)
    except PlcDriverError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    typer.echo(json.dumps(result.model_dump(mode="json"), indent=2))


@omron_app.command("write")
def omron_write(
    area: str = typer.Argument(..., help="Memory area (CIO, DM, WR, HR, AR)."),
    address: int = typer.Argument(..., help="Starting word address."),
    values: list[str] = typer.Argument(..., help="16-bit word values (decimal or 0x hex)."),
    yes: bool = typer.Option(False, "--yes", help="Confirm live write to the PLC."),
) -> None:
    """Write word registers to the Omron CP1E (dry-run unless --yes is passed)."""
    parsed_values = [_parse_int(v) for v in values]
    try:
        if not yes:
            plc = OmronCP1EDriver()
            result = plc.write_memory(area=area, address=address, values=parsed_values, dry_run=True)
            console.print("[yellow]Dry-run only (pass --yes to write to the PLC):[/yellow]")
            typer.echo(json.dumps(result.model_dump(mode="json"), indent=2))
            return

        with OmronCP1EDriver() as plc:
            result = plc.write_memory(area=area, address=address, values=parsed_values, dry_run=False)
    except PlcDriverError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    typer.echo(json.dumps(result.model_dump(mode="json"), indent=2))


@easycon_app.command("probe")
def easycon_probe(
    host: str = typer.Option(DEFAULT_EASYCON_HOST, "--host", help="Easycon PLC IPv4 address."),
    port: int = typer.Option(DEFAULT_EASYCON_PORT, "--port", help="Easycon MELSOFT TCP port."),
    captures_dir: Path = typer.Option(Path("captures"), help="Directory to store JSON probe logs."),
    timeout: int = typer.Option(500, "--timeout", min=50, help="TCP read timeout per probe (ms)."),
) -> None:
    """Run strictly read-only TCP 5556 protocol probes against an Easycon FX3UE PLC."""
    try:
        with EasyconFX3UEDriver(host=host, port=port) as plc:
            attempts = plc.probe_protocol(capture_dir=captures_dir, timeout_ms=timeout)
    except PlcDriverError as exc:
        console.print(f"[red]Probe aborted:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    table = Table(title=f"Easycon FX3UE Read-Only Probe ({host}:{port})")
    table.add_column("Probe", style="cyan")
    table.add_column("Success")
    table.add_column("Reply Hex")
    table.add_column("Summary / Error")
    for attempt in attempts:
        status_str = "[green]YES[/green]" if attempt.success else "[red]NO[/red]"
        reply_hex = attempt.response_hex or "-"
        detail = attempt.parsed_summary or attempt.error or "-"
        table.add_row(attempt.profile_name, status_str, reply_hex, detail)
    console.print(table)


@easycon_app.command("info")
def easycon_info(
    host: str = typer.Option(DEFAULT_EASYCON_HOST, "--host", help="Easycon PLC IPv4 address."),
    port: int = typer.Option(DEFAULT_EASYCON_PORT, "--port", help="Easycon MELSOFT TCP port."),
) -> None:
    """Read Easycon FX3UE controller info, RTC, IP, MAC, and scan time (E00 0x8000)."""
    try:
        with EasyconFX3UEDriver(host=host, port=port) as plc:
            info = plc.get_info()
    except PlcDriverError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    typer.echo(json.dumps(info.model_dump(mode="json"), indent=2))


@easycon_app.command("status")
def easycon_status(
    host: str = typer.Option(DEFAULT_EASYCON_HOST, "--host", help="Easycon PLC IPv4 address."),
    port: int = typer.Option(DEFAULT_EASYCON_PORT, "--port", help="Easycon MELSOFT TCP port."),
) -> None:
    """Read Easycon FX3UE CPU mode and fault flags (M8000.. / D8061..)."""
    try:
        with EasyconFX3UEDriver(host=host, port=port) as plc:
            status = plc.get_status()
    except PlcDriverError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    typer.echo(json.dumps(status.model_dump(mode="json"), indent=2))


@easycon_app.command("read")
def easycon_read(
    area: str = typer.Argument(..., help="Memory area (D, SD, T, C, C32, M, SM, X, Y, S, CC)."),
    address: int = typer.Argument(..., help="Starting register or word address."),
    count: int = typer.Option(1, "--count", "-c", min=1, help="Number of elements to read."),
    host: str = typer.Option(DEFAULT_EASYCON_HOST, "--host", help="Easycon PLC IPv4 address."),
    port: int = typer.Option(DEFAULT_EASYCON_PORT, "--port", help="Easycon MELSOFT TCP port."),
) -> None:
    """Read registers or bit-packed words from the Easycon FX3UE PLC."""
    try:
        with EasyconFX3UEDriver(host=host, port=port) as plc:
            result = plc.read_memory(area=area, address=address, count=count)
    except PlcDriverError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    typer.echo(json.dumps(result.model_dump(mode="json"), indent=2))


@easycon_app.command("write")
def easycon_write(
    area: str = typer.Argument(..., help="Memory area (D, SD, T, C, C32, M, SM, Y, S, CC)."),
    address: int = typer.Argument(..., help="Starting register or word address."),
    values: list[str] = typer.Argument(..., help="Word values (decimal or 0x hex)."),
    host: str = typer.Option(DEFAULT_EASYCON_HOST, "--host", help="Easycon PLC IPv4 address."),
    port: int = typer.Option(DEFAULT_EASYCON_PORT, "--port", help="Easycon MELSOFT TCP port."),
    yes: bool = typer.Option(False, "--yes", help="Confirm live write to the PLC."),
) -> None:
    """Write registers to the Easycon FX3UE PLC (dry-run unless --yes is passed)."""
    parsed_values = [_parse_int(v) for v in values]
    try:
        if not yes:
            plc = EasyconFX3UEDriver(host=host, port=port)
            result = plc.write_memory(area=area, address=address, values=parsed_values, dry_run=True)
            console.print("[yellow]Dry-run only (pass --yes to write to the PLC):[/yellow]")
            typer.echo(json.dumps(result.model_dump(mode="json"), indent=2))
            return

        with EasyconFX3UEDriver(host=host, port=port) as plc:
            result = plc.write_memory(area=area, address=address, values=parsed_values, dry_run=False)
    except PlcDriverError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    typer.echo(json.dumps(result.model_dump(mode="json"), indent=2))


@easycon_app.command("ladder")
def easycon_ladder(
    as_json: bool = typer.Option(False, "--json", help="Emit JSON output."),
    raw: bool = typer.Option(False, "--raw", help="Include raw step hex column."),
    limit: int = typer.Option(0, "--limit", min=0, help="Max instructions to display (0 = all)."),
    host: str = typer.Option(DEFAULT_EASYCON_HOST, "--host", help="Easycon PLC IPv4 address."),
    port: int = typer.Option(DEFAULT_EASYCON_PORT, "--port", help="Easycon MELSOFT TCP port."),
) -> None:
    """Read and decode the compiled ladder program from Easycon FX3UE (E01 0x805C)."""
    try:
        with EasyconFX3UEDriver(host=host, port=port) as plc:
            prog = plc.read_ladder()
    except PlcDriverError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc

    if as_json:
        typer.echo(json.dumps(prog.model_dump(mode="json"), indent=2))
        return

    cap = prog.parameters.capacity_steps if prog.parameters else None
    console.print(
        f"[bold cyan]Easycon FX3UE Ladder:[/bold cyan] {prog.total_steps} steps "
        f"({prog.total_bytes} bytes, {prog.instruction_count} instructions, "
        f"unknown={prog.unknown_count}, param_capacity={cap or 'unknown'})"
    )
    insns = prog.instructions[:limit] if limit > 0 else prog.instructions
    if raw:
        table = Table(title="Easycon FX3UE Compiled Instructions")
        table.add_column("Step", style="dim")
        table.add_column("Offset", style="dim")
        table.add_column("Kind")
        table.add_column("Instruction", style="cyan")
        table.add_column("Raw Hex")
        for insn in insns:
            text = f"{insn.mnemonic} {' '.join(insn.operands)}".strip()
            table.add_row(
                str(insn.step),
                f"0x{insn.byte_offset:04X}",
                insn.kind,
                text,
                insn.raw_hex,
            )
        console.print(table)
    else:
        for insn in insns:
            text = f"{insn.mnemonic} {' '.join(insn.operands)}".strip()
            console.print(f"  {insn.step:04d}: {text}")
    if limit > 0 and len(prog.instructions) > limit:
        console.print(f"[dim]... ({len(prog.instructions) - limit} more instructions)[/dim]")


@easycon_app.command("backup")
def easycon_backup(
    path: Path = typer.Argument(..., help="Output path for the ladder binary backup (.bin)."),
    host: str = typer.Option(DEFAULT_EASYCON_HOST, "--host", help="Easycon PLC IPv4 address."),
    port: int = typer.Option(DEFAULT_EASYCON_PORT, "--port", help="Easycon MELSOFT TCP port."),
) -> None:
    """Back up Easycon FX3UE compiled ladder (.bin + .json sidecar) read-only."""
    try:
        with EasyconFX3UEDriver(host=host, port=port) as plc:
            meta = plc.backup_program(path)
    except PlcDriverError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    typer.echo(json.dumps(meta, indent=2))


@easycon_app.command("stop")
def easycon_stop(
    host: str = typer.Option(DEFAULT_EASYCON_HOST, "--host", help="Easycon PLC IPv4 address."),
    port: int = typer.Option(DEFAULT_EASYCON_PORT, "--port", help="Easycon MELSOFT TCP port."),
    yes: bool = typer.Option(False, "--yes", help="Confirm switching Easycon PLC to STOP mode."),
) -> None:
    """Switch the Easycon FX3UE CPU to STOP mode (E7 2560 / M8037 ON)."""
    if not yes:
        console.print("[yellow]Refusing CPU mode change without --yes.[/yellow]")
        raise typer.Exit(code=1)
    try:
        with EasyconFX3UEDriver(host=host, port=port) as plc:
            status = plc.stop()
    except PlcDriverError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    typer.echo(json.dumps(status.model_dump(mode="json"), indent=2))


@easycon_app.command("run")
def easycon_run(
    host: str = typer.Option(DEFAULT_EASYCON_HOST, "--host", help="Easycon PLC IPv4 address."),
    port: int = typer.Option(DEFAULT_EASYCON_PORT, "--port", help="Easycon MELSOFT TCP port."),
    yes: bool = typer.Option(False, "--yes", help="Confirm switching Easycon PLC to RUN mode."),
) -> None:
    """Switch the Easycon FX3UE CPU to RUN mode (M8037 OFF + M8035/M8036 ON)."""
    if not yes:
        console.print("[yellow]Refusing CPU mode change without --yes.[/yellow]")
        raise typer.Exit(code=1)
    try:
        with EasyconFX3UEDriver(host=host, port=port) as plc:
            status = plc.run()
    except PlcDriverError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    typer.echo(json.dumps(status.model_dump(mode="json"), indent=2))


@easycon_app.command("force")
def easycon_force(
    device: str = typer.Argument(..., help="FX3U bit device (e.g. M1534, Y001)."),
    state: str = typer.Argument(..., help="Target state: on/off or 1/0."),
    host: str = typer.Option(DEFAULT_EASYCON_HOST, "--host", help="Easycon PLC IPv4 address."),
    port: int = typer.Option(DEFAULT_EASYCON_PORT, "--port", help="Easycon MELSOFT TCP port."),
    yes: bool = typer.Option(False, "--yes", help="Confirm live bit force on the PLC."),
) -> None:
    """Force a single FX3U bit ON (E7) or OFF (E8) (dry-run unless --yes is passed)."""
    val_str = state.strip().lower()
    if val_str in ("1", "on", "true"):
        val = True
    elif val_str in ("0", "off", "false"):
        val = False
    else:
        console.print(f"[red]Error:[/red] Invalid state {state!r}; expected on/off or 1/0.")
        raise typer.Exit(code=1)
    try:
        if not yes:
            plc = EasyconFX3UEDriver(host=host, port=port)
            result = plc.force_coil(device, val, dry_run=True)
            console.print("[yellow]Dry-run only (pass --yes to force bit on the PLC):[/yellow]")
            typer.echo(json.dumps(result.model_dump(mode="json"), indent=2))
            return
        with EasyconFX3UEDriver(host=host, port=port) as plc:
            result = plc.force_coil(device, val, dry_run=False)
    except PlcDriverError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    typer.echo(json.dumps(result.model_dump(mode="json"), indent=2))


@easycon_app.command("restore")
def easycon_restore(
    path: Path = typer.Argument(..., help="Path to backed-up FX3U ladder binary (.bin)."),
    no_run: bool = typer.Option(False, "--no-run", help="Leave PLC in STOP mode after upload."),
    host: str = typer.Option(DEFAULT_EASYCON_HOST, "--host", help="Easycon PLC IPv4 address."),
    port: int = typer.Option(DEFAULT_EASYCON_PORT, "--port", help="Easycon MELSOFT TCP port."),
    yes: bool = typer.Option(False, "--yes", help="Confirm live ladder write to the PLC."),
) -> None:
    """Restore a backed-up .bin ladder image to the Easycon FX3UE (requires --yes)."""
    if not yes:
        console.print("[yellow]Dry-run safety check: pass --yes to upload ladder to the PLC.[/yellow]")
        raise typer.Exit(code=1)
    try:
        with EasyconFX3UEDriver(host=host, port=port) as plc:
            status = plc.restore_program(path, resume_run=not no_run)
    except PlcDriverError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    typer.echo(json.dumps(status.model_dump(mode="json"), indent=2))


@easycon_app.command("upload")
def easycon_upload(
    path: Path = typer.Argument(..., help="Path to FX3U mnemonic ladder text file (one instruction per line)."),
    no_run: bool = typer.Option(False, "--no-run", help="Leave PLC in STOP mode after upload."),
    host: str = typer.Option(DEFAULT_EASYCON_HOST, "--host", help="Easycon PLC IPv4 address."),
    port: int = typer.Option(DEFAULT_EASYCON_PORT, "--port", help="Easycon MELSOFT TCP port."),
    yes: bool = typer.Option(False, "--yes", help="Confirm live ladder compilation and upload to the PLC."),
) -> None:
    """Compile a mnemonic ladder file and upload it to Easycon FX3UE (dry-run unless --yes)."""
    if not path.exists():
        console.print(f"[red]Error:[/red] Ladder file not found: {path}")
        raise typer.Exit(code=1)
    lines = path.read_text(encoding="utf-8").splitlines()
    try:
        if not yes:
            plc = EasyconFX3UEDriver(host=host, port=port)
            result = plc.upload_ladder(lines, resume_run=not no_run, dry_run=True)
            console.print("[yellow]Dry-run only (pass --yes to upload compiled ladder to the PLC):[/yellow]")
            typer.echo(json.dumps(result, indent=2))
            return
        with EasyconFX3UEDriver(host=host, port=port) as plc:
            result = plc.upload_ladder(lines, resume_run=not no_run, dry_run=False)
    except PlcDriverError as exc:
        console.print(f"[red]Error:[/red] {exc}")
        raise typer.Exit(code=1) from exc
    typer.echo(json.dumps(result, indent=2))


if __name__ == "__main__":
    app()
