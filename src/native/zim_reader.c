// src/native/zim_reader.c
// ⚡ Thoth Native ZIM Reader — Caminho C
// Parser de alta performance para arquivos ZIM, independente do python-libzim.
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>
#include <zstd.h> // Requer libzstd (vamos linkar no metalcraft.toml)

#ifdef _WIN32
#define EXPORT __declspec(dllexport)
#else
#define EXPORT
#endif

// Estrutura do Header ZIM (80 bytes)
typedef struct {
    uint32_t magic_number;
    uint32_t major_version;
    uint32_t minor_version;
    uint8_t  uuid[16];
    uint32_t article_count;
    uint32_t cluster_count;
    uint64_t cluster_ptr;
    uint64_t title_idx_ptr;
    uint64_t url_ptr;
} ZimHeader;

// Handle opaco para o estado do leitor
typedef struct {
    FILE* file;
    ZimHeader header;
    uint8_t* zstd_buffer;
    size_t zstd_buffer_size;
} ZimReader;

// Abre o arquivo ZIM e lê o header
EXPORT ZimReader* zim_open(const char* filepath) {
    FILE* f = fopen(filepath, "rb");
    if (!f) return NULL;

    ZimReader* reader = (ZimReader*)calloc(1, sizeof(ZimReader));
    reader->file = f;
    
    // Lê o header (80 bytes)
    fread(&reader->header, 1, 80, f);
    
    // Validação básica do magic number (0x4D5A4948 = "HIZM" em little-endian)
    if (reader->header.magic_number != 0x4D5A4948) {
        fclose(f);
        free(reader);
        return NULL;
    }

    // Pré-aloca buffer para descompressão Zstd (10MB inicial)
    reader->zstd_buffer_size = 10 * 1024 * 1024;
    reader->zstd_buffer = (uint8_t*)malloc(reader->zstd_buffer_size);

    return reader;
}

// Retorna a contagem de artigos
EXPORT uint32_t zim_get_article_count(ZimReader* reader) {
    if (!reader) return 0;
    return reader->header.article_count;
}

// Extrai o HTML de um artigo pelo índice (usando a lógica do _binary_hunter do PoC)
// Esta é uma versão simplificada que busca clusters via magic bytes.
EXPORT int zim_extract_article_html(ZimReader* reader, uint32_t index, 
                                    char* out_html, size_t* out_size) {
    if (!reader || !reader->file) return -1;

    // Lógica de extração baseada no PoC (SafeZimReader._binary_hunter)
    // Em uma implementação completa, leríamos o diretório de artigos.
    // Aqui, faremos uma varredura direta nos clusters para provar o conceito.
    
    fseek(reader->file, reader->header.cluster_ptr + (index * 8), SEEK_SET);
    uint64_t offsets[2];
    fread(offsets, 1, 16, reader->file);
    
    uint64_t start = offsets[0];
    uint64_t end = offsets[1];
    size_t size = end - start;

    if (size <= 1 || size > 8 * 1024 * 1024) return -2; // Cluster inválido ou muito grande

    fseek(reader->file, start, SEEK_SET);
    uint8_t c_type;
    fread(&c_type, 1, 1, reader->file);

    uint8_t* compressed_data = (uint8_t*)malloc(size);
    fread(compressed_data, 1, size - 1, reader->file);

    // Descomprime com Zstd
    size_t decomp_size = ZSTD_decompress(reader->zstd_buffer, reader->zstd_buffer_size, 
                                         compressed_data, size - 1);
    
    free(compressed_data);

    if (ZSTD_isError(decomp_size)) {
        return -3; // Erro de descompressão
    }

    // Verifica se é HTML
    if (decomp_size < 50 || strncmp((char*)reader->zstd_buffer, "<html", 5) != 0) {
        return -4; // Não é HTML
    }

    // Copia para o buffer de saída
    size_t copy_size = decomp_size < *out_size ? decomp_size : *out_size - 1;
    memcpy(out_html, reader->zstd_buffer, copy_size);
    out_html[copy_size] = '\0';
    *out_size = copy_size;

    return 0; // Sucesso
}

// Fecha o leitor e libera recursos
EXPORT void zim_close(ZimReader* reader) {
    if (reader) {
        if (reader->file) fclose(reader->file);
        if (reader->zstd_buffer) free(reader->zstd_buffer);
        free(reader);
    }
}