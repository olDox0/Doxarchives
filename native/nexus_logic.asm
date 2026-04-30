; native/nexus_logic.asm
section .text
global decode_varint_asm

; Protótipo: uint64_t decode_varint_asm(const unsigned char* buffer, uint32_t* bytes_read)
; Windows x64 ABI: RCX = buffer, RDX = bytes_read
decode_varint_asm:
    xor rax, rax        ; RAX = resultado final (0)
    xor r8, r8          ; R8  = contador de shift (0)
    xor r9, r9          ; R9  = bytes lidos (0)

.loop:
    movzx r10, byte [rcx + r9]  ; Lê 1 byte do buffer
    inc r9                      ; Incrementa contador de bytes
    
    mov r11, r10
    and r11, 0x7F               ; Remove o bit de continuação
    shl r11, cl                 ; Faz o shift (shift = r8)
    or rax, r11                 ; Adiciona ao resultado
    
    add r8, 7                   ; Próximo shift será +7
    test r10, 0x80              ; Verifica se o bit 7 está ligado
    jnz .loop                   ; Se estiver, continua lendo

    mov [rdx], r9d              ; Salva total de bytes lidos no ponteiro RDX
    ret                         ; Retorna RAX (o número decodificado)