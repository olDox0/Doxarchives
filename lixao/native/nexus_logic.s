# native/nexus_logic.s
.intel_syntax noprefix
.text
.global decode_varint_asm

# Protótipo: uint64_t decode_varint_asm(const unsigned char* buffer, uint32_t* bytes_read)
# Windows x64 ABI: RCX = buffer, RDX = bytes_read
decode_varint_asm:
    xor rax, rax        # Zerar resultado (RAX)
    xor r8, r8          # Contador de shift (R8)
    xor r9, r9          # Contador de bytes lidos (R9)

.loop:
    mov r10b, [rcx + r9] # Lê 1 byte do buffer [RCX + R9]
    inc r9               # Incrementa bytes lidos
    
    mov r11, r10         # Copia o byte lido
    and r11, 0x7F        # Remove o bit de continuação (bit 7)
    
    # Faz o shift. O shift precisa estar no registrador CL
    push rcx             # Salva RCX (ponteiro do buffer)
    mov cl, r8b          # Move o contador de shift para CL
    shl r11, cl          # Shift do valor: r11 << cl
    pop rcx              # Restaura RCX
    
    or rax, r11          # Adiciona o pedaço ao resultado final
    
    add r8, 7            # Aumenta o próximo shift em 7
    test r10b, 0x80      # Verifica se o bit 7 estava ligado (continuação)
    jnz .loop            # Se sim, continua no loop

    mov [rdx], r9d       # Salva o total de bytes lidos no endereço em RDX
    ret                  # Retorna o resultado em RAX