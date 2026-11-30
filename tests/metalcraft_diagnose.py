# tests/metalcraft_diagnose.py
# -*- coding: utf-8 -*-
"""
🔬 Metalcraft Diagnostic — Autópsia do Motor de Build.
Investiga por que o NexusMetalEngine não está passando -shared ao GCC.
"""
import os
import sys
import subprocess
import toml
from pathlib import Path

# Cores
G = "\x1b[32m"
R = "\x1b[31m"
Y = "\x1b[33m"
C = "\x1b[36m"
W = "\x1b[0m"

def header(title):
    print(f"\n{C}{'='*60}")
    print(f"  {title}")
    print(f"{'='*60}{W}")

def check(label, condition, detail=""):
    status = f"{G}✔{W}" if condition else f"{R}✘{W}"
    print(f"  {status} {label}")
    if detail:
        print(f"     {Y}→ {detail}{W}")
    return condition

def main():
    root = Path(__file__).resolve().parent.parent
    print(f"\n{C}🔬 [METALCRAFT DIAGNOSTIC] Raiz do projeto: {root}{W}")

    # ========================================
    # 1. VERIFICAR O METALCRAFT.TOML
    # ========================================
    header("1. ANÁLISE DO METALCRAFT.TOML")
    toml_path = root / "metalcraft.toml"
    if not check("metalcraft.toml existe", toml_path.exists(), str(toml_path)):
        print(f"{R}  ABORTANDO: Sem contrato de build.{W}")
        return

    try:
        config = toml.load(str(toml_path))
        check("TOML parseado com sucesso", True)
    except Exception as e:
        check("TOML parseado com sucesso", False, str(e))
        return

    project = config.get("project", {})
    compiler = config.get("compiler", {})
    paths = config.get("paths", {})

    proj_type = project.get("type", "NÃO DEFINIDO")
    check(f"project.type = '{proj_type}'", proj_type == "shared_lib",
          "Deve ser 'shared_lib' para gerar .dll")

    cflags = compiler.get("cflags", [])
    has_shared = "-shared" in cflags
    check(f"compiler.cflags = {cflags}", has_shared,
          "Deve conter '-shared' para evitar WinMain")

    sources_pattern = paths.get("sources", [])
    check(f"paths.sources = {sources_pattern}", len(sources_pattern) > 0)

    output_dir = paths.get("output", "bin/")
    check(f"paths.output = '{output_dir}'", True)

    # ========================================
    # 2. LOCALIZAR O GCC DO DOXOADE
    # ========================================
    header("2. LOCALIZAÇÃO DO GCC (Toolchain)")

    # O Doxoade usa o w64devkit embutido
    doxoade_root = Path(os.environ.get("DOXOADE_PROJECT_ROOT", ""))
    if not doxoade_root.exists():
        # Tenta encontrar via __file__ do doxoade
        for p in sys.path:
            candidate = Path(p) / "doxoade"
            if (candidate / "thirdparty" / "w64devkit").exists():
                doxoade_root = candidate
                break

    w64_paths = [
        doxoade_root / "thirdparty" / "w64devkit" / "bin" / "gcc.exe",
        Path(r"C:\Users\olDox222\Documents\A20251122\DOSSIER\Altonomo\Projetos_E_Programas\Projeto OADE\doxoade\thirdparty\w64devkit\bin\gcc.exe"),
    ]

    gcc_path = None
    for p in w64_paths:
        if p.exists():
            gcc_path = p
            break

    # Também verifica o PATH
    import shutil
    gcc_in_path = shutil.which("gcc")

    check(f"GCC no PATH do sistema", gcc_in_path is not None,
          str(gcc_in_path) if gcc_in_path else "Não encontrado")
    check(f"GCC do w64devkit (Doxoade)", gcc_path is not None,
          str(gcc_path) if gcc_path else "Não encontrado")

    active_gcc = str(gcc_path) if gcc_path else (gcc_in_path or "gcc")
    print(f"\n  {C}GCC ativo para este teste: {active_gcc}{W}")

    # ========================================
    # 3. VERIFICAR ARQUIVOS FONTE
    # ========================================
    header("3. ARQUIVOS FONTE")
    from glob import glob
    for pattern in sources_pattern:
        full_pattern = str(root / pattern)
        files = glob(full_pattern)
        check(f"Pattern '{pattern}' → {len(files)} arquivo(s)", len(files) > 0)
        for f in files:
            size = os.path.getsize(f)
            print(f"     {G}→ {f} ({size} bytes){W}")

    # ========================================
    # 4. SIMULAR O COMANDO DO NEXUSMETALENGINE
    # ========================================
    header("4. SIMULAÇÃO DO COMANDO DE BUILD")

    # O que o metal_engine.py DEVERIA montar:
    source_files = []
    for pattern in sources_pattern:
        source_files.extend(glob(str(root / pattern)))

    out_dir = root / output_dir
    out_dir.mkdir(parents=True, exist_ok=True)
    out_file = out_dir / f"{project.get('name', 'output')}.dll"

    # Comando CORRETO (com -shared)
    cmd_correct = [
        active_gcc,
        "-shared",  # ← A flag crítica
        f"-O{compiler.get('opt', '2')}",
        f"-std={compiler.get('std', 'c11')}",
        "-o", str(out_file),
        *source_files
    ]

    # Comando ERRADO (sem -shared, é o que provavelmente está acontecendo)
    cmd_wrong = [
        active_gcc,
        f"-O{compiler.get('opt', '2')}",
        f"-std={compiler.get('std', 'c11')}",
        "-o", str(out_file).replace(".dll", ".exe"),
        *source_files
    ]

    print(f"\n  {G}Comando CORRETO (com -shared):{W}")
    print(f"  {' '.join(cmd_correct)}")
    print(f"\n  {R}Comando ERRADO (sem -shared, causa WinMain):{W}")
    print(f"  {' '.join(cmd_wrong)}")

    # ========================================
    # 5. TESTE REAL DE COMPILAÇÃO
    # ========================================
    header("5. TESTE REAL DE COMPILAÇÃO")

    print(f"\n  {C}Testando comando CORRETO...{W}")
    try:
        result = subprocess.run(
            cmd_correct,
            capture_output=True, text=True, timeout=60
        )
        if result.returncode == 0:
            check("Compilação com -shared", True, f"Gerou: {out_file}")
            if out_file.exists():
                size = out_file.stat().st_size
                print(f"     {G}→ Tamanho: {size} bytes{W}")
        else:
            check("Compilação com -shared", False, result.stderr.strip()[:200])
    except Exception as e:
        check("Compilação com -shared", False, str(e))

    # ========================================
    # 6. INSPECIONAR O NEXUSMETALENGINE
    # ========================================
    header("6. INSPEÇÃO DO NexusMetalEngine")

    try:
        from doxoade.tools.metalcraft.metal_engine import NexusMetalEngine
        engine = NexusMetalEngine(str(root))

        check("NexusMetalEngine instanciado", True)
        check("Config carregada", engine.config is not None)

        if engine.config:
            eng_type = engine.config.get("project", {}).get("type", "N/A")
            eng_cflags = engine.config.get("compiler", {}).get("cflags", [])
            check(f"Engine vê type='{eng_type}'", eng_type == "shared_lib")
            check(f"Engine vê cflags={eng_cflags}", "-shared" in eng_cflags)

        # Tenta descobrir como o engine monta o comando
        # Inspeccionando o método build
        import inspect
        source = inspect.getsource(engine.build)
        has_shared_logic = "-shared" in source or "shared_lib" in source
        check("Engine tem lógica para -shared/shared_lib", has_shared_logic,
              "Se ✘, o engine IGNORA o type e cflags do TOML!")

        if not has_shared_logic:
            print(f"\n  {R}{'!'*50}{W}")
            print(f"  {R}  DIAGNÓSTICO FINAL: O NexusMetalEngine NÃO tem{W}")
            print(f"  {R}  lógica para interpretar 'type=shared_lib' ou{W}")
            print(f"  {R}  'cflags' do metalcraft.toml. Ele SEMPRE compila{W}")
            print(f"  {R}  como executável (.exe), ignorando o contrato.{W}")
            print(f"  {R}{'!'*50}{W}")
            print(f"\n  {Y}  SOLUÇÃO: Patch no metal_engine.py para ler{W}")
            print(f"  {Y}  config['project']['type'] e injetar -shared.{W}")

    except ImportError as e:
        check("NexusMetalEngine importável", False, str(e))
    except Exception as e:
        check("NexusMetalEngine inspecionado", False, str(e))

    # ========================================
    # RESUMO
    # ========================================
    header("RESUMO")
    print(f"""
  {C}O comando manual funciona:{W}
    gcc -shared -O3 -o bin/thoth_engine.dll src/native/text_processor.c

  {R}O doxoade metal build falha porque:{W}
    O NexusMetalEngine (metal_engine.py) NÃO lê o campo
    'type = shared_lib' nem o 'cflags = ["-shared"]' do TOML.
    Ele sempre monta o comando como se fosse um executável,
    causando o 'undefined reference to WinMain'.

  {G}Próximo passo:{W}
    Aplicar patch no metal_engine.py para respeitar o TOML.
""")

if __name__ == "__main__":
    main()