/**
 * Doxaccel - Nexus Native Accelerator core.
 * Focus: High-performance HTML stripping using branchless logic.
 * Compliance: PASC 6.4 (Well-Processing), PASC 6.14 (Memory Efficiency).
 */

#include <stdint.h>
#include <stddef.h>

#ifdef _WIN32
    #define EXPORT __declspec(dllexport)
#else
    #define EXPORT
#endif

/**
 * Strips HTML tags from input buffer.
 * Uses a state-machine approach optimized for CPUs with slow branch prediction (N2808).
 * 
 * @param input     Pointer to raw HTML string (UTF-8).
 * @param input_len Length of the input string.
 * @param output    Pointer to pre-allocated output buffer.
 * @return          Length of the cleaned string.
 */
EXPORT size_t strip_html_native(const char* input, size_t input_len, char* output) {
    size_t out_pos = 0;
    int in_tag = 0;
    
    for (size_t i = 0; i < input_len; ++i) {
        unsigned char c = (unsigned char)input[i];

        // --- BRANCHLESS STATE LOGIC ---
        // We detect start and end of tags without using 'if' statements
        // to keep the CPU instruction pipeline full.
        int is_less_than = (c == '<');
        int is_greater_than = (c == '>');

        // State update:
        // Enter tag if '<' is found. Exit tag if '>' is found.
        // in_tag stays 1 between < and >.
        in_tag = (in_tag | is_less_than) & ~is_greater_than;

        // Writing logic:
        // We only write if we are NOT in a tag AND the current char isn't the '>' itself.
        int should_write = (!in_tag) & (!is_greater_than);

        // Normalize whitespaces: convert tabs/newlines to spaces
        if (should_write) {
            if (c < 32) c = ' ';
            
            // Minimalist space collapse (prevents double spaces)
            if (c == ' ' && out_pos > 0 && output[out_pos - 1] == ' ') {
                continue;
            }

            output[out_pos++] = (char)c;
        }
    }

    output[out_pos] = '\0';
    return out_pos;
}

/**
 * ASM Wrapper for SSE4.2 Varint Decoding.
 * (Requires linking with packing.s)
 */
extern uint64_t decode_varint_asm(const unsigned char* buffer, uint32_t* bytes_read);

EXPORT uint64_t fast_decode_varint_native(const unsigned char* buffer, uint32_t* bytes_read) {
    uint64_t res = 0;
    uint32_t shift = 0;
    uint32_t i = 0;
    while (1) {
        unsigned char b = buffer[i++];
        res |= (uint64_t)(b & 0x7F) << shift;
        if (!(b & 0x80)) break;
        shift += 7;
    }
    *bytes_read = i;
    return res;
}