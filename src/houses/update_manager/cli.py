"""Interface Click para build, validate, apply, rollback e recover (UP-6B–UP-6E)."""

from __future__ import annotations

from pathlib import Path

import click

from .applicator import apply_update_package, validate_update_package
from .recovery import inspect_update_transaction, recover_update_transaction, rollback_update_transaction
from .cli_support import resolve_project_root
from .errors import (
    E_COMPATIBILITY,
    E_CONFLICT,
    E_DEPENDENCY,
    E_HASH,
    E_IO,
    E_MANIFEST,
    E_PATH,
    E_PROTECTED,
    E_ROLLBACK,
    UpdateError,
)
from .generator import generate_update_package


_EXIT_CODES = {
    E_MANIFEST: 3,
    E_HASH: 3,
    E_PATH: 3,
    E_PROTECTED: 3,
    E_COMPATIBILITY: 3,
    E_DEPENDENCY: 3,
    E_CONFLICT: 4,
    E_IO: 5,
    E_ROLLBACK: 6,
}


class UpdateCliError(click.ClickException):
    """Erro operacional com código de saída estável."""

    def __init__(self, error: UpdateError):
        super().__init__(error.message)
        self.exit_code = _EXIT_CODES.get(error.code, 1)


def _run(operation):
    try:
        return operation()
    except UpdateError as exc:
        raise UpdateCliError(exc) from exc


def _print_build_report(report: dict) -> None:
    click.echo("Pacote gerado:")
    click.echo(f"  Projeto: {report['project']} {report['project_version']}")
    click.echo(f"  Commit: {report['source_commit']}")
    click.echo(f"  Arquivo: {report['archive']}")
    click.echo(f"  SHA-256: {report['archive_sha256']}")
    click.echo(f"  Arquivos: {report['file_count']}")
    click.echo(f"  Payload: {report['payload_bytes']} bytes")
    click.echo(f"  Excluídos: {report['excluded_file_count']}")
    click.echo(f"  Relatório: {Path(report['archive']).with_suffix('.report.json')}")


def _print_validation_report(report: dict) -> None:
    click.echo("Pacote válido; nenhuma alteração foi realizada.")
    click.echo(f"  Projeto: {report['project']}")
    click.echo(f"  Versão instalada: {report['current_version'] or 'não identificada'}")
    click.echo(f"  Versão do pacote: {report['package_version']}")
    click.echo(f"  Commit de origem: {report['source_commit']}")
    click.echo(f"  SHA-256: {report['archive_sha256']}")
    click.echo(f"  Arquivos: {report['file_count']}")
    click.echo(
        "  Plano: "
        f"criar={report['create_count']}, "
        f"substituir={report['replace_count']}, "
        f"inalterados={report['unchanged_count']}"
    )
    if report["dependencies_checked"]:
        click.echo("  Dependências Python verificadas:")
        for item in report["dependencies_checked"]:
            click.echo(f"    - {item}")
    if report["external_dependencies"]:
        click.echo("  Dependências externas declaradas:")
        for item in report["external_dependencies"]:
            click.echo(f"    - {item}")


@click.group("update")
def update_group():
    """Operações seguras de atualização do Thotharchive."""


@update_group.command("build")
@click.option(
    "--root",
    required=True,
    type=click.Path(exists=True, file_okay=False, dir_okay=True, path_type=Path),
    help="Raiz do clone Thotharchive limpo.",
)
@click.option(
    "--out",
    "output_path",
    required=True,
    type=click.Path(path_type=Path),
    help="ZIP de saída, obrigatoriamente fora da raiz do projeto.",
)
def build_command(root: Path, output_path: Path) -> None:
    """Gera um ZIP reproduzível e seu relatório JSON; não instala nada."""
    report = _run(
        lambda: generate_update_package(
            resolve_project_root(root),
            output_path,
        )
    )
    _print_build_report(report)


