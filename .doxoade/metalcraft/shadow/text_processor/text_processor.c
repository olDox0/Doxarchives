// src/native/text_processor.c
// ⚡ Forjado pelo Motor Blitz (Metalcraft) - Thoth Engine
#include <stdio.h>
#include <stdlib.h>
#include <stdint.h>
#include <string.h>

#ifdef _WIN32
#define EXPORT __declspec(dllexport)
#else
#define EXPORT
#endif

// Tabela de lookup para caracteres alfanuméricos (Otimização de CPU)
static const uint8_t ALNUM_LUT[256] = {
    ['0' ... '9'] = 1,
    ['A' ... 'Z'] = 1,
    ['a' ... 'z'] = 1
};

/**
 * ⚡ STRIP HTML BRANCHLESS
 * Remove tags HTML em alta velocidade usando aritmética de inteiros 
 * em vez de branches (if/else), ideal para CPUs Atom/Celeron.
 */
EXPORT size_t strip_html_native(const char* input, size_t input_len, char* output) {
    SOTERIA_ENTER("strip_html_native");
    size_t out_pos = 0;
    int32_t in_tag = 0;
    
    for (size_t i = 0; i < input_len; ++i) {
        uint8_t c = (uint8_t)input[i];
        int32_t is_lt = (c == '<');
        int32_t is_gt = (c == '>');
        
        // Atualiza o estado da tag sem branches
        in_tag = (in_tag | is_lt) & ~is_gt;
        
        // Máscara de escrita: só escreve se NÃO estiver dentro de uma tag E NÃO for '>'
        int32_t write_mask = (!in_tag) & (!is_gt);
        
        // Substitui caracteres de controle por espaço
        uint8_t clean_c = (c < 32) ? 32 : c;
        
        output[out_pos] = (char)clean_c;
        out_pos += write_mask;
    }
    output[out_pos] = '\0';
    return out_pos;
}

/**
 * ⚡ FAST TOKENIZE
 * Converte texto em tokens de busca (lowercase, alfanumérico, separado por espaços).
 */
EXPORT size_t fast_tokenize_native(const char* input, size_t input_len, char* output) {
    SOTERIA_ENTER("fast_tokenize_native");
    size_t out_pos = 0;
    int32_t last_was_valid = 0;
    
    for (size_t i = 0; i < input_len; ++i) {
        uint8_t c = (uint8_t)input[i];
        uint8_t valid = ALNUM_LUT[c];
        uint8_t is_upper = (c >= 'A' && c <= 'Z');
        
        // Converte para lowercase usando bitwise (sem branch)
        uint8_t lower_c = c | (is_upper << 5);
        
        if (valid) {
            output[out_pos++] = (char)lower_c;
            last_was_valid = 1;
        } else if (last_was_valid) {
            output[out_pos++] = ' ';
            last_was_valid = 0;
        }
    }
    output[out_pos] = '\0';
    return out_pos;
}