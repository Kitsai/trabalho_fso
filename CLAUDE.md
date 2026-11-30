# Instruções para assistentes de IA neste repositório

## Regra principal: não implemente o código dos algoritmos

Este é um trabalho em grupo da disciplina de Fundamentos de Sistemas Operacionais (FSO) da UnB (ver `README.md` e `Implementacao_FSO.pdf`). O relatório final exige **"Indicar o uso de IA e a ferramenta usada"**, e a entrega inclui apresentação oral obrigatória onde todos os integrantes do grupo precisam explicar o código. Por isso:

- **Não escreva a implementação dos algoritmos centrais** nos módulos `queues_module`, `process_module`, `memory_module`, `resources_module`, `files_module` — mesmo que pareça óbvio, pequeno ou "só um detalhe" — a menos que um integrante peça **explicitamente** para você escrever ou editar esse código.
- Se o pedido for "verificar", "revisar", "analisar", "conferir" ou "o que você acha disso": leia, teste, reporte problemas. **Não edite os arquivos** a menos que peçam explicitamente para corrigir/alterar algo.
- Perguntas de design, dúvidas conceituais, explicações de teoria de SO e ajuda para interpretar a especificação são sempre bem-vindas e **não** contam como "implementar" — isso é incentivado.
- Se não estiver claro se o pedido é "me ajuda a pensar" ou "implementa pra mim", pergunte antes de escrever código.
- Essa regra vale para qualquer integrante do grupo usando qualquer ferramenta de IA neste repositório, não só quem a escreveu — o objetivo é não comprometer a nota do grupo nem a capacidade de qualquer integrante de defender o código na apresentação oral.

## Regras do trabalho confirmadas com a professora (pessoalmente, 2026-11-16)

Fonte: especificação em `Implementacao_FSO.pdf` + esclarecimentos confirmados em sala com a Profa. Aletéia Patrícia Favacho de Araújo. Essas respostas resolvem ambiguidades da especificação — não precisam ser reabertas sem um motivo novo e concreto.

- **Threads não são obrigatórias.** Uma simulação sequencial (single-threaded) é aceita como solução correta.
- **O quantum de 1ms pode ser tempo lógico/discreto** (1 tick = 1 quantum = 1 unidade de `process_time`), não precisa ser tempo real (wall-clock).
- **As 3 saídas são separadas**: simulação de processos, operações de arquivo e paginação/referência de páginas não são intercaladas num único stream de output.
- **Sincronização arquivo ↔ processo**: uma operação de arquivo agendada para um processo não pode executar se esse processo já tiver terminado. É necessário checar o estado do processo antes de executar a operação.
- **Memória é controlada na admissão**: um processo precisa conseguir alocar seu espaço de trabalho (`workset_size` frames) **no momento da admissão**, e deve bloquear — não entrar no escalonamento — se não houver memória livre suficiente.
- **Deleção de arquivos já alocados só pode ser feita por processos de tempo real** (prioridade 0).

### Confirmado com a professora em 2026-11-30

- **Alocação de E/S é tudo ou nada**: um processo só obtém recursos de E/S quando consegue obter **todos** os que pediu de uma vez (estilo jantar dos filósofos). Nunca segura parte dos recursos enquanto espera. Isso **substitui** a decisão anterior de posse-e-espera com ordem global. Detalhes do design na seção de arquitetura abaixo. O documento "Gerenciador de E/S: migração para alocação tudo ou nada" descreve a versão com semáforos privados, que foi substituída.

## Decisões de arquitetura do grupo (design interno, não confirmado pela professora — mas já debatido a fundo, não reabrir sem motivo novo)

- Escalonamento multinível: 1 fila FIFO não-preemptiva de tempo real (prioridade 0) + 3 filas de usuário (prioridades 1-3), com rebaixamento ao esgotar o quantum e promoção por aging (anti-starvation).
- `resources_module` (alocação **tudo ou nada**, ver confirmação de 2026-11-30; design revisto pelo grupo em 2026-11-30, substituindo os semáforos privados por processo):
  - **Semáforos de recurso** (um por `Resource`, capacidades do enunciado 2/1/1/2): só contam unidades. Usam `try_down()` (não enfileira ninguém) e `up()`. Nunca guardam `pid`.
  - **Semáforo de sincronização** (um só no `IoManager`, valor inicial 0): sua fila é a fila global de bloqueio, em ordem de chegada. O processo bloqueia nele com `down(pid)` e é acordado com `up()`. Como o atendimento é FIFO estrito, só o primeiro da fila pode ser acordado, então uma fila basta. Invariante: o contador fica sempre em 0, logo `up()` só é chamado quando há alguém na fila.
  - **Estado auxiliar**: pedido pendente de cada `pid` bloqueado e mapa de recursos alocados por `pid`, para liberar tudo na terminação.
  - `allocate`: processo de tempo real, com pedido vazio **ou que já possui os recursos** (acordado pelo `release`) retorna verdadeiro direto. Senão, se não há ninguém esperando e o pedido cabe inteiro, pega tudo; caso contrário não pega **nada**, guarda o pedido e bloqueia no semáforo de sincronização.
  - `release` (só na terminação, nunca na preempção por quantum): devolve tudo e, enquanto o pedido do primeiro da fila couber, **aloca primeiro e acorda depois**, retornando os `pid`s acordados para o despachante reinserir nas filas de pronto com `waiting_since` atualizado.
  - `sync.py`: o wrapper `Semaphore` usa um contador inteiro próprio e uma fila de `pid`s (**sem `BoundedSemaphore`** nem `threading`). `down(pid)` decrementa se o contador for positivo, senão enfileira; `try_down()` faz o mesmo sem enfileirar; `up()` entrega direto ao primeiro da fila **sem incrementar**, e só incrementa com a fila vazia; `value()` consulta o contador; há ainda uma consulta do primeiro da fila sem removê-lo. Perde-se o erro automático ao liberar além da capacidade.
  - **Sem deadlock** porque ninguém segura recursos esperando outros. **Política contra starvation: FIFO estrito** — processo novo não passa na frente de quem já está na lista de espera, e na liberação o percurso para no primeiro pedido que não cabe. Custo aceito e documentado: *head-of-line blocking* (recurso livre pode ficar parado). O argumento depende de cada pedido caber na capacidade total (≤ 1 unidade de cada tipo, capacidades ≥ 1). Alternativa descartada por ora: ultrapassagem com aging e reserva (mais estado para explicar). Alternativas anteriores descartadas: ordem global com posse-e-espera (viola a regra confirmada) e rollback em falha parcial.
