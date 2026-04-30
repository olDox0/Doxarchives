// native/html_strip.c
#include <stdint.h>
#include <stddef.h>
#include <string.h>

#ifdef _WIN32
  #define EXPORT __declspec(dllexport)
#else
  #define EXPORT
#endif

// --- LINKS ASSEMBLY ---
extern uint32_t encode_varint_asm(uint32_t value, unsigned char* buffer);
extern void unpack_block8_asm(const unsigned char* buffer, uint32_t* output, uint32_t width);
extern uint64_t decode_varint_asm(const unsigned char* buffer, uint32_t* bytes_read);
extern void fast_decode_entities_asm(char* buffer, size_t len);

// --- EXPORTAÇÕES NEXUS ---

EXPORT uint32_t fast_encode_varint_native(uint32_t value, unsigned char* buffer) { 
    return encode_varint_asm(value, buffer); 
}

EXPORT void fast_unpack8_native(const unsigned char* buffer, uint32_t* output, uint32_t width) { 
    unpack_block8_asm(buffer, output, width); 
}

EXPORT void nexus_entity_decoder(char* buffer) { 
    fast_decode_entities_asm(buffer, strlen(buffer)); 
}

EXPORT uint64_t fast_decode_varint_native(const unsigned char* buffer, uint32_t* bytes_read) { 
    return decode_varint_asm(buffer, bytes_read); 
}

// Desativado para garantir restauração total de dados
EXPORT int is_technical_junk(const char* input, size_t len) { 
    return 0; 
}

// Detecção de Linguagem Acelerada
typedef struct { const char* pattern; const char* lang; } Signature;
Signature SIGS[] = {
    {"def ", "python"}, {"import ", "python"}, {"#include", "cpp"}, 
    {"public class", "java"}, {"function ", "javascript"}, {"SELECT ", "sql"}, 
    {"for ", "bash"}, {"{", "json"}
};

EXPORT const char* detect_lang_nexus(const char* input, size_t len) {
    for (int i = 0; i < 8; i++) {
        if (strstr(input, SIGS[i].pattern) != NULL) return SIGS[i].lang;
    }
    return "unknown";
}

// Cleaner V5 (Block-Aware)
EXPORT size_t nexus_cleaner_v5(const char* input, size_t len, char* prose_out, char* code_out) {
    size_t p_pos = 0, c_pos = 0;
    int in_tag = 0, in_code = 0, in_code_tag = 0;
    for (size_t i = 0; i < len; ++i) {
        unsigned char c = (unsigned char)input[i];
        if (!in_code && c == '<' && i + 4 < len) {
            if (input[i+1] == 'p' && input[i+2] == 'r' && input[i+3] == 'e') {
                in_code = 1; in_code_tag = 1; code_out[c_pos++] = '\x01'; continue;
            }
        }
        if (in_code) {
            if (c == '<' && input[i+1] == '/' && input[i+2] == 'p') { 
                in_code = 0; in_code_tag = 0; code_out[c_pos++] = '\x01'; continue; 
            }
            if (in_code_tag) { if (c == '>') in_code_tag = 0; continue; }
            code_out[c_pos++] = c;
        } else {
            if (c == '<') { in_tag = 1; continue; }
            if (c == '>') { in_tag = 0; continue; }
            if (!in_tag) {
                if (c <= 32) { if (p_pos > 0 && prose_out[p_pos-1] != ' ') prose_out[p_pos++] = ' '; } 
                else prose_out[p_pos++] = c;
            }
        }
    }
    prose_out[p_pos] = '\0'; code_out[c_pos] = '\0';
    return p_pos;
}

EXPORT int get_text_density(const char* input, size_t len) {
    if (len == 0) return 0;
    size_t symbols = 0;
    for (size_t i = 0; i < len; ++i) {
        unsigned char c = (unsigned char)input[i];
        if (c < 32 || c > 126 || c == '{' || c == '}' || c == '[' || c == ']' || c == '#') symbols++;
    }
    return (int)((symbols * 100) / len);
}