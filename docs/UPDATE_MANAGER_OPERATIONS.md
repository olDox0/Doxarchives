# Thotharchive — Operação do Update Manager

Escopo: pacote ZIP v1, validação, aplicação e reversão de código.
CLI: thotharch update
Raiz de instalação: diretório explícito que contém o pyproject.toml do Thotharchive.

## 1. Limites operacionais

O Update Manager atualiza somente arquivos autorizados pelo manifesto e pela política de caminhos do pacote. Não é um gerenciador de acervos nem um migrador de bancos.

- data/ e bancos SQLite permanecem protegidos.
- Arquivos ZIM, dicionários .zdict, PatternStores .ptst, logs e telemetria não são distribuídos pelo pacote inicial.
- Arquivos locais ausentes do pacote não são removidos.
- Dependências Python são verificadas, mas não instaladas automaticamente.
- Dependências externas, como Doxoade/Benzaiten e WebView2, são declaradas, não instaladas.
- O instalador legado do Kiwix não é executado pelo Update Manager.
- Reprocessamento do ZIM e criação/validação de um novo banco são operações separadas.
- SHA-256 detecta corrupção e divergência de conteúdo; não autentica o publicador. ZIP v1 não substitui assinatura digital.

Não atualize uma instalação em uso sem janela de manutenção e cópia externa adequada dos dados e configurações que não pertencem ao pacote.

## 2. Preparação do pacote

Execute a partir de um clone Git com working tree limpa. A raiz de origem deve conter pyproject.toml.

Comando: thotharch update build --root CAMINHO_DO_CLONE --out CAMINHO_EXTERNO/thotharchive-update.zip

O comando exige working tree limpa, lê versão/dependências/commit, inclui somente arquivos rastreados elegíveis pela allowlist, gera ZIP determinístico, valida novamente o pacote e grava relatório JSON ao lado do ZIP. ZIP e relatório devem ficar fora da árvore do projeto. A árvore do frontend distribui somente HTML/CSS/JavaScript. Os arquivos vazios `__init__.py` não são necessários para o FrontendAssembler, que lê os recursos diretamente do disco, e ficam fora do pacote. A allowlist do formato ZIP v1 é estável: não amplie extensões ou caminhos dentro de v1, pois aplicadores antigos validam o manifesto antes de atualizar seu próprio código. Uma futura ampliação exige um mecanismo de bootstrap/formato novo com compatibilidade explícita. `_preview.html` permanece excluído.

## 3. Validar antes de aplicar

Comando: thotharch update validate PACOTE.zip --root CAMINHO_DA_INSTALACAO

A validação é somente leitura. Revise versão atual/do pacote, commit, SHA-256, contagens e dependências. Conflitos de arquivos locais são rejeitados por padrão.

Para visualizar um plano com substituições: thotharch update validate PACOTE.zip --root CAMINHO_DA_INSTALACAO --replace-existing

Essa opção não escreve arquivos. Compare caminhos e hashes dos arquivos que seriam substituídos antes de prosseguir.

## 4. Aplicar

Comando normal: thotharch update apply PACOTE.zip --root CAMINHO_DA_INSTALACAO

Quando houver arquivos divergentes que foram revisados: thotharch update apply PACOTE.zip --root CAMINHO_DA_INSTALACAO --replace-existing

A CLI apresenta o plano e pede confirmação com padrão negativo. Responder não cancela a operação. A opção --replace-existing autoriza considerar substituições, mas não elimina a confirmação.

Após sucesso, registre o ID da transação. Journal e backups ficam sob RAIZ/.thoth-update/transactions/ID/. Não apague essa pasta enquanto a transação puder precisar de rollback ou auditoria. Não execute operações concorrentes na mesma instalação.

## 5. Rollback e recuperação

Para iniciar a reversão: thotharch update rollback TRANSACTION_ID --root CAMINHO_DA_INSTALACAO

