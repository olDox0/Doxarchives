# src/houses/thoth_engine/forensic_viewer.py
# -*- coding: utf-8 -*-
"""
Forensic Viewer — Comparativo Visual Side-by-Side.
Gera um HTML único com 2 iframes (Original | Cleaned) + estatísticas.
Abre automaticamente no navegador padrão.
"""
import json
import webbrowser
from pathlib import Path
from utils.doxcolors import Fore, Style


class ForensicViewer:
    """Gera comparativo visual de artigo forense."""

    def __init__(self, forensic_dir: str = "data/forensic"):
        self.dir = Path(forensic_dir)

    def list_articles(self) -> list:
        """Lista artigos disponíveis para visualização."""
        articles = set()
        for f in self.dir.glob("article_*_original.html"):
            parts = f.stem.split('_')
            if len(parts) >= 2:
                articles.add(parts[1])
        return sorted(articles, key=lambda x: int(x) if x.isdigit() else 0)

    def generate_comparison(self, article_id: str, auto_open: bool = True) -> Path:
        """Gera HTML comparativo side-by-side."""
        original_path = self.dir / f"article_{article_id}_original.html"
        cleaned_path = self.dir / f"article_{article_id}_cleaned.html"
        report_path = self.dir / f"article_{article_id}_forensic.json"
        trash_path = self.dir / f"article_{article_id}_trash.txt"

        if not original_path.exists():
            print(f"{Fore.RED}❌ HTML original não encontrado: {original_path}{Style.RESET_ALL}")
            print(f"   Rode 'thotharch audit-article' primeiro para gerar os artefatos.")
            return None

        if not cleaned_path.exists():
            print(f"{Fore.RED}❌ HTML cleaned não encontrado: {cleaned_path}{Style.RESET_ALL}")
            return None

        # Carrega estatísticas
        stats = {}
        if report_path.exists():
            try:
                with open(report_path, 'r', encoding='utf-8') as f:
                    stats = json.load(f)
            except Exception:
                pass

        # Carrega lixo removido
        trash_content = ""
        if trash_path.exists():
            try:
                trash_content = trash_path.read_text(encoding='utf-8')
            except Exception:
                pass

        # Gera HTML comparativo
        comparison_html = self._build_comparison_html(
            article_id=article_id,
            original_path=original_path.resolve(),
            cleaned_path=cleaned_path.resolve(),
            stats=stats,
            trash_content=trash_content
        )

        # Salva o comparativo
        output_path = self.dir / f"article_{article_id}_comparison.html"
        output_path.write_text(comparison_html, encoding='utf-8')

        print(f"\n{Fore.GREEN}👁️  Comparativo gerado: {output_path}{Style.RESET_ALL}")
        print(f"   📄 Original : {original_path.stat().st_size / 1024:.1f} KB")
        print(f"   📄 Cleaned  : {cleaned_path.stat().st_size / 1024:.1f} KB")

        if auto_open:
            print(f"\n{Fore.CYAN}🌐 Abrindo no navegador...{Style.RESET_ALL}")
            webbrowser.open(f"file:///{output_path.resolve()}")

        return output_path

    def _build_comparison_html(self, article_id, original_path, cleaned_path, stats, trash_content):
        """Constrói o HTML do comparativo."""
        title = stats.get('title', f'Article_{article_id}')
        original_size = stats.get('original_size', 0)
        final_size = stats.get('final_size', 0)
        reduction_pct = stats.get('reduction_pct', 0)

        # Monta tabela de estágios
        stages_rows = ""
        for stage in stats.get('stages', []):
            if stage['bytes_removed'] > 0 or stage['occurrences'] > 0:
                safe_icon = "✅" if stage['safe_to_remove'] else "⚠️"
                risk_color = {
                    'none': '#4caf50', 'low': '#4caf50',
                    'medium': '#ff9800', 'high': '#f44336'
                }.get(stage['risk_level'], '#999')

                stages_rows += f"""
                <tr>
                    <td><strong>{stage['name']}</strong></td>
                    <td>{stage['description']}</td>
                    <td style="text-align:right">{stage['bytes_removed']/1024:.1f} KB</td>
                    <td style="text-align:right">{stage['occurrences']}</td>
                    <td style="text-align:center; color:{risk_color}">{stage['risk_level']}</td>
                    <td style="text-align:center">{safe_icon}</td>
                </tr>
                """

        # Escapa o trash para exibição
        trash_escaped = trash_content.replace('&', '&amp;').replace('<', '&lt;').replace('>', '&gt;')

        html = f"""<!DOCTYPE html>
<html lang="pt-BR">
<head>
    <meta charset="UTF-8">
    <meta name="viewport" content="width=device-width, initial-scale=1.0">
    <title>🔬 Forensic Comparison — Article {article_id}</title>
    <style>
        * {{ box-sizing: border-box; margin: 0; padding: 0; }}
        body {{
            font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, sans-serif;
            background: #0d1117;
            color: #c9d1d9;
            padding: 16px;
        }}
        h1 {{
            color: #58a6ff;
            font-size: 22px;
            margin-bottom: 8px;
            border-bottom: 2px solid #30363d;
            padding-bottom: 8px;
        }}
        h2 {{
            color: #79c0ff;
            font-size: 16px;
            margin: 16px 0 8px 0;
        }}
        .summary {{
            background: #161b22;
            border: 1px solid #30363d;
            border-radius: 8px;
            padding: 16px;
            margin-bottom: 16px;
            display: grid;
            grid-template-columns: repeat(4, 1fr);
            gap: 16px;
        }}
        .stat-card {{
            background: #0d1117;
            border: 1px solid #30363d;
            border-radius: 6px;
            padding: 12px;
            text-align: center;
        }}
        .stat-card .label {{
            color: #8b949e;
            font-size: 12px;
            text-transform: uppercase;
            margin-bottom: 4px;
        }}
        .stat-card .value {{
            color: #58a6ff;
            font-size: 24px;
            font-weight: bold;
        }}
        .stat-card.good .value {{ color: #3fb950; }}
        .stat-card.warn .value {{ color: #d29922; }}
        .stat-card.bad .value {{ color: #f85149; }}

        table {{
            width: 100%;
            border-collapse: collapse;
            background: #161b22;
            border-radius: 8px;
            overflow: hidden;
            margin-bottom: 16px;
        }}
        th {{
            background: #21262d;
            color: #f0f6fc;
            padding: 10px;
            text-align: left;
            font-size: 13px;
            text-transform: uppercase;
        }}
        td {{
            padding: 10px;
            border-top: 1px solid #30363d;
            font-size: 13px;
        }}
        tr:hover td {{ background: #1c2128; }}

        .viewer-container {{
            display: grid;
            grid-template-columns: 1fr 1fr;
            gap: 8px;
            margin-top: 16px;
        }}
        .viewer-panel {{
            background: #161b22;
            border: 1px solid #30363d;
            border-radius: 8px;
            overflow: hidden;
        }}
        .viewer-header {{
            background: #21262d;
            padding: 10px 16px;
            font-weight: bold;
            color: #f0f6fc;
            display: flex;
            justify-content: space-between;
            align-items: center;
        }}
        .viewer-header .tag {{
            font-size: 11px;
            padding: 2px 8px;
            border-radius: 10px;
            font-weight: normal;
        }}
        .viewer-header .tag.original {{ background: #f8514940; color: #ff7b72; }}
        .viewer-header .tag.cleaned {{ background: #3fb95040; color: #56d364; }}
        .viewer-iframe {{
            width: 100%;
            height: 700px;
            border: none;
            background: white;
        }}

        .trash-panel {{
            background: #161b22;
            border: 1px solid #30363d;
            border-radius: 8px;
            padding: 16px;
            margin-top: 16px;
        }}
        .trash-content {{
            background: #0d1117;
            color: #f85149;
            padding: 12px;
            border-radius: 4px;
            font-family: 'Consolas', monospace;
            font-size: 12px;
            max-height: 400px;
            overflow-y: auto;
            white-space: pre-wrap;
            word-break: break-all;
        }}

        .tabs {{
            display: flex;
            gap: 4px;
            margin-bottom: 12px;
        }}
        .tab {{
            background: #21262d;
            color: #c9d1d9;
            padding: 8px 16px;
            border-radius: 6px 6px 0 0;
            cursor: pointer;
            border: 1px solid #30363d;
            border-bottom: none;
            font-size: 13px;
        }}
        .tab.active {{
            background: #161b22;
            color: #58a6ff;
            font-weight: bold;
        }}
        .tab-content {{ display: none; }}
        .tab-content.active {{ display: block; }}

        .file-links {{
            margin-top: 16px;
            padding: 12px;
            background: #161b22;
            border: 1px solid #30363d;
            border-radius: 8px;
            font-size: 13px;
        }}
        .file-links a {{
            color: #58a6ff;
            text-decoration: none;
            margin-right: 16px;
        }}
        .file-links a:hover {{ text-decoration: underline; }}
    </style>
</head>
<body>
    <h1>🔬 Forensic Comparison — Article {article_id}: {title}</h1>

    <div class="summary">
        <div class="stat-card">
            <div class="label">Tamanho Original</div>
            <div class="value">{original_size/1024:.1f} KB</div>
        </div>
        <div class="stat-card">
            <div class="label">Após Limpeza</div>
            <div class="value">{final_size/1024:.1f} KB</div>
        </div>
        <div class="stat-card {'good' if reduction_pct > 20 else 'warn' if reduction_pct > 5 else 'bad'}">
            <div class="label">Redução</div>
            <div class="value">{reduction_pct:.1f}%</div>
        </div>
        <div class="stat-card">
            <div class="label">Removido</div>
            <div class="value">{(original_size - final_size)/1024:.1f} KB</div>
        </div>
    </div>

    <div class="tabs">
        <div class="tab active" onclick="switchTab('visual')">👁️ Visual Side-by-Side</div>
        <div class="tab" onclick="switchTab('stages')">📊 Estágios de Limpeza</div>
        <div class="tab" onclick="switchTab('trash')">🗑️ Lixo Removido</div>
    </div>

    <!-- TAB: Visual Side-by-Side -->
    <div id="tab-visual" class="tab-content active">
        <div class="viewer-container">
            <div class="viewer-panel">
                <div class="viewer-header">
                    📄 HTML Original
                    <span class="tag original">{original_size/1024:.1f} KB</span>
                </div>
                <iframe class="viewer-iframe" src="file:///{original_path}"></iframe>
            </div>
            <div class="viewer-panel">
                <div class="viewer-header">
                    ✨ HTML Após Limpeza
                    <span class="tag cleaned">{final_size/1024:.1f} KB</span>
                </div>
                <iframe class="viewer-iframe" src="file:///{cleaned_path}"></iframe>
            </div>
        </div>
    </div>

    <!-- TAB: Estágios -->
    <div id="tab-stages" class="tab-content">
        <h2>Estágios de Limpeza Aplicados</h2>
        <table>
            <thead>
                <tr>
                    <th>Categoria</th>
                    <th>Descrição</th>
                    <th style="text-align:right">Removido</th>
                    <th style="text-align:right">Ocorrências</th>
                    <th style="text-align:center">Risco</th>
                    <th style="text-align:center">Seguro?</th>
                </tr>
            </thead>
            <tbody>
                {stages_rows if stages_rows else '<tr><td colspan="6" style="text-align:center; padding:20px; color:#8b949e">Nenhuma remoção significativa detectada</td></tr>'}
            </tbody>
        </table>
    </div>

    <!-- TAB: Lixo -->
    <div id="tab-trash" class="tab-content">
        <div class="trash-panel">
            <h2>🗑️ Conteúdo Removido (artigo {article_id})</h2>
            <div class="trash-content">{trash_escaped if trash_escaped else 'Nenhum lixo registrado.'}</div>
        </div>
    </div>

    <div class="file-links">
        <strong>📁 Arquivos:</strong>
        <a href="file:///{original_path}" target="_blank">Original HTML</a>
        <a href="file:///{cleaned_path}" target="_blank">Cleaned HTML</a>
        <a href="file:///{self.dir / f'article_{article_id}_forensic.json'}" target="_blank">JSON Report</a>
        <a href="file:///{self.dir / f'article_{article_id}_trash.txt'}" target="_blank">Trash TXT</a>
    </div>

    <script>
        function switchTab(name) {{
            document.querySelectorAll('.tab').forEach(t => t.classList.remove('active'));
            document.querySelectorAll('.tab-content').forEach(t => t.classList.remove('active'));
            event.target.classList.add('active');
            document.getElementById('tab-' + name).classList.add('active');
        }}
    </script>
</body>
</html>"""
        return html