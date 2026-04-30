# native/nexus_logic.s
.intel_syntax noprefix
.text
.global encode_varint_asm
.global decode_varint_asm
.global unpack_block8_asm
.global fast_decode_entities_asm

# --- ENCODER VARINT ---
encode_varint_asm:
    xor rax, rax
.encloop:
    mov r8b, cl
    and r8b, 0x7F
    shr ecx, 7
    test ecx, ecx
    jz .encdone
    or r8b, 0x80
    mov [rdx + rax], r8b
    inc rax
    jmp .encloop
.encdone:
    mov [rdx + rax], r8b
    inc rax
    ret

# --- DECODER VARINT ---
decode_varint_asm:
    xor rax, rax
    xor r8, r8
    xor r9, r9
.vloop:
    mov r10b, [rcx + r9]
    inc r9
    mov r11, r10
    and r11, 0x7F
    push rcx
    mov cl, r8b
    shl r11, cl
    pop rcx
    or rax, r11
    add r8, 7
    test r10b, 0x80
    jnz .vloop
    mov [rdx], r9d
    ret

# --- UNPACK BLOCK 8 ---
unpack_block8_asm:
    mov r10, [rcx]
    xor r9, r9
    mov rax, 1
    push rcx
    mov cl, r8b
    shl rax, cl
    dec rax
    pop rcx
.unpack_loop:
    mov r11, r10
    and r11, rax
    mov [rdx + r9*4], r11d
    push rcx
    mov cl, r8b
    shr r10, cl
    pop rcx
    inc r9
    cmp r9, 8
    jl .unpack_loop
    ret

# --- DECODIFICADOR DE ENTIDADES (Precisão Nexus) ---
# RCX = buffer, RDX = len
fast_decode_entities_asm:
    push rbx
    xor r8, r8          # r8 = read_ptr
    xor r9, r9          # r9 = write_ptr
.eloop:
    cmp r8, rdx
    jge .edone
    mov al, [rcx + r8]
    cmp al, '&'
    jne .ecopy
    
    # Check 'lt;'
    mov ebx, [rcx + r8 + 1]
    and ebx, 0x00FFFFFF
    cmp ebx, 0x3b746c   # 'lt;'
    jne .egt
    mov byte ptr [rcx + r9], '<'
    add r8, 4
    inc r9
    jmp .eloop
.egt:
    cmp ebx, 0x3b7467   # 'gt;'
    jne .eamp
    mov byte ptr [rcx + r9], '>'
    add r8, 4
    inc r9
    jmp .eloop
.eamp:
    # Check 'amp;' (61 6d 70 3b)
    mov ebx, [rcx + r8 + 1]
    cmp ebx, 0x3b706d61
    jne .ecopy
    mov byte ptr [rcx + r9], '&'
    add r8, 5
    inc r9
    jmp .eloop
.ecopy:
    mov al, [rcx + r8]
    mov [rcx + r9], al
    inc r8
    inc r9
    jmp .eloop
.edone:
    mov byte ptr [rcx + r9], 0
    pop rbx
    ret