@update_group.command("validate")
@click.argument("package_path", type=click.Path(path_type=Path))
@click.option(
    "--root",
    required=True,
    type=click.Path(exists=True, file_okay=False, dir_okay=True, path_type=Path),
    help="Raiz da instalação Thotharchive que será inspecionada.",
)
@click.option(
    "--replace-existing",
    is_flag=True,
    help="Somente simula a validação autorizando conflitos de substituição; não escreve arquivos.",
)
def validate_command(package_path: Path, root: Path, replace_existing: bool) -> None:
    """Valida pacote, hashes, runtime, dependências e destinos sem escrever."""
    report = _run(
        lambda: validate_update_package(
            package_path,
            resolve_project_root(root),
            replace_existing=replace_existing,
        )
    )
    _print_validation_report(report)


@update_group.command("apply")
@click.argument("package_path", type=click.Path(exists=True, dir_okay=False, path_type=Path))
@click.option(
    "--root",
    required=True,
    type=click.Path(exists=True, file_okay=False, dir_okay=True, path_type=Path),
    help="Raiz da instalação Thotharchive que será atualizada.",
)
@click.option(
    "--replace-existing",
    is_flag=True,
    help="Autoriza substituir arquivos divergentes, mediante confirmação adicional.",
)
def apply_command(package_path: Path, root: Path, replace_existing: bool) -> None:
    """Aplica pacote após preflight e confirmação explícita."""
    project_root = _run(lambda: resolve_project_root(root))
    validation = _run(
        lambda: validate_update_package(
            package_path,
            project_root,
            replace_existing=replace_existing,
        )
    )

    click.echo("Preflight concluído. Nenhuma alteração foi realizada ainda.")
    click.echo(f"  Projeto: {validation['project']}")
    click.echo(f"  Versão instalada: {validation['current_version'] or 'não identificada'}")
    click.echo(f"  Versão do pacote: {validation['package_version']}")
    click.echo(f"  Commit de origem: {validation['source_commit']}")
    click.echo(f"  SHA-256: {validation['archive_sha256']}")
    click.echo(
        "  Plano: "
        f"criar={validation['create_count']}, "
        f"substituir={validation['replace_count']}, "
        f"inalterados={validation['unchanged_count']}"
    )
    changes = [item for item in validation["files"] if item["action"] != "unchanged"]
    if changes:
        click.echo("  Alterações propostas:")
        for item in changes:
            if item["action"] == "replace":
                click.echo(
                    f"    SUBSTITUIR {item['path']} "
                    f"(atual={item['existing_sha256']}, pacote={item['sha256']})"
                )
            else:
                click.echo(f"    CRIAR {item['path']} (sha256={item['sha256']})")
    else:
        click.echo("  Nenhum arquivo precisa ser criado ou substituído.")
    if validation["dependencies_checked"]:
        click.echo("  Dependências Python verificadas (não instaladas):")
        for item in validation["dependencies_checked"]:
            click.echo(f"    - {item}")
    if validation["external_dependencies"]:
        click.echo("  Dependências externas (não instaladas):")
        for item in validation["external_dependencies"]:
            click.echo(f"    - {item}")

    if validation["replace_count"] and not replace_existing:
        raise UpdateCliError(
            UpdateError(
                E_CONFLICT,
                "O plano contém substituições. Repita com --replace-existing para autorizar "
                "a substituição e confirme novamente.",
            )
        )

    if not click.confirm("Aplicar este pacote nesta instalação?", default=False):
        click.echo("Aplicação cancelada; nenhuma alteração foi realizada.")
        return

    report = _run(
        lambda: apply_update_package(
            package_path,
            project_root,
            replace_existing=replace_existing,
            expected_validation=validation,
        )
    )
    click.echo("Atualização aplicada.")
    click.echo(f"  Estado: {report['state']}")
    click.echo(f"  Transação: {report['transaction_id']}")
    click.echo(f"  Journal: {report['journal']}")
    click.echo(f"  Backups: {report['backup_directory']}")
    click.echo(
        "  Arquivos: "
        f"criados={report['create_count']}, "
        f"substituídos={report['replace_count']}, "
        f"inalterados={report['unchanged_count']}"
    )