A CLI inspeciona a transação, apresenta estado e arquivos afetados e pede confirmação. O rollback restaura backups ou remove arquivos criados somente quando os hashes atuais correspondem aos estados esperados. Se um arquivo foi editado depois da atualização, a reversão para em conflito e preserva o conteúdo divergente.

Para retomar um rollback interrompido: thotharch update recover TRANSACTION_ID --root CAMINHO_DA_INSTALACAO

recover aceita somente transações em ROLLING_BACK ou RECOVERY_REQUIRED. Não reinicia nem retoma a aplicação de pacote. Exige confirmação e valida novamente o journal sob lock.

Journals, backups e locks órfãos não são removidos automaticamente. Um lock órfão exige inspeção manual; não o remova apenas para contornar uma operação bloqueada.

## 6. Códigos de saída

| Código | Significado | Ação operacional |
|---:|---|---|
| 0 | Sucesso ou operação cancelada | Verifique a mensagem final; cancelamento não aplicou a ação |
| 1 | Erro inesperado | Preserve a saída completa e investigue traceback/ambiente |
| 2 | Uso ou argumentos inválidos (Click) | Corrija comando, argumentos ou opções |
| 3 | Pacote, manifesto, hash, caminho, runtime ou dependência inválidos | Não aplique; obtenha pacote compatível |
| 4 | Conflito de conteúdo ou plano alterado | Inspecione arquivos/journal e valide novamente |
| 5 | Falha operacional de I/O | Verifique permissões, espaço, caminho e disco |
| 6 | Rollback/recovery ou lock não permitido/concluído | Preserve journal e backups; diagnostique antes de repetir |

Código 0 não prova isoladamente que uma atualização ocorreu: confirmação negativa também termina com código 0 e mensagem explícita de cancelamento.

## 7. Registro por atualização

Mantenha versão e commit de origem, SHA-256 do ZIP, versão de destino, saídas completas de validate/apply, ID da transação, localização do journal/backups e resultado dos smoke tests. Registre também eventual rollback/recover.

Sequência: build em clone limpo → distribuir ZIP/hash/relatório → validate somente leitura → revisar plano/dependências → apply com confirmação → smoke tests → preservar journal/backups conforme política de retenção.

Se houver falha de aplicação ou regressão, interrompa o uso e avalie rollback com o ID da transação. Não tente corrigir a instalação copiando arquivos por cima do journal.

## 8. Verificações locais de desenvolvimento

Os autotestes usam projetos, repositórios Git e pacotes temporários:

- python -m compileall -q src\houses\update_manager thoth_cli.py
- python -m src.houses.update_manager.cli_selftest
- python -m src.houses.update_manager.selftest
- python thoth_cli.py update --help

Não use instalação real como alvo de testes de apply/rollback. A suíte integrada não indexa, migra, otimiza nem sobrescreve bancos reais.

## 9. Limitações conhecidas da versão v1

- ZIP v1 usa SHA-256 por arquivo, sem assinatura do publicador.
- A aplicação é atômica por arquivo, não como uma única transação do sistema de arquivos.
- Recuperação automática na inicialização não existe; rollback/recover são operações explícitas.
- Não há limpeza automática nem política automática de retenção de backups.
- Dependências ausentes não são instaladas.
- Comparação de versões de projeto e restrições de dependências aceita somente versões numéricas pontuadas; zeros finais são normalizados. Pré-lançamentos, epochs, versões locais e marcadores PEP 440 continuam fora do escopo.
- O pacote inicial não inclui dados, bancos, ZIM, dicionários ou PatternStores. O validador também impõe a allowlist de extensões e diretórios; não confia que o ZIP tenha sido produzido pelo gerador oficial.
- O destino precisa ser uma raiz identificável do Thotharchive com pyproject.toml; suporte a wheel sem esse arquivo limita-se à leitura da versão CLI, não à aplicação de atualizações.
- Validar o Update Manager não substitui testes de regressão da GUI, pipeline, codec e busca em cada plataforma.
