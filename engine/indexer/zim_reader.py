# -*- coding: utf-8 -*-
# engine/indexer/zim_reader.py
import struct
import zstandard as zstd
import os

class SafeZimReader:
    def __init__(self, filename):
        self.filename = filename
        self.file = open(filename, 'rb')
        self.file_size = os.path.getsize(filename)
        
        # Lê cabeçalho padrão
        self.file.seek(0)
        h = self.file.read(80)
        self.cluster_count = struct.unpack('<I', h[28:32])[0]
        self.cluster_ptr = struct.unpack('<Q', h[48:56])[0]
        
        # Validação PASC 8.9: Se o ponteiro está fora do arquivo, o ZIM está corrompido/mini
        self.is_truncated = self.cluster_ptr > self.file_size
        
        # Atributo para ProgressBar
        self.article_count = self.cluster_count if not self.is_truncated else 1000

    def __enter__(self): return self
    def __exit__(self, *args): self.file.close()

    def iter_articles(self):
        """Tenta o método oficial, cai para o modo Hunter se falhar (PASC 10)."""
        if self.is_truncated:
            print("⚠️ [ZIM] Cabeçalho inconsistente. Ativando modo Hunter...")
            yield from self._binary_hunter()
        else:
            # Tenta ler via tabela de clusters (Seu código atualizado)
            found_any = False
            dctx = zstd.ZstdDecompressor()
            for i in range(self.cluster_count):
                # ... (Sua lógica de cluster aqui) ...
                # Se após 10 clusters não acharmos nada, mudamos para hunter
                if i > 10 and not found_any: break 
                
                # [Lógica simplificada para brevidade, use a sua completa]
                article = self._read_cluster(i, dctx)
                if article:
                    found_any = True
                    yield article
            
            if not found_any:
                yield from self._binary_hunter()

    def _binary_hunter(self):
        """Varredura binária por assinatura Zstd (PASC 6.4)."""
        dctx = zstd.ZstdDecompressor()
        self.file.seek(0)
        raw_data = self.file.read() # 22MB cabe na RAM
        
        # Assinatura Zstd: 0x28B52FFD
        magic = b'\x28\xb5\x2f\xfd'
        pos = 0
        count = 0
        
        while True:
            pos = raw_data.find(magic, pos)
            if pos == -1: break
            
            try:
                # Tenta descomprimir o bloco achado
                decomp = dctx.decompress(raw_data[pos:], max_output_size=8*1024*1024)
                if b'<html' in decomp.lower():
                    for part in decomp.split(b'</html>'):
                        if len(part) < 200: continue
                        html = part.decode('utf-8', 'ignore') + '</html>'
                        title = f"Doc_{count}"
                        if '<title>' in html:
                            title = html.split('<title>')[1].split('</title>')[0]
                        
                        count += 1
                        yield {'title': title[:100].strip(), 'html': html, 'path': f"p{pos}_n{count}"}
            except: pass
            pos += 1024 # Pula um pouco para acelerar o scan

    def _read_cluster(self, idx, dctx):
        """Lê um cluster específico (Encapsulado para PASC 1.2)."""
        try:
            self.file.seek(self.cluster_ptr + (idx * 8))
            offsets = struct.unpack('<QQ', self.file.read(16))
            start, end = offsets[0], offsets[1]
            size = end - start
            if size <= 1 or size > 8*1024*1024: return None
            
            self.file.seek(start)
            c_type = self.file.read(1)
            compressed_data = self.file.read(size - 1)
            
            data = dctx.decompress(compressed_data) if c_type == b'\x04' else compressed_data
            if b'<html' not in data.lower(): return None
            
            # Pega apenas o primeiro blob do cluster para validar
            return {'title': f"Cluster_{idx}", 'html': data.decode('utf-8', 'ignore'), 'path': f"c{idx}"}
        except: return None