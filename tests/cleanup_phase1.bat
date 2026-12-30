@echo off
echo ==========================================
echo  THOTHARCHIVE: FASE 1 - LIMPEZA CONTROLADA
echo ==========================================
echo.

echo [PASSO 1] Criando diretorios de legado e documentacao...
:: Cria as pastas de arquivo e documentação se não existirem
if not exist "src\houses\thoth_engine\legacy" mkdir "src\houses\thoth_engine\legacy"
if not exist "tests\legacy" mkdir "tests\legacy"
if not exist "docs\Architecture" mkdir "docs\Architecture"
echo.

echo [PASSO 2] Arquivando estrategias de compressao/indexacao substituidas (v7 e anteriores)...
:: Move os motores que foram superados pela v8 (Zstd Puro Vetorizado)
move /Y "src\houses\thoth_engine\indexer.py" "src\houses\thoth_engine\legacy\"
move /Y "src\houses\thoth_engine\hybrid_compressor.py" "src\houses\thoth_engine\legacy\"
move /Y "src\houses\thoth_engine\line_dictionary.py" "src\houses\thoth_engine\legacy\"
move /Y "src\houses\thoth_engine\fuzzy_line_dict.py" "src\houses\thoth_engine\legacy\"
move /Y "src\houses\thoth_engine\line_dict_debug.py" "src\houses\thoth_engine\legacy\"
echo.

echo [PASSO 3] Arquivando scripts de debug de round-trip antigos...
:: Move os scripts de diagnóstico que serviram ao propósito na fase de prototipagem
move /Y "debug_fuzzy_roundtrip.py" "tests\legacy\"
move /Y "debug_roundtrip.py" "tests\legacy\"
move /Y "test_compression.py" "tests\legacy\"
echo.

echo ==========================================
echo  LIMPEZA CONCLUIDA COM SUCESSO!
echo  Revise as pastas 'legacy' para validar o arquivamento.
echo ==========================================
pause