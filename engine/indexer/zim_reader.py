# -*- coding: utf-8 -*-
import struct, zstandard as zstd, os, mmap
from utils.error_info import report_bin_error, hex_dump

class SafeZimReader:
    def __init__(self, filename):
        self.filename = filename
        self.f = open(filename, 'rb')
        self.mm = mmap.mmap(self.f.fileno(), 0, access=mmap.ACCESS_READ)
        
        # Validação de Assinatura ZIM (Magic Number: 72173914)
        magic = struct.unpack('<I', self.mm[0:4])[0]
        print(f"   [ZIM-DEBUG] Magic Number: {magic} (Esperado: 72173914)")
        
        self.entry_count = struct.unpack('<I', self.mm[24:28])[0]
        self.cluster_count = struct.unpack('<I', self.mm[28:32])[0]
        self.url_ptr = struct.unpack('<Q', self.mm[32:40])[0]
        self.cluster_ptr = struct.unpack('<Q', self.mm[48:56])[0]
        
        print(f"   [ZIM-DEBUG] Entradas: {self.entry_count} | Clusters: {self.cluster_count}")
        print(f"   [ZIM-DEBUG] URL Pointer: {self.url_ptr} | Cluster Pointer: {self.cluster_ptr}")
        
        # Tabela de Clusters
        self.cluster_offsets = list(struct.unpack(f'<{self.cluster_count}Q', 
                                    self.mm[self.cluster_ptr:self.cluster_ptr + (self.cluster_count * 8)]))
        self.cluster_offsets.append(len(self.mm))
        
        self._last_c_idx = -1
        self._last_c_data = b""

    def _get_cluster(self, idx):
        if idx == self._last_c_idx: return self._last_c_data
        try:
            start, end = self.cluster_offsets[idx], self.cluster_offsets[idx+1]
            block = self.mm[start:end]
            # 4 = Zstd
            if block[0] == 4:
                data = zstd.ZstdDecompressor().decompress(block[1:], max_output_size=12*1024*1024)
            else:
                data = block[1:]
            self._last_c_idx, self._last_c_data = idx, data
            return data
        except Exception:
            return b""

    def iter_articles(self):
        # Carrega ponteiros de URL
        pointers = struct.unpack(f'<{self.entry_count}Q', self.mm[self.url_ptr : self.url_ptr + (self.entry_count * 8)])
        
        for ptr in pointers:
            # [0-1] MimeType, [2] Res, [3] Namespace
            m_idx, ns_byte = struct.unpack('<HB', self.mm[ptr:ptr+3])
            ns = chr(ns_byte)

            # Pula Redirects (0xFFFF) e Namespaces administrativos (Metadata)
            if m_idx == 0xFFFF or ns == 'M': 
                continue
            
            try:
                # --- ESTRUTURA ZIM V5 (O SEGREDO) ---
                # No V5, Cluster e Blob vêm IMEDIATAMENTE após os 8 bytes de cabeçalho da entrada
                c_idx, b_idx = struct.unpack('<II', self.mm[ptr+8:ptr+16])
                
                # As strings (URL e Título) começam no byte 16
                pos = ptr + 16
                
                # 1. Extrai URL
                url_start = pos
                while self.mm[pos] != 0: pos += 1
                url = self.mm[url_start:pos].decode('utf-8', errors='ignore')
                pos += 1 # Pula o null terminator
                
                # 2. Extrai Título
                title_start = pos
                while self.mm[pos] != 0: pos += 1
                title = self.mm[title_start:pos].decode('utf-8', errors='ignore')
                
                # Validação de segurança
                if c_idx >= self.cluster_count:
                    continue

                cluster_data = self._get_cluster(c_idx)
                if not cluster_data:
                    continue
                
                # Tabela de Blobs interna do Cluster
                f_blob_ptr = struct.unpack('<I', cluster_data[:4])[0]
                n_blobs = f_blob_ptr // 4
                
                if b_idx < n_blobs:
                    offs = struct.unpack(f'<{n_blobs}I', cluster_data[:n_blobs*4])
                    start = offs[b_idx]
                    # O fim do blob é o início do próximo, ou o fim do cluster
                    end = offs[b_idx+1] if b_idx+1 < n_blobs else len(cluster_data)
                    
                    html_bytes = cluster_data[start:end]
                    html = html_bytes.decode('utf-8', errors='ignore')
                    
                    if len(html) > 50:
                        yield {
                            'title': title if title else url,
                            'html': html,
                            'path': f"{ns}/{url}"
                        }
            except Exception:
                continue

    def close(self):
        self.mm.close()
        self.f.close()