def _transaction_command(
    transaction_id: str,
    root: Path,
    *,
    recover: bool,
) -> None:
    """Inspeciona e confirma uma operação de rollback/recovery."""
    project_root = _run(lambda: resolve_project_root(root))
    report = _run(lambda: inspect_update_transaction(project_root, transaction_id))
    state = report["state"]

    if recover and state not in {"ROLLING_BACK", "RECOVERY_REQUIRED"}:
        raise UpdateCliError(
            UpdateError(
                E_ROLLBACK,
                "recover só retoma rollback interrompido; "
                f"estado atual da transação: {state}. Use rollback se deseja iniciar uma reversão.",
            )
        )

    operation = "Retomar rollback" if recover else "Reverter atualização"
    click.echo(f"Transação: {report['transaction_id']}")
    click.echo(f"  Estado: {state}")
    click.echo(f"  Projeto: {report['project']}")
    click.echo(
        f"  Versão: {report['previous_version'] or 'desconhecida'} "
        f"-> {report['applied_version'] or 'desconhecida'}"
    )
    click.echo(f"  Commit de origem: {report['source_commit'] or 'não informado'}")
    click.echo(f"  SHA-256 do pacote: {report['archive_sha256'] or 'não informado'}")
    click.echo(
        "  Plano original: "
        f"criados={report['create_count']}, "
        f"substituídos={report['replace_count']}, "
        f"inalterados={report['unchanged_count']}"
    )
    affected = [item for item in report["files"] if item["action"] != "unchanged"]
    if affected:
        click.echo("  Arquivos afetados:")
        for item in affected:
            click.echo(f"    {item['action'].upper()} {item['path']} [status={item['status']}]")
    else:
        click.echo("  A transação não alterou arquivos.")

    if not recover and state == "ROLLED_BACK":
        click.echo("A transação já está totalmente revertida; nenhuma ação necessária.")
        return

    if not click.confirm(f"{operation} nesta instalação?", default=False):
        click.echo("Operação cancelada; nenhuma alteração foi realizada.")
        return

    action = recover_update_transaction if recover else rollback_update_transaction
    result = _run(
        lambda: action(
            project_root,
            transaction_id,
            expected_inspection=report,
        )
    )
    click.echo("Recuperação concluída." if recover else "Rollback concluído.")
    click.echo(f"  Estado: {result['state']}")
    click.echo(f"  Transação: {result['transaction_id']}")
    click.echo(
        "  Resultado: "
        f"restaurados={result.get('restored', 0)}, "
        f"removidos={result.get('removed', 0)}, "
        f"inalterados={result.get('unchanged', 0)}"
    )


@update_group.command("rollback")
@click.argument("transaction_id")
@click.option(
    "--root",
    required=True,
    type=click.Path(exists=True, file_okay=False, dir_okay=True, path_type=Path),
    help="Raiz da instalação Thotharchive que contém a transação.",
)
def rollback_command(transaction_id: str, root: Path) -> None:
    """Reverte uma atualização aplicada, preservando journal e backups."""
    _transaction_command(transaction_id, root, recover=False)


@update_group.command("recover")
@click.argument("transaction_id")
@click.option(
    "--root",
    required=True,
    type=click.Path(exists=True, file_okay=False, dir_okay=True, path_type=Path),
    help="Raiz da instalação Thotharchive que contém o rollback interrompido.",
)
def recover_command(transaction_id: str, root: Path) -> None:
    """Retoma rollback interrompido; não retoma aplicação de pacotes."""
    _transaction_command(transaction_id, root, recover=True)


def register_update_commands(root_group: click.Group) -> None:
    """Registra o grupo update no comando raiz do Thotharchive."""
    root_group.add_command(update_group)