- Recursos de E/S são alocados no **primeiro despacho** do processo (primeiro turno de CPU), não na admissão — diferente da regra de memória acima, que é na admissão. Raciocínio: posse de recurso deve estar ligada à execução (Tanenbaum), não à mera existência do processo na fila.
- **Bloqueio por memória na admissão**: a `arrived_queue` do `QueuesManager` **é** a fila de espera por memória. Em `_update_arrived`, olha-se a cabeça da fila **sem remover**; se `allocate` aceitar, remove, marca Ready e roteia; se recusar, para o loop (FIFO estrito) e tenta de novo no próximo tick. Não há hook de liberação: `_finish` chama `memory.release` e o tick seguinte admite. O `QueuesManager` deve receber uma função `try_admit(process) -> bool` (não o `MemoryManager` inteiro). Processo cujo `workset_size` excede o pool inteiro deve ser rejeitado na chegada (senão bloqueia para sempre). Pools de tempo real e de usuário são separados; avaliar uma fila de admissão por pool para evitar head-of-line entre eles.
- **Ordem de PIDs e operações de arquivo**: os `pid`s seguem a ordem das linhas do arquivo de processos (atribuídos antes de ordenar por `start_time`). As operações de arquivo executam na ordem em que aparecem no arquivo de operações, sem depender do relógio. Continua valendo a checagem de estado do processo antes de rodar a operação (ainda não desenhada).
- **Mudanças pendentes no despachante** (consequência do bloqueio de E/S): candidato que falha em `io.alocar` deve ficar `BLOCKED` (continua na `pcb_table`, fora das filas de pronto) em vez de ser descartado, e o despachante tenta o próximo no mesmo tick; `_finish` libera E/S e memória e reinsere os acordados; o processo acordado já tem os recursos e não deve alocar de novo nem repetir o anúncio; `is_finished()`/término da simulação deve considerar a lista de espera de E/S (e dar erro explícito se houver bloqueados sem nada rodando ou pronto).
- **Filas de bloqueio (`resources_module`, e `memory_module`) guardam `pid: int`, não o objeto `Process`** — evita import circular entre `resources_module`/`memory_module` e `process_module`. Consequência: a **tabela central de processos** (`pid -> Process`) é a dona de todo `Process`; as filas (pronto, espera de E/S, admissão) são só referências sobre quem está em qual estado. Hoje ela mora em `QueuesManager.pcb_table`. Quem libera recurso/memória resolve `pid -> Process` nessa tabela antes de devolver o processo à fila de pronto certa.

## Pendências (atualizado em 2026-11-30)

Estado verificado na branch `IOmanagement`: o `sync.py` ainda usa `BoundedSemaphore` (o `up()` com entrega direta está correto); `allocate` ainda é a versão antiga de posse-e-espera (`down(pid)` por recurso, com `held`); `release` devolve as unidades, mas ainda não atende ninguém e retorna `[]`.

**`sync.py`**
- Trocar o `BoundedSemaphore` por contador inteiro.
- Adicionar `try_down()`, `value()` e a consulta do primeiro da fila.

**`resources_module.py`**
- Estado novo: semáforo de sincronização, pedidos pendentes por `pid` e recursos alocados (já existe `_held_resources`).
- Auxiliares "cabe tudo?" e "pegar tudo".
- Reescrever `allocate` em tudo ou nada com FIFO estrito; remover o `held` incremental.
- Completar `release`: atender a fila (aloca primeiro, acorda depois) e devolver os `pid`s acordados.

**`pseudo_os.py`**
- Candidato que falha em `io.allocate`: marcar `BLOCKED` em vez de descartar e tentar o próximo no mesmo tick.
- Processo acordado não aloca de novo e o anúncio `dispatcher =>` sai uma vez só.
- `_finish`: liberar E/S e memória e reinserir os acordados com `waiting_since` atualizado.
- Término: considerar a lista de espera de E/S; erro explícito se houver bloqueados sem nada rodando ou pronto.

**`queues_module.py`**
- Método público de reinserção; `try_admit` injetado; `_update_arrived` olha a cabeça da `arrived_queue` sem remover; rejeitar na chegada processo com `workset_size` maior que o pool; avaliar uma fila de admissão por pool.

**`memory_module.py`**
- `allocate`: `<` deve ser `<=`; o ramo de usuário deve retornar `True`; separar os pools de tempo real e de usuário em `allocate` e `release`.

**`files_module.py`**
- Checar o estado do processo antes de rodar a operação (pular com mensagem ou ignorar: decidir).

**Testes e relatório**
- Rodar os 7 cenários do documento de E/S (adaptados ao semáforo único) e um de memória (soma dos `workset_size` acima do pool).
- Relatório: argumento de corretude (exclusão mútua, sem deadlock, sem perda de despertar, sem starvation), premissa de que cada pedido cabe na capacidade, trade-off do head-of-line blocking e declaração de uso de IA